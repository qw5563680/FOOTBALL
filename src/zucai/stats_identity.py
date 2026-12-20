"""Reconcile direct approvals and eligible cross-league fd names with identity prechecks."""

import csv
import hashlib
import json
import os
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from zucai.db import read_only_engine
from zucai.identity_clubs import AUTO, MARK
from zucai.identity_fd import fd_decisions, fd_marker, same_fd_country
from zucai.identity_review import write_fd_review
from zucai.models import ApifFixtureIndex, Match, Result, Team
from zucai.sources.apif_aliases import validate_approvals
from zucai.sources.apif_identity_guard import load_geography
from zucai.sources.apif_ingest import _Teams
from zucai.sources.apif_move import TECHNICAL, delete_if_unused, note
from zucai.sources.apif_reconcile import _references, _sfc_projection, write_audit
from zucai.sources.fd_apif_counterpart import FixtureIdentity, find_apif_candidate
from zucai.sources.fd_ingest import WINDOW, _canonical, fd_match_id, normalize_team
from zucai.sources.fd_verify import _utc
from zucai.sources.football_data import ALIASES_PATH, LEAGUES_PATH, FdGame, read_json
from zucai.stats_people_rows import PEOPLE_MANIFEST, _read_rows, read_people_manifest
from zucai.stats_release import ReleaseStore
from zucai.stats_storage import transaction

AUDIT_NAME = "fd_identity_merges.csv"
PEOPLE_TEAM_COLUMNS = {
    "player_transfers": ("from_team_id", "to_team_id"),
    "team_squad_snapshots": ("team_id",),
    "coach_tenures": ("team_id",),
}


def _suspected_games(path):
    """Collapse weekly observations of the same ordered pair of raw names."""
    if not path.exists():
        return
    times = defaultdict(set)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, strict=True):
            key = row["div_code"], row["home"], row["away"]
            times[key].add(_utc(row["kickoff_utc"]))
    for (code, home, away), stamps in times.items():
        group = []
        for at in sorted(stamps):
            if group and at - group[0].kickoff_utc >= WINDOW:
                yield group
                group = []
            group.append(FdGame(code, "", at, home, away, None, None, {}))
        yield group


def _missing_counts(db, audit, fd_ids, names):
    leagues = read_json(LEAGUES_PATH)
    aliases = read_json(ALIASES_PATH)
    missing = Counter()

    def labels(raw, league):
        options = {normalize_team(raw).casefold()}
        if canonical := _canonical(aliases, league, raw):
            options.add(canonical.casefold())
        return options

    for group in _suspected_games(audit):
        # A correction across UTC midnight can change even the FD match ID.
        if any(fd_match_id(game) in fd_ids for game in group):
            continue
        first = group[0]
        league = leagues[first.div_code]["league"]
        home = labels(first.home_raw, league)
        away = labels(first.away_raw, league)
        nearby = select(Match.home_team_id, Match.away_team_id).where(
            Match.league == league,
            Match.kickoff_utc.between(first.kickoff_utc - WINDOW, group[-1].kickoff_utc + WINDOW),
        )
        if not any(names[h] & home and names[a] & away for h, a in db.execute(nearby)):
            missing[league] += 1
    return dict(matches=missing.total(), by_league=dict(sorted(missing.items())))


def fd_coverage(database, *, review_day=None):
    """Report unresolved FD identities and gaps without authorizing a merge or an import."""
    engine = read_only_engine(database)
    try:
        with engine.connect() as db:
            owners = defaultdict(set)
            unaliased = {}
            names = {}
            for team, name, aliases in db.execute(select(Team.id, Team.name, Team.aliases)):
                name = normalize_team(name)
                normalized = {normalize_team(label) for label in aliases}
                for label in normalized:
                    owners[label].add(team)
                if not aliases:
                    unaliased[team] = name
                names[team] = {label.casefold() for label in normalized | {name}}

            fd_ids = set()
            counts = Counter()
            games = select(Match.match_id, Match.home_team_id, Match.away_team_id).where(
                Match.source == "fd"
            )
            for key, home, away in db.execute(games):
                fd_ids.add(key)
                counts[home] += 1
                counts[away] += 1
            # Count one appearance on each affected side, even when two split teams meet.
            split = {
                team: owners[name]
                for team, name in unaliased.items()
                if team in counts and name in owners
            }
            audit = Path(database).parent / "state/audit/fd_suspected_duplicates.csv"
            decisions = fd_decisions(db.connection.driver_connection, read_json(ALIASES_PATH))
            if review_day is not None:
                write_fd_review(database, decisions.values(), review_day)
            review = defaultdict(list)
            pending = 0
            for decision in decisions.values():
                if decision["section"] == "automatic":
                    pending += not decision.get("applied")
                else:
                    review[decision["reason"]].append(decision["provider_team_id"])
            return dict(
                fd_club_identities=dict(
                    automatic_pending=pending,
                    review={
                        reason: dict(groups=len(ids), identities=len(set(ids)))
                        for reason, ids in review.items()
                    },
                ),
                fd_split_identities=dict(
                    pairs=sum(map(len, split.values())),
                    matches=sum(counts[team] for team in split),
                ),
                fd_suspected_missing=_missing_counts(db, audit, fd_ids, names),
            )
    finally:
        engine.dispose()


