"""Conservative, read-only identity matching; only the attached index is written."""

import hashlib
import json
from collections import Counter, defaultdict

from sqlalchemy import select

from zucai.match_rounds import session_seasons
from zucai.models import ApifFixtureIndex, Match, MatchEvent, MatchLineup, MatchStat, Result
from zucai.predict.base import SFC_FIXTURE_SOURCE
from zucai.sources.api_football import APIF_INDEX_LEAGUE_IDS, LEAGUES
from zucai.sources.apif_aliases import binding_scope_allows, validate_approvals
from zucai.sources.apif_identity_guard import load_exclusions, matching_exclusions
from zucai.sources.apif_ingest import _Teams
from zucai.sources.apif_reconcile import _formal_entry
from zucai.sources.apif_stats import PARSER_VERSION, envelope, fixture_identity, instant
from zucai.sources.fd_ingest import normalize_team
from zucai.sources.football_data import read_json
from zucai.stats_match_identity import (
    MatchWindows,
    has_bound_team,
    matches_provider_fixture,
    record_technical_links,
    verified_match_groups,
)

INDEX_REQUEST_LEAGUES = APIF_INDEX_LEAGUE_IDS
CALENDAR_LEAGUES = {292, 113, 103, 244, 253, 169}
REPOINT_REASONS = {"repointed_cancelled_target", "repointed_list_fixture"}
SOURCE_PRIORITY = {"jc": 0, "fd": 1, "fdorg": 2, "apif": 3}


def provider_season(kickoff, league_id):
    if league_id in CALENDAR_LEAGUES:
        return kickoff.year
    if league_id == 98:
        # APIF uses the ending year after J1's 2026 transition (current_season=2027).
        if (kickoff.year, kickoff.month) >= (2026, 8):
            return kickoff.year + (kickoff.month >= 8)
        return kickoff.year
    if league_id in INDEX_REQUEST_LEAGUES | {3, 848, 119, 188}:
        return kickoff.year - (kickoff.month < 7)
    raise ValueError("联赛的供应商赛季规则未配置")


def reconcile_technical_match_links(session, observed_utc):
    """Recover proofs for retained APIF fixtures and existing technical index targets."""
    from zucai.stats_direct import direct_league_id, technical_season

    games = {match.match_id: match for match in session.scalars(select(Match))}
    index = ApifFixtureIndex
    indexes = select(index.match_id, index.provider_fixture_id, index.kickoff_utc)
    anchors = {
        key: (fixture, instant(kickoff))
        for key, fixture, kickoff in session.execute(indexes.execution_options(yield_per=1024))
    }
    indexed = {fixture for fixture, _ in anchors.values()}
    seasons = session_seasons(session)
    for game in games.values():
        if game.source != "apif" or game.status == "cancelled":
            continue
        fixture = game.match_id.removeprefix("apif:")
        if (
            fixture in indexed
            or not fixture.isascii()
            or not fixture.isdecimal()
            or fixture[0] == "0"
        ):
            continue
        kickoff = instant(game.kickoff_utc)
        league_id = direct_league_id(game.league)
        season = (
            technical_season(kickoff, league_id, seasons.get(game.match_id))
            if league_id is not None
            else None
        )
        if season is not None and season >= 2022:
            anchors[game.match_id] = (fixture, kickoff)
    groups = verified_match_groups(session, as_of=observed_utc)
    scores = set(
        session.scalars(select(Result.match_id).join(Match).where(Match.status == "finished"))
    )
    windows = MatchWindows(game for game in games.values() if game.source != SFC_FIXTURE_SOURCE)
    report = dict(proofs=0, same_match_groups=0, double_scored_groups=0)
    seen = set()
    for match_id, (fixture, kickoff) in anchors.items():
        game = games[match_id]
        peers = windows.nearby(game.home_team_id, game.away_team_id, kickoff)
        members = frozenset(peers)
        if (
            match_id not in members
            or members in seen
            or not members & scores
            or not any(peer.source == "jc" for peer in peers.values())
            or not matches_provider_fixture(members, fixture)
            or any(anchors[key][0] != fixture for key in members & anchors.keys())
            or set().union(*(groups.get(key, {key}) for key in members)) != members
            or len({groups.get(key, frozenset({key})) for key in members}) == 1
            or not windows.exact(list(peers.values()), fixture_kickoff=kickoff)
            or any(
                peer.source in {"apif", "fdorg"}
                and not all(
                    has_bound_team(session, peer, team)
                    for team in (peer.home_team_id, peer.away_team_id)
                )
                for peer in peers.values()
            )
        ):
            continue
        seen.add(members)
        try:
            proofs = record_technical_links(session, peers.values(), observed_utc)
        except ValueError:
            continue  # Existing conflicting source claims retain their previous evidence.
        if proofs:
            report["proofs"] += proofs
            report["same_match_groups"] += 1
            report["double_scored_groups"] += len(members & scores) >= 2
    return report


