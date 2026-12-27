"""Pooled corpus configuration and result selection."""

from collections import defaultdict
from datetime import timedelta

import pandas as pd
from sqlalchemy import select

from zucai.models import Match
from zucai.predict.availability import FD_REPLAY_RESTORED, restore_fd_counterpart_availability
from zucai.predict.base import utc
from zucai.predict.national_teams import NATIONAL_TRAINING, select_senior_matches
from zucai.predict.placeholder_overlaps import (
    PLACEHOLDER_OVERLAP_EXCLUSIONS,
    placeholder_overlap_exclusions,
    screen_training_overlaps,
)

CUPS = ("欧冠", "欧罗巴", "欧协联")
POOL = "欧战"
SOURCES = ("jc", "fd", "fdorg", "apif")
POOL_FITTING_METHOD = "pooled_dc_full_gradient_al_slsqp_v1"


def _league_names(value):
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(label, str) and label.strip() for label in value)
        and len(set(value)) == len(value)
    )


def _validate_scope(name, targets, scope):
    if not _league_names(targets) or not _league_names(scope) or not set(targets) <= set(scope):
        raise ValueError(f"{name} 池的训练范围须包含目标赛事，且赛事名称须明确且不重复")


def configuration(league, entry):
    if league != POOL and entry.get("pooled") is not True:
        return None
    scope = entry.get("training_leagues")
    targets = entry.get("leagues")
    if league == POOL:
        # Older Europe-only parameter files may omit either field.
        targets = entry.get("leagues", list(CUPS))
        if sorted(targets) != sorted(CUPS) or (
            scope is not None and not set(targets) <= set(scope)
        ):
            raise ValueError("欧战须覆盖三项目标赛事，训练范围须包含目标赛事")
    else:
        _validate_scope(league, targets, scope)
    return dict(leagues=sorted(targets), training_leagues=sorted(scope) if scope else None)


def configured_targets(entries):
    """One production model per target, regardless of shared training leagues."""
    routes = {}
    for name, entry in entries.items():
        pool = configuration(name, entry)
        for target in pool["leagues"] if pool else [name]:
            if target in routes:
                raise ValueError(f"{target} 同时配置了模型 {routes[target]} 和 {name}")
            routes[target] = name
    return routes


def default_scope(session, domestic, *, as_of, targets=CUPS):
    cup_rows = session.execute(
        select(Match.home_team_id, Match.away_team_id).where(
            Match.league.in_(targets), Match.kickoff_utc < as_of
        )
    ).all()
    teams = {team for row in cup_rows for team in row}
    leagues = session.scalars(
        select(Match.league)
        .where(
            Match.league.in_(domestic),
            Match.kickoff_utc < as_of,
            (Match.home_team_id.in_(teams)) | (Match.away_team_id.in_(teams)),
        )
        .distinct()
    )
    return sorted(set(leagues) | set(targets))


def _largest_training_component(history):
    opponents = defaultdict(set)
    for home, away in zip(history.home, history.away, strict=True):
        opponents[home].add(away)
        opponents[away].add(home)
    unseen = set(opponents)
    components = []
    while unseen:
        pending = [unseen.pop()]
        teams = set(pending)
        while pending:
            neighbors = opponents[pending.pop()] & unseen
            unseen.difference_update(neighbors)
            teams.update(neighbors)
            pending.extend(neighbors)
        components.append(teams)
    if len(components) < 2:
        return history, []

    # Each actual match has one home team, even when the same opponents meet repeatedly.
    home_matches = history.home.value_counts()
    retained = min(
        components,
        key=lambda teams: (
            -sum(home_matches.get(team, 0) for team in teams),
            -len(teams),
            sorted(teams),
        ),
    )
    return history.loc[history.home.isin(retained)], sorted(opponents.keys() - retained)


def _cup_pool_training_history(history, targets):
    is_cup = history.league.isin(targets)
    league_rows = history.loc[~is_cup]
    league_teams = set(league_rows.home) | set(league_rows.away)
    retained = history.loc[
        ~is_cup | (history.home.isin(league_teams) & history.away.isin(league_teams))
    ]
    selected, excluded_teams = _largest_training_component(retained)
    selected.attrs["cup_training_selection"] = {
        "skipped_cup_rows": len(history) - len(retained),
        "excluded_teams": excluded_teams,
        "excluded_match_rows": len(retained) - len(selected),
    }
    selected.attrs["league_rows_before_component"] = {
        league: int(count)
        for league, count in league_rows.league.value_counts().sort_index().items()
    }
    selected.attrs["cup_only_teams"] = sorted(
        (set(history.home) | set(history.away)) - league_teams
    )
    return selected