def check_fd_aliases():
    """CI check only. A normalized key never authorizes importing or merging another key."""
    for league, entries in read_json(ALIASES_PATH).items():
        active = {
            source: entry["canonical"]
            for source, entry in entries.items()
            if isinstance(entry, dict) and entry.get("status") in {"approved", "auto_verified"}
        }
        for source, canonical in active.items():
            stored = normalize_team(source)
            if stored in active and active[stored] != canonical:
                raise ValueError(f"{league} 的 {source} 与 {stored} 指向不同规范名")


def approved_fd_merges():
    """Read the formal file only; inferred/proposed aliases cannot authorize a merge."""
    aliases = read_json(ALIASES_PATH)
    validate_approvals(aliases, require_metadata=True)
    approved = {}
    for league, entries in aliases.items():
        for source, entry in entries.items():
            if not isinstance(entry, dict) or entry.get("status") != "approved":
                continue
            canonical = entry.get("canonical")
            if (
                entry.get("approved_by") != "qw5563680"
                or not isinstance(canonical, str)
                or not canonical.strip()
                or canonical == source
            ):
                raise ValueError("fd 合并需要所有者的正式批准记录及不同的规范名称")
            approved[league, source] = entry
    return approved


def _plan_rename(session, old, leagues, source, canonical):
    """No identity owns the canonical name yet: the fd identity itself takes that name.

    Nothing is re-keyed: the row keeps its id, every match, every binding and every
    technical row. The name may only change when each fd league the row serves has its
    own owner-approved entry to the same canonical name.
    """
    lookup = _Teams(session, {})
    if lookup.one(canonical) is not None:
        raise ValueError("规范球队缺失或存在全局名称别名冲突")
    if normalize_team(canonical) != canonical:
        raise ValueError("规范名称未按队名规则归一")
    if lookup.owners.get(normalize_team(source).casefold(), {}) != {old.id: old}:
        raise ValueError("fd 原名称存在批准合并对以外的全局名称别名冲突")
    served = {game.league for game in _references(session, old.id) if game.source == "fd"}
    if served - leagues:
        raise ValueError(
            "原身份在未批准的联赛里还有 fd 比赛：" + "、".join(sorted(served - leagues))
        )


def _score(session, match_id):
    result = session.get(Result, match_id)
    return None if result is None else (result.home_goals, result.away_goals)


def _same_game(session, old, target, source, game, other):
    """Whether a stored fixture of the target is this fd game kept a second time.

    The club was split in two, so the importer could not see that an API-Football row
    and a football-data.co.uk row are one game. Once the identities are one, the pair
    must pass the importer's own link rule (`find_apif_candidate`, checked here on the
    identities as they will be), carry the same final score, and not be linked yet.
    The independent SFC projection has already been checked separately.
    """
    if other.source != "apif" or other.counterpart_id is not None or game.counterpart_id:
        return False
    scores = _score(session, game.match_id), _score(session, other.match_id)
    if scores[0] is None or scores[0] != scores[1]:
        return False

    def after(team_id):
        return target.id if team_id == old.id else team_id

    when = _utc(game.kickoff_utc)
    rows = [
        FixtureIdentity(
            row.match_id,
            row.source,
            row.league,
            after(row.home_team_id),
            after(row.away_team_id),
            row.kickoff_utc,
            row.counterpart_id,
            row.result_provider,
        )
        for row in session.scalars(
            select(Match).where(
                or_(
                    (Match.league == game.league)
                    & Match.kickoff_utc.between(when - 2 * WINDOW, when + 2 * WINDOW),
                    Match.counterpart_id == game.match_id,
                )
            )
        )
    ]
    teams = [team for team in session.scalars(select(Team)) if team.id != old.id]
    names = {team.id: team.name for team in teams}
    aliases = {
        team.id: [*team.aliases, source] if team.id == target.id else list(team.aliases)
        for team in teams
    }
    fd = next(row for row in rows if row.match_id == game.match_id)
    candidate = find_apif_candidate(fd, rows, names, aliases=aliases)
    return candidate is not None and candidate.match_id == other.match_id