def _can_repoint(session, old, match, identity, captured):
    if (
        old.match_id == match.match_id
        or old.match_id == f"apif:{old.provider_fixture_id}"
        or match.status == "cancelled"
        or (old.league, old.home_team_id, old.away_team_id)
        != (match.league, match.home_team_id, match.away_team_id)
        or any(
            getattr(old, field) != identity[field]
            for field in ("provider_league_id", "season", "home_provider_id", "away_provider_id")
        )
        or instant(captured) < instant(old.evidence.get("fixture_captured_utc", old.captured_utc))
    ):
        return False
    original = session.get(Match, old.match_id)
    if (
        not original
        or (original.status != "cancelled" and original.source != SFC_FIXTURE_SOURCE)
        or (original.league, original.home_team_id, original.away_team_id)
        != (old.league, old.home_team_id, old.away_team_id)
    ):
        return False
    return not any(
        session.scalar(
            select(model.id)
            .where(
                model.provider == "apif",
                model.provider_fixture_id == old.provider_fixture_id,
                model.match_id == old.match_id,
            )
            .limit(1)
        )
        is not None
        for model in (MatchStat, MatchEvent, MatchLineup)
    )


def link_fixtures(
    session,
    raw,
    *,
    league_id,
    season,
    aliases,
    metadata,
    config=None,
    observed_utc=None,
    only_fixtures=None,
):
    from zucai.injuries_identity import KICKOFF_TOLERANCE

    config = read_json(LEAGUES) if config is None else config
    if str(league_id) not in config:
        raise ValueError("索引联赛未配置")
    league = config[str(league_id)]["league"]
    rows = envelope(raw, "fixtures", {"league": league_id, "season": season})
    validate_approvals(aliases, require_metadata=True)
    lookup = _Teams(session, aliases)
    aliases_sha = hashlib.sha256(
        json.dumps(aliases, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    matches = list(
        session.scalars(
            select(Match).where(Match.league == league, Match.source != SFC_FIXTURE_SOURCE)
        )
    )
    exclusions = load_exclusions()
    groups = verified_match_groups(session)
    windows = None

    def group(match_id):
        return groups.get(match_id, frozenset({match_id}))

    # Cross-league collisions need every claim, but only this response's
    # fixtures need their prior team and season bindings.
    ids = Counter(
        str(row["fixture"].get("id")) for row in rows if isinstance(row.get("fixture"), dict)
    )
    index = ApifFixtureIndex
    previous = {}
    claimed = defaultdict(set)
    query = select(
        index.provider_fixture_id,
        index.match_id,
        index.home_provider_id,
        index.away_provider_id,
        index.season,
        index.provider_league_id,
    )
    for row in session.execute(query.execution_options(yield_per=1024)):
        claimed[group(row.match_id)].add(row.provider_fixture_id)
        if row.provider_fixture_id in ids:
            previous[row.provider_fixture_id] = row
    planned, audit, preferred, coalesced = [], [], {}, {}

    def record_audit(fixture_id, reason, detail="", candidates=(), *, outcome="rejected"):
        audit.append(
            dict(
                provider_fixture_id=str(fixture_id),
                league=league,
                season=season,
                reason=reason,
                outcome=outcome,
                detail=detail,
                candidates=sorted(candidates),
                **metadata,
            )
        )

    prepared, contexts = [], {}
    for row in rows:
        fixture_id = row["fixture"].get("id", "") if isinstance(row.get("fixture"), dict) else ""
        try:
            identity = fixture_identity(row)
            fixture_id = identity["provider_fixture_id"]
            if identity["provider_league_id"] != league_id or identity["season"] != season:
                raise ValueError("fixture 联赛季与请求不一致")
            if provider_season(identity["kickoff_utc"], league_id) != season:
                raise ValueError("fixture 开球不在声明的供应商联赛赛季")
        except ValueError as exc:
            if only_fixtures is None or str(fixture_id) in only_fixtures:
                record_audit(fixture_id, "候选不全", str(exc))
            continue
        prepared.append(identity)
        contexts[fixture_id] = {key: row[key] for key in ("fixture", "league", "teams")}
    for identity in prepared:
        fixture_id = identity["provider_fixture_id"]
        if only_fixtures is not None and fixture_id not in only_fixtures:
            continue
        if ids[fixture_id] != 1:
            record_audit(fixture_id, "多对一", "同一响应含重复 fixture ID")
            continue
        pair = (identity["home_provider_id"], identity["away_provider_id"])
        incoming = []
        for other in prepared:
            other_pair = (other["home_provider_id"], other["away_provider_id"])
            if (
                other["provider_fixture_id"] == fixture_id
                or abs(other["kickoff_utc"] - identity["kickoff_utc"]) > KICKOFF_TOLERANCE
            ):
                continue
            if set(pair) & set(other_pair):
                incoming.append(
                    "主客反向"
                    if pair == other_pair[::-1]
                    else "多对一"
                    if pair == other_pair
                    else "同窗冲突"
                )
        if incoming:
            reason = next(r for r in ("主客反向", "同窗冲突", "多对一") if r in incoming)
            record_audit(fixture_id, reason, "整批供应商 fixture 存在同窗身份冲突")
            continue
        sides, evidence = {}, {}
        try:
            if any(matching_exclusions(exclusions, league, pair, f"apif:{fixture_id}")):
                raise ValueError("批准排除的接口比赛")

            for side in ("home", "away"):
                pid = str(identity[f"{side}_provider_id"])
                formal, origins = _formal_entry(session, aliases, league, pid, lookup=lookup)
                provisional = lookup.one(f"apif:team:{pid}")
                if (
                    league not in origins
                    and provisional
                    and any(provisional.id in (m.home_team_id, m.away_team_id) for m in matches)
                ):
                    raise ValueError("目标赛事有独立临时身份，缺本赛事生效条目")
                if formal and not binding_scope_allows(
                    formal, league, kickoff_utc=identity["kickoff_utc"].isoformat()
                ):
                    raise ValueError("binding_scope does not authorize this fixture time/league")
                team = lookup.one(normalize_team(formal["canonical"])) if formal else None
                if team is None or team.name.startswith(("apif:", "fdorg:", "fd:")):
                    raise ValueError("正式别名未映射到既有规范球队")
                binding = lookup.one(f"apif:{league}:team:{pid}")
                if binding is not None and binding.id != team.id:
                    raise ValueError("已有来源 ID 绑定与正式别名矛盾")
                sides[side] = team.id
                evidence[side] = dict(
                    source_leagues=origins,
                    status=formal["status"],
                    canonical=formal["canonical"],
                    kind="same_provider_id",
                )
            if sides["home"] == sides["away"]:
                raise ValueError("正式别名的主客身份相同")
        except ValueError as exc:
            record_audit(fixture_id, "身份临时", str(exc))
            continue
        kickoff = identity["kickoff_utc"]
        window = [
            m
            for m in matches
            if abs(instant(m.kickoff_utc) - kickoff) <= KICKOFF_TOLERANCE
            and provider_season(instant(m.kickoff_utc), league_id) == season
        ]
        direct = [
            m for m in window if (m.home_team_id, m.away_team_id) == (sides["home"], sides["away"])
        ]
        reverse = [
            m for m in window if (m.away_team_id, m.home_team_id) == (sides["home"], sides["away"])
        ]
        conflict = [
            m
            for m in window
            if m not in direct
            and m not in reverse
            and {m.home_team_id, m.away_team_id} & set(sides.values())
        ]
        preferred_candidates = []
        old = previous.get(fixture_id)
        proposed = None
        member_ids = set().union(*(group(m.match_id) for m in direct))
        if (
            observed_utc is not None
            and len(direct) > 1
            and not reverse
            and not conflict
            and len({group(m.match_id) for m in direct}) > 1
            and {m.match_id for m in direct} == member_ids
            and any(m.source == "jc" for m in direct)
            and all(
                m.source != "fdorg"
                or (
                    has_bound_team(session, m, m.home_team_id)
                    and has_bound_team(session, m, m.away_team_id)
                )
                for m in direct
            )
            and matches_provider_fixture(member_ids, fixture_id)
            and set(m.source for m in direct) <= {"apif", "fdorg", "jc", "fd"}
            and any(m.source in {"apif", "fdorg"} for m in direct)
        ):
            if windows is None:
                windows = MatchWindows(
                    session.scalars(select(Match).where(Match.source != SFC_FIXTURE_SOURCE))
                )
            if windows.exact(direct, fixture_kickoff=kickoff):
                proposed = direct
        if (
            len(direct) > 1
            and not reverse
            and not conflict
            and len({m.source for m in direct}) == len(direct)
            and (len({group(m.match_id) for m in direct}) == 1 or proposed is not None)
        ):
            coalesced[fixture_id] = [m.match_id for m in direct]
            # Previously attached technical rows keep their immutable target.
            # Only a new index selects the usual source representative.
            pinned = next((m for m in direct if old and m.match_id == old.match_id), None)
            direct = [
                pinned or min(direct, key=lambda m: (SOURCE_PRIORITY.get(m.source, 99), m.match_id))
            ]
        if (
            len(direct) == 2
            and not reverse
            and not conflict
            and {m.source for m in direct} == {"fd", "fdorg"}
            and instant(direct[0].kickoff_utc) == instant(direct[1].kickoff_utc)
        ):
            preferred_candidates = [m.match_id for m in direct]
            direct = [m for m in direct if m.source == "fd"]
        reason = (
            "主客反向"
            if reverse
            else "同窗冲突"
            if conflict
            else "多对一"
            if len(direct) > 1
            else "候选不全"
            if not direct
            else None
        )
        if reason:
            if reason == "候选不全" and old:
                target = session.get(Match, old.match_id)
                if (
                    target
                    and (target.home_team_id, target.away_team_id) == (sides["home"], sides["away"])
                    and abs(instant(target.kickoff_utc) - kickoff) > KICKOFF_TOLERANCE
                ):
                    record_audit(fixture_id, "同窗冲突", "fixture 开球偏离比赛超过三小时")
                    continue
            record_audit(
                fixture_id, reason, candidates=[m.match_id for m in direct + reverse + conflict]
            )
            continue
        match = direct[0]
        members = frozenset(member_ids) if proposed else group(match.match_id)
        if not matches_provider_fixture(members, fixture_id):
            record_audit(
                fixture_id,
                "同窗冲突",
                "同场证明中的 APIF fixture ID 与原件不符",
                group(match.match_id),
            )
            continue
        if old and (
            old.match_id,
            old.home_provider_id,
            old.away_provider_id,
            old.season,
            old.provider_league_id,
        ) != (
            match.match_id,
            identity["home_provider_id"],
            identity["away_provider_id"],
            season,
            league_id,
        ):
            index_row = session.get(ApifFixtureIndex, fixture_id)
            if not _can_repoint(session, index_row, match, identity, metadata["captured_utc"]):
                record_audit(
                    fixture_id, "同窗冲突", "既有索引禁止重指向", [old.match_id, match.match_id]
                )
                continue
        if set().union(*(claimed[group(member)] for member in members)) - {fixture_id}:
            record_audit(
                fixture_id, "多对一", "同场组件已被其他 fixture 占用", group(match.match_id)
            )
            continue
        if preferred_candidates:
            preferred[fixture_id] = preferred_candidates
        planned.append((identity, match, sides, evidence, old, members, proposed))
    counts = Counter(member for *_, members, _ in planned for member in members)
    linked, unchanged, proofs, same_match_groups, double_scored_groups = 0, 0, 0, 0, 0
    for identity, match, sides, evidence, old, members, proposed in planned:
        if any(counts[member] > 1 for member in members):
            record_audit(
                identity["provider_fixture_id"],
                "多对一",
                "整批多个 fixture 对应同一比赛",
                group(match.match_id),
            )
            continue
        if proposed:
            try:
                added = record_technical_links(session, proposed, observed_utc)
                if added:
                    proofs += added
                    same_match_groups += 1
                    scored = session.scalars(
                        select(Result.match_id)
                        .join(Match)
                        .where(Result.match_id.in_(members), Match.status == "finished")
                    )
                    double_scored_groups += len(list(scored)) >= 2
            except ValueError as exc:
                record_audit(identity["provider_fixture_id"], "同窗冲突", str(exc), members)
                continue
        if old and old.match_id != match.match_id:
            fixture_id = identity["provider_fixture_id"]
            index_row = session.get(ApifFixtureIndex, fixture_id)
            move = dict(
                from_match_id=old.match_id,
                to_match_id=match.match_id,
                captured_utc=metadata["captured_utc"],
                raw_sha256=metadata["raw_sha256"],
            )
            index_row.match_id = match.match_id
            index_row.league = match.league
            index_row.home_team_id = match.home_team_id
            index_row.away_team_id = match.away_team_id
            index_row.kickoff_utc = identity["kickoff_utc"]
            index_row.evidence = {
                **index_row.evidence,
                **evidence,
                "aliases_sha256": aliases_sha,
                "fixture": contexts[fixture_id],
                "fixture_captured_utc": metadata["captured_utc"],
                "fixture_raw_sha256": metadata["raw_sha256"],
                "fixture_raw_location": metadata["raw_location"],
                "repoints": [*index_row.evidence.get("repoints", []), move],
            }
            from_list = session.get(Match, old.match_id).source == SFC_FIXTURE_SOURCE
            record_audit(
                fixture_id,
                "repointed_list_fixture" if from_list else "repointed_cancelled_target",
                ("原比赛为 14 场自建行" if from_list else "原比赛已取消")
                + f"，改指向同场 {match.match_id}",
                [match.match_id],
                outcome="linked",
            )
            linked += 1
            continue
        if old:
            unchanged += 1
        else:
            fields = {key: value for key, value in identity.items() if key != "status"}
            session.add(
                ApifFixtureIndex(
                    **fields,
                    match_id=match.match_id,
                    league=league,
                    home_team_id=sides["home"],
                    away_team_id=sides["away"],
                    **metadata,
                    parser_version=PARSER_VERSION,
                    evidence={
                        **evidence,
                        "aliases_sha256": aliases_sha,
                        "fixture": contexts[identity["provider_fixture_id"]],
                    },
                )
            )
            linked += 1
        if identity["provider_fixture_id"] in preferred:
            record_audit(
                identity["provider_fixture_id"],
                "preferred_fd",
                f"同场 fd/fdorg 双行优先关联 {match.match_id}",
                preferred[identity["provider_fixture_id"]],
                outcome="linked",
            )
        if identity["provider_fixture_id"] in coalesced:
            record_audit(
                identity["provider_fixture_id"],
                "verified_same_match",
                f"有效同场证明保留索引目标 {match.match_id}",
                coalesced[identity["provider_fixture_id"]],
                outcome="linked",
            )
    session.flush()
    result = dict(
        linked=linked,
        unchanged=unchanged,
        rejected=sum(row["outcome"] == "rejected" for row in audit),
        audit=audit,
    )
    if observed_utc is not None:
        result.update(
            proofs=proofs,
            same_match_groups=same_match_groups,
            double_scored_groups=double_scored_groups,
        )
    return result