def _linked_groups(frame, *, as_of=None):
    """Components of explicit, rechecked links, including non-result anchors."""
    parent = {key: key for key in frame.match_id}

    def root(key):
        parent.setdefault(key, key)
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    # Plain rows: pandas copies the frame's whole attrs (every link) on each lookup.
    by_id = {row.match_id: row for row in frame.itertuples()}
    edges = list(frame.attrs.get("verified_result_links", []))
    timed_pairs = {frozenset(edge[:2]) for edge in edges if len(edge) == 3}
    legacy = frame.attrs.get("legacy_source_policy", False)
    if legacy:
        # A removed old FD row can remain an anchor for its original JC
        # representative. Only an already-effective new proof activates these
        # old materialization edges; no new proof is converted to a timeless one.
        reached = {
            key
            for edge in edges
            if as_of is None or pd.Timestamp(edge[2]) < as_of
            for key in edge[:2]
        }
        pending = list(frame.attrs.get("legacy_counterpart_links", []))
        while pending:
            attached = [edge for edge in pending if set(edge) & reached]
            if not attached:
                break
            edges.extend(attached)
            reached.update(key for edge in attached for key in edge)
            pending = [edge for edge in pending if edge not in attached]
    for row in () if legacy else by_id.values():
        if row.counterpart_id not in by_id:
            continue
        if frozenset((row.match_id, row.counterpart_id)) in timed_pairs:
            # Complete T63 proofs are validated by their own loader and obey
            # their recorded cutoff below; a legacy pointer adds no authority.
            continue
        other = by_id[row.counterpart_id]
        if row.source == "apif" and other.source == "fd":
            if (row.match_id, row.counterpart_id) not in frame.attrs.get(
                "verified_apif_fd_links", ()
            ):
                raise ValueError("apif→fd 同场关系须经完整数据库身份与声明核验")
        if (row.league, row.home, row.away) == (other.league, other.home, other.away) and abs(
            row.kickoff_utc - other.kickoff_utc
        ) <= timedelta(hours=3):
            edges.append((row.match_id, row.counterpart_id))
    from zucai.predict.training_sources import actual_result_leagues

    strict_leagues = actual_result_leagues()
    strict_ids = set(
        frame.loc[
            frame.league.isin(strict_leagues) & frame.source.isin(("apif", "fdorg")),
            "match_id",
        ]
    )
    for edge in edges:
        left, right = edge[:2]
        # A scheduled API anchor need not have a result row in this frame.
        # Its existing endpoint supplies the league, never historical link timing.
        added_anchor = any(
            key.split(":", 1)[0] in {"apif", "fdorg"} for key in (left, right)
        ) and any(key in by_id and by_id[key].league in strict_leagues for key in (left, right))
        if (
            len(edge) == 2
            and not legacy
            and (
                frozenset(edge) in timed_pairs
                or (as_of is not None and ({left, right} & strict_ids or added_anchor))
            )
        ):
            continue
        if len(edge) == 3 and as_of is not None and pd.Timestamp(edge[2]) >= as_of:
            continue
        parent[root(left)] = root(right)
    seen = {}
    for key in parent:
        claim = (root(key), key.split(":", 1)[0])
        if claim in seen and seen[claim] != key:
            raise ValueError(f"同场关系组件包含同来源多个比赛：{seen[claim]} / {key}")
        seen[claim] = key
    return {key: root(key) for key in frame.match_id}


def linked_representatives(frame, *, groups=None):
    """Select the existing higher-priority counterpart, never infer a new link.

    This is a pooled materialized view only. All unlinked/conflicting overlaps
    remain subject to the unchanged training guards.
    """
    rank = {source: i for i, source in enumerate(SOURCES)}
    groups = _linked_groups(frame) if groups is None else groups
    ranks = frame.source.map(rank).fillna(len(rank))
    best = ranks.groupby(frame.match_id.map(groups), sort=False).transform("min")
    excluded = set(frame.loc[ranks > best, "match_id"])
    result = frame.loc[~frame.match_id.isin(excluded)].copy()
    if frame.attrs.get("legacy_source_policy"):
        excluded.update(frame.attrs.get("linked_rows_excluded", []))
    result.attrs["linked_rows_excluded"] = sorted(excluded)
    return result