def _plan(session, old, target, leagues, source, canonical, audit_row):
    lookup = _Teams(session, {})
    if target is None or lookup.one(canonical) is not target:
        raise ValueError("规范球队缺失或存在全局名称别名冲突")
    owners = dict(lookup.owners.get(normalize_team(source).casefold(), {}))
    # The explicitly approved target may already own this exact English alias.
    # A third identity is still a conflict; do not change the importer's lookup rules.
    owners.pop(target.id, None)
    if owners != {old.id: old}:
        raise ValueError("fd 原名称存在批准合并对以外的全局名称别名冲突")
    if old.id == target.id:
        raise ValueError("原身份与规范身份相同")
    if old.aliases:
        raise ValueError("fd 原身份 aliases 非空")
    games = _references(session, old.id)
    # A club's fd history may sit in two tiers; each tier needs its own approved entry.
    if any(game.source != "fd" or game.league not in leagues for game in games):
        raise ValueError("原身份被非 fd 或批准联赛以外的比赛引用")
    if any(target.id in (game.home_team_id, game.away_team_id) for game in games):
        raise ValueError("合并会导致主客身份相同")
    existing = [game for game in _references(session, target.id) if game.league in leagues]
    twins = []
    sfc_pairs = []
    for game in games:
        projected = tuple(
            target.id if team == old.id else team for team in (game.home_team_id, game.away_team_id)
        )
        for other in existing:
            if (
                game.league != other.league
                or abs(_utc(game.kickoff_utc) - _utc(other.kickoff_utc)) > WINDOW
            ):
                continue
            # Keep the SFC list fixture independent. Only API-Football twins get a pointer.
            if _sfc_projection(session, other, game, projected):
                sfc_pairs.append((game.match_id, other.match_id))
                continue
            if not _same_game(session, old, target, source, game, other):
                raise ValueError("同联赛三小时内规范身份已有比赛")
            twins.append((game, other))
    if len({game.match_id for game, _ in twins}) != len(twins) or len(
        {other.match_id for _, other in twins}
    ) != len(twins):
        raise ValueError("同联赛三小时内规范身份已有比赛")
    by_id = {game.match_id: game for game in games}
    technical = []
    conflicts = Counter()
    for model in TECHNICAL:
        for row in session.scalars(
            select(model).where(or_(model.team_id == old.id, model.match_id.in_(by_id)))
        ):
            game = by_id.get(row.match_id)
            if game is None or row.team_id != getattr(game, row.side + "_team_id", None):
                conflicts[model.__tablename__] += 1
            elif row.team_id == old.id:
                technical.append(row)
    indices = list(
        session.scalars(
            select(ApifFixtureIndex).where(
                or_(
                    ApifFixtureIndex.home_team_id == old.id,
                    ApifFixtureIndex.away_team_id == old.id,
                    ApifFixtureIndex.match_id.in_(by_id),
                )
            )
        )
    )
    for row in indices:
        game = by_id.get(row.match_id)
        if game is None or (row.league, row.home_team_id, row.away_team_id) != (
            game.league,
            game.home_team_id,
            game.away_team_id,
        ):
            conflicts[ApifFixtureIndex.__tablename__] += 1
    if conflicts:
        note(audit_row, technical_conflicts=conflicts)
        raise ValueError(f"技术数据或索引与 fd 比赛身份不一致：{dict(conflicts)}")
    return games, technical, indices, twins, sfc_pairs


class _PeopleUnavailable(Exception):
    """No deletion is safe until the entire archive has been checked."""


def _count_people_references(refs, table, columns, rows):
    positions = [columns.index(key) for key in PEOPLE_TEAM_COLUMNS[table]]
    for values in rows:
        # A transfer mentioning a club twice is still one referencing row.
        for team_id in {values[i] for i in positions} - {None}:
            if type(team_id) is not int:
                raise ValueError(f"{table} 人员分片球队编号无效")
            refs[team_id][table] += 1


def _check_people(database, release, shard_cache):
    """Exhaust and verify the same shards as restore_people_rows, without installing them."""
    root = Path(database).parent
    stage = "清单"
    try:
        # A dangling symlink fails exists() but is not a missing archive.
        if (root / PEOPLE_MANIFEST).is_symlink():
            raise ValueError("人员清单路径无效")
        manifest = read_people_manifest(root)
        if manifest is None:
            return {}, "存档里没有人员数据"
        stage = "分片"
        if (
            release is None
            and shard_cache is None
            and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("GITHUB_TOKEN")
        ):
            release = ReleaseStore()
        refs = defaultdict(Counter)
        with TemporaryDirectory(prefix="fd-people-") as temp:
            for table, shard in manifest["shards"].items():
                stage = f"分片 {table}"
                with _read_rows(shard, Path(temp), release, shard_cache) as rows:
                    _count_people_references(refs, table, shard["columns"], rows)
        return refs, "已核对存档人员分片"
    except (OSError, ValueError, RuntimeError, TypeError, KeyError) as exc:
        # Download errors may contain signed URLs. Avoid publishing their text.
        raise _PeopleUnavailable(f"存档人员{stage}读取失败（{type(exc).__name__}）") from exc


def _merge(session, old, target, source, plan, row, people):
    games, technical, indices, twins, _ = plan
    if refs := people.get(old.id):
        note(row, remaining_references=refs)
        raise ValueError(f"存档人员数据仍引用原身份：{dict(refs)}")
    for fixture in [*games, *indices]:
        if fixture.home_team_id == old.id:
            fixture.home_team_id = target.id
        if fixture.away_team_id == old.id:
            fixture.away_team_id = target.id
    for record in technical:
        record.team_id = target.id
    for game, other in twins:
        other.counterpart_id = game.match_id
    if source not in target.aliases:
        target.aliases.append(source)
    # Flush everything before checking every FK, including tables outside the ORM.
    if not delete_if_unused(session, old, row):
        refs = json.loads(row["alias_source"])["remaining_references"]
        raise ValueError(f"仍有外键引用原身份：{refs}")


def _merge_marker(old_id, league, origin, source):
    return f"{MARK}fd-merge:{old_id}:{league}:{origin}:{source}"


def verify_fd_redirect(db, item):
    """An automatic redirect needs the original spelling, active origin and durable merge."""
    league, origin, source, canonical = (
        item.get(k) for k in ("league", "origin_league", "source_name", "canonical")
    )
    if not all(isinstance(value, str) and value for value in (league, origin, source, canonical)):
        raise ValueError("跨联赛 fd 身份记录不完整")
    old_id = item["old_team_id"]
    target = db.execute(
        "SELECT name,aliases FROM teams WHERE id=?", (item["new_team_id"],)
    ).fetchone()
    if not target:
        raise ValueError("跨联赛 fd 身份缺少规范球队")
    labels = json.loads(target[1])
    if (
        canonical.casefold()
        not in {normalize_team(name).casefold() for name in (target[0], *labels)}
        or db.execute("SELECT 1 FROM teams WHERE id=?", (old_id,)).fetchone()
        or origin == league
        or not same_fd_country(load_geography(), league, origin)
        or _canonical(read_json(ALIASES_PATH), origin, source) != canonical
        or not {fd_marker(league, source), _merge_marker(old_id, league, origin, source)}.issubset(
            labels
        )
    ):
        raise ValueError("跨联赛 fd 身份与球队绑定或来源对照不符")


def _borrowed_merges(session):
    aliases = read_json(ALIASES_PATH)
    decisions = fd_decisions(session.connection().connection.driver_connection, aliases)
    borrowed = {}
    for row in decisions.values():
        if row["section"] != "automatic" or row.get("applied"):
            continue
        origin = row["sources"][0]
        borrowed[row["league"], origin["raw"]] = dict(
            canonical=row["canonical"],
            status="automatic",
            origin_league=origin["league"],
            source_entry=aliases[origin["league"]][origin["raw"]],
            decision=row,
        )
    return borrowed