def legacy_linked_representatives(frame, *, retain_links=False):
    """Legacy priority view, including fully rechecked T66 FD relations."""
    rank = {source: i for i, source in enumerate(SOURCES)}
    indexed = frame.set_index("match_id")
    from zucai.sources.fd_apif_counterpart import FixtureIdentity, same_fixture_identity

    # Names here come from the unique Team table, so exact equality represents
    # the same stored ID. Keep the original fields and all unknown team labels.
    identities = [
        FixtureIdentity(
            row.match_id,
            row.source,
            row.league,
            row.home,
            row.away,
            row.kickoff_utc,
            row.counterpart_id if isinstance(row.counterpart_id, str) else None,
        )
        for row in frame.itertuples()
    ]
    by_id = {row.match_id: row for row in identities}
    names = {name: name for row in identities for name in (row.home_team_id, row.away_team_id)}
    excluded = set()
    old_links = []
    for row in frame.itertuples():
        if row.counterpart_id not in indexed.index:
            continue
        other = indexed.loc[row.counterpart_id]
        if row.source == "apif" and other.source == "fd":
            if (row.match_id, row.counterpart_id) not in frame.attrs.get(
                "verified_apif_fd_links", ()
            ) or not same_fixture_identity(by_id[row.counterpart_id], by_id[row.match_id], names):
                raise ValueError("apif→fd 同场关系须经完整数据库身份与声明核验")
        elif (row.league, row.home, row.away) != (
            other.league,
            other.home,
            other.away,
        ) or abs(row.kickoff_utc - other.kickoff_utc) > timedelta(hours=3):
            continue
        left, right = rank[row.source], rank[other.source]
        if left != right:
            excluded.add(row.match_id if left > right else row.counterpart_id)
            old_links.append((row.match_id, row.counterpart_id))
    result = frame.loc[~frame.match_id.isin(excluded)].copy()
    result.attrs["linked_rows_excluded"] = sorted(excluded)
    if retain_links:
        result.attrs["legacy_counterpart_links"] = old_links
    return result


def related_result_links(frame, links):
    """Keep complete verified components touching this pool, including non-result anchors."""
    reached = set(frame.match_id)
    remaining, selected = list(links), []
    while remaining:
        attached = [edge for edge in remaining if set(edge[:2]) & reached]
        if not attached:
            break
        selected.extend(attached)
        reached.update(key for edge in attached for key in edge[:2])
        remaining = [edge for edge in remaining if edge not in attached]
    return selected


def source_eligible_history(frame):
    """A copied view; never relabel or overwrite stored assumed availability."""
    if frame.attrs.get("legacy_source_policy"):
        return frame.copy()
    from zucai.predict.training_sources import actual_result_leagues

    result = frame.copy()
    added = result.league.isin(actual_result_leagues()) & result.source.isin(("apif", "fdorg"))
    unverified = added & (
        ~result.get("provider_identity_verified", pd.Series(False, index=result.index)).eq(True)
        | result.home.str.startswith(("apif:team:", "fdorg:team:", "jc:team:"))
        | result.away.str.startswith(("apif:team:", "fdorg:team:", "jc:team:"))
    )
    result.attrs["unverified_source_rows"] = sorted(result.loc[unverified, "match_id"])
    result = result.loc[~unverified].copy()
    added = added.reindex(result.index)
    assumed = added & result.available_source.eq("assumed")
    if assumed.any():
        observations = (
            pd.to_datetime(result.result_checked_utc, utc=True, format="ISO8601")
            if "result_checked_utc" in result
            else pd.Series(pd.NaT, index=result.index, dtype="datetime64[ns, UTC]")
        )
        result["stored_available_utc"] = result.available_utc
        result.loc[assumed, "available_utc"] = observations.loc[assumed].where(
            observations.loc[assumed] >= result.loc[assumed, "available_utc"]
        )
        result.attrs["actual_observation_bounded_rows"] = sorted(result.loc[assumed, "match_id"])
    # Deliberate replay is never accepted as real availability for the new source scope.
    result.loc[added & result.available_source.eq("replayed"), "available_utc"] = pd.NaT
    identity = pd.to_datetime(
        result.get("identity_verified_utc", pd.Series(pd.NaT, index=result.index)),
        utc=True,
        format="ISO8601",
    )
    known = result.available_utc
    bounded = known.mask(identity > known, identity).where(identity.notna() & known.notna())
    result.loc[added, "available_utc"] = bounded.loc[added]
    return result


def _known_training_history(frame, cutoff):
    known = frame.available_utc
    return frame.loc[(frame.kickoff_utc < cutoff) & (known < cutoff) & (known > frame.kickoff_utc)]


def select_training_history(frame, as_of):
    """Select known results and screen their representatives before training."""
    cutoff = utc(as_of)
    linked = frame.attrs.get("linked_source_selection", False)
    source = source_eligible_history(frame) if linked else frame
    groups = _linked_groups(source, as_of=cutoff) if linked else None
    source = restore_fd_counterpart_availability(source, cutoff)
    eligible = _known_training_history(source, cutoff).copy()
    eligible.attrs.pop(PLACEHOLDER_OVERLAP_EXCLUSIONS, None)
    if linked:
        withheld = set()
        entities = eligible.match_id.map(groups)
        if not frame.attrs.get("legacy_source_policy"):
            scores, official = defaultdict(set), set()
            for entity, row in zip(entities, eligible.itertuples(), strict=True):
                scores[entity].add((row.home_goals, row.away_goals))
                if row.source in ("jc", "fd"):
                    official.add(entity)
            split = {entity for entity, found in scores.items() if len(found) > 1} - official
            withheld.update(eligible.loc[entities.isin(split), "match_id"])
        eligible = eligible.loc[~eligible.match_id.isin(withheld)].copy()
        eligible.attrs["unresolved_score_conflict_rows"] = sorted(withheld)
        if not frame.attrs.get("legacy_source_policy"):
            from zucai.source_result_quarantine import exclude_pending_fd_overlaps

            eligible = exclude_pending_fd_overlaps(eligible, groups=groups, as_of=cutoff)
        eligible = linked_representatives(eligible, groups=groups)
    return screen_training_overlaps(
        eligible, legacy_cutoff=cutoff if frame.attrs.get("legacy_source_policy") else None
    )


def fitting_history(frame, as_of, *, pooled):
    """Return the exact fitting rows and the non-European pool configuration, if any."""
    eligible = select_training_history(frame, as_of)
    if not pooled:
        return eligible, None
    if "training_leagues" in frame.attrs:
        declared = frame.attrs["training_leagues"]
        if (
            not isinstance(declared, (list, tuple, set))
            or any(not isinstance(league, str) or not league.strip() for league in declared)
            or not set(eligible.league).issubset(declared)
        ):
            raise ValueError("可用训练联赛超出声明的训练联赛范围")
    if frame.attrs.get(NATIONAL_TRAINING):
        return select_senior_matches(eligible, utc(as_of)), None
    pool_name = frame.attrs.get("pool_name", POOL)
    if pool_name == POOL:
        return eligible, None
    pool = configuration(
        pool_name,
        dict(
            pooled=True,
            leagues=frame.attrs.get("prediction_leagues"),
            training_leagues=frame.attrs.get("training_leagues"),
        ),
    )
    return _cup_pool_training_history(eligible, pool["leagues"]), pool


def evaluation_history(frame, as_of):
    """One final label per entity, with unavailable entities still counted."""
    cutoff = utc(as_of)
    if not frame.attrs.get("linked_source_selection"):
        source = restore_fd_counterpart_availability(frame, cutoff)
        exclusions = placeholder_overlap_exclusions(_known_training_history(source, cutoff))
        if exclusions:
            withheld = source.match_id.isin(row["match_id"] for row in exclusions)
            return source.assign(available_utc=source.available_utc.mask(withheld))
        return source

    source = source_eligible_history(frame)
    groups = _linked_groups(source, as_of=cutoff)
    selected = select_training_history(frame, cutoff)
    covered = {groups[key] for key in selected.match_id}
    missing = source.loc[~source.match_id.map(groups).isin(covered)].copy()
    missing = linked_representatives(missing, groups=groups)
    missing["available_utc"] = pd.NaT
    if FD_REPLAY_RESTORED in selected:
        missing[FD_REPLAY_RESTORED] = False
    result = pd.concat([selected, missing]).sort_values(["kickoff_utc", "match_id"])
    result.attrs = frame.attrs.copy()
    return result


def model_targets(model):
    """Frozen registration labels, while the model itself retains the pool name."""
    if isinstance(model, dict):
        pooled, league = model.get("pooled", False), model["league"]
        targets = model.get("prediction_leagues")
    else:
        pooled, league = getattr(model, "pooled", False), model.league
        targets = getattr(model, "prediction_leagues", None)
    if not pooled:
        return [league]
    if league == POOL:
        if not isinstance(targets, list) or sorted(targets) != sorted(CUPS):
            raise ValueError("欧战模型目标赛事元数据无效")
    else:
        scope = (
            model.get("training_league_scope")
            if isinstance(model, dict)
            else getattr(model, "training_league_scope", None)
        )
        _validate_scope(league, targets, scope)
    return targets