def reconcile_fd_aliases(database, run_id, *, release=None, shard_cache=None):
    """Use one preflight and savepoint for every eligible pair, including borrowed names."""
    approved = approved_fd_merges()
    aliases_sha = hashlib.sha256(Path(ALIASES_PATH).read_bytes()).hexdigest()
    report = dict(
        operation="reconcile_fd_aliases",
        status="complete",
        requests=0,
        merged_teams=0,
        rekeyed_matches=0,
        deleted_teams=0,
        renamed_teams=0,
        rekeyed_stats=0,
        rekeyed_indices=0,
        skipped_conflicts=0,
        linked_fixtures=0,
        sfc_same_games=0,
        identity_redirects=[],
    )
    people = None
    with transaction(database, AUDIT_NAME) as (session, audit):
        borrowed = _borrowed_merges(session)
        eligible = borrowed | approved
        # One identity can serve several tiers. Record automatic evidence before a
        # direct approval for another tier can consume the same old team row.
        for (league, source), entry in [*sorted(borrowed.items()), *sorted(approved.items())]:
            automatic = entry["status"] == "automatic"
            canonical = entry["canonical"]
            if automatic:
                # Resolve by the same unique IDs as coverage and import. The original
                # key remains the audit source even if the stored spelling differs.
                decision = entry["decision"]
                old = session.get(Team, decision["provisional_team_row_id"])
                target = session.get(Team, decision["canonical_team_row_id"])
            else:
                # T199 direct approvals still require exact stored names.
                stored = normalize_team(source)
                teams = {
                    team.name: team
                    for team in session.scalars(
                        select(Team).where(Team.name.in_((stored, canonical)))
                    )
                }
                old, target = teams.get(stored), teams.get(canonical)
            if old is None or old is target:
                continue
            proof = dict(
                kind="owner_approved_fd_name", source_entry=entry, formal_aliases_sha256=aliases_sha
            )
            if automatic:
                proof.update(
                    kind="automatic_fd_name",
                    basis=AUTO,
                    origin_league=entry["origin_league"],
                    source_entry=entry["source_entry"],
                    checked_matches=decision["checked_matches"],
                    closest_matches=decision["closest_matches"],
                    closest_hours=decision["closest_hours"],
                )
            row = dict(
                run_id=run_id,
                league=league,
                team_id=source,
                provisional_team_row_id=old.id,
                canonical=canonical,
                matches_rekeyed=0,
                alias_status=entry["status"],
                alias_source=json.dumps(
                    proof,
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                reason="",
            )
            leagues = {
                other
                for (other, name), approval in eligible.items()
                if name == source and approval["canonical"] == canonical
            }
            try:
                # A canonical name owned by several identities is a conflict to record,
                # not a rename: the ordinary plan below reports it for this pair only.
                rename = (
                    not automatic and target is None and _Teams(session, {}).one(canonical) is None
                )
            except ValueError:
                rename = False
            try:
                with session.begin_nested():
                    if rename:
                        _plan_rename(session, old, leagues, source, canonical)
                        old.name = canonical
                        if source not in old.aliases:
                            old.aliases = [*old.aliases, source]
                    else:
                        plan = _plan(session, old, target, leagues, source, canonical, row)
                        # The first viable merge checks the entire archive before any deletion.
                        if people is None:
                            people, report["people_check"] = _check_people(
                                database, release, shard_cache
                            )
                        _merge(session, old, target, source, plan, row, people)
                        if automatic:
                            markers = [
                                fd_marker(other, source)
                                for other in sorted(leagues)
                                if (other, source) in borrowed
                            ]
                            markers.append(
                                _merge_marker(old.id, league, entry["origin_league"], source)
                            )
                            target.aliases = list(dict.fromkeys([*target.aliases, *markers]))
            except _PeopleUnavailable as exc:
                report.update(status="partial", people_check=str(exc))
                return report
            except (IntegrityError, ValueError) as exc:
                row["reason"] = str(exc) if isinstance(exc, ValueError) else "并队数据约束冲突"
                report["status"] = "partial"
                report["skipped_conflicts"] += 1
            else:
                if rename:
                    row.update(reason="renamed")
                    report["renamed_teams"] += 1
                else:
                    games, technical, indices, twins, sfc_pairs = plan
                    if sfc_pairs:
                        note(row, sfc_same_games=sfc_pairs)
                    row.update(matches_rekeyed=len(games), reason="merged")
                    report["identity_redirects"].append(
                        dict(
                            league=league,
                            source_name=source,
                            canonical=canonical,
                            old_team_id=old.id,
                            new_team_id=target.id,
                            **(
                                dict(kind="automatic_fd_name", origin_league=entry["origin_league"])
                                if automatic
                                else dict(approval_url=entry["approval_pr"])
                            ),
                        )
                    )
                    report["merged_teams"] += 1
                    report["deleted_teams"] += 1
                    report["rekeyed_matches"] += len(games)
                    report["rekeyed_stats"] += len(technical)
                    report["rekeyed_indices"] += len(indices)
                    report["linked_fixtures"] += len(twins)
                    report["sfc_same_games"] += len(sfc_pairs)
            write_audit(audit, [row])
    return report
