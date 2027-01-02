"""Rekey formally verified provider identities without altering importer policy."""

import csv
import hashlib
import io
import json
import logging
from collections import defaultdict
from contextlib import nullcontext
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import or_, select, text

from zucai.cup_history import PROVISIONAL, coverage_lines, history_metrics
from zucai.db import get_engine, session_scope
from zucai.identity_clubs import AUTO, ClubIndex, remember_auto
from zucai.identity_first_teams import create_first_teams
from zucai.league_registry import daily_codes, provider_config, provider_entries
from zucai.models import Match, Result, SfcIssue, SfcIssueMatch, Team
from zucai.result_source_links import record_result_link
from zucai.sources import fd_counterpart, jc_counterpart
from zucai.sources.api_football import LEAGUES as APIF_LEAGUES
from zucai.sources.apif_aliases import binding_scope_allows, validate_approvals
from zucai.sources.apif_command import ALIASES
from zucai.sources.apif_identity_guard import (
    audit_database_exclusions,
    excluded_database_matches,
    legacy_reuse_reason,
    load_exclusions,
    load_geography,
    record_block,
    write_guard_audit,
)
from zucai.sources.apif_ingest import _Teams
from zucai.sources.apif_move import IdentityMove, apply_moves, delete_if_unused
from zucai.sources.base import _atomic_write
from zucai.sources.cup_identity import CUP_LEAGUES, _assert_same_team
from zucai.sources.fd_ingest import WINDOW, _canonical
from zucai.sources.fd_verify import _utc
from zucai.sources.fdorg_verify import DEFAULT_ALIASES as FDORG_ALIASES
from zucai.sources.fdorg_verify import _active
from zucai.sources.football_data import CONFIG_ROOT, read_json
from zucai.sources.football_data_org import COMPETITIONS_PATH

LOG = logging.getLogger(__name__)
FIRST_TEAM_APPROVALS = CONFIG_ROOT / "identity_reviews/t237-first-team-approvals.json"
FIRST_TEAM_COUNTS = ("created_first_teams", "renamed_first_teams")
_DEFAULT_CONFIG_PATHS = {"apif": APIF_LEAGUES, "fdorg": COMPETITIONS_PATH}
FIELDS = (
    "run_id",
    "league",
    "team_id",
    "provisional_team_row_id",
    "canonical",
    "matches_rekeyed",
    "alias_status",
    "alias_source",
    "reason",
)


def write_audit(path, rows):
    previous = []
    if path.exists():
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            if reader.fieldnames != list(FIELDS):
                raise ValueError("身份合并审计字段无效")
            previous = list(reader)
        if any(None in row or any(v is None for v in row.values()) for row in previous):
            raise ValueError("身份合并审计行无效")
    records = {}
    for row in [*previous, *rows]:
        row = {k: str(row[k]) for k in FIELDS}
        key = tuple(row[k] for k in ("league", "team_id", "canonical"))
        old = records.get(key)
        if old and all(old[k] == row[k] for k in FIELDS if k != "run_id"):
            continue
        records[key] = row
    if list(records.values()) == previous:
        return
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, FIELDS)
    writer.writeheader()
    writer.writerows(records.values())
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, output.getvalue().encode("utf-8"))


def _references(session, team_id, league=None):
    statement = select(Match).where(
        or_(Match.home_team_id == team_id, Match.away_team_id == team_id)
    )
    if league is not None:
        statement = statement.where(Match.league == league)
    return list(session.scalars(statement.order_by(Match.match_id)))


def _coverage(session):
    teams = [dict(id=t.id, name=t.name) for t in session.scalars(select(Team))]
    games = [
        dict(
            match_id=m.match_id,
            source=m.source,
            league=m.league,
            home_team_id=m.home_team_id,
            away_team_id=m.away_team_id,
            kickoff_utc=m.kickoff_utc,
        )
        for m in session.scalars(select(Match))
    ]
    return history_metrics(teams, games)


def _formal_entry(session, aliases, league, key, *, lookup=None):
    """Only a formal active same-provider ID authorizes cross-league history moves."""
    known = {}
    teams = lookup or _Teams(session, aliases)  # Exact names/aliases only; never calls resolve.
    for source_league in sorted(aliases):
        canonical = _canonical(aliases, source_league, key)
        if canonical is None:
            continue
        _active(aliases, source_league)
        if (source_league, key) in teams.collisions:
            raise ValueError("来源联赛同一规范球队对应多个生效的来源球队 ID")
        known[source_league] = aliases[source_league][key]
    if not known:
        return None, []
    names = (_canonical(aliases, origin, key) for origin in known)
    _assert_same_team(league, key, names, teams.one)
    # Check every global ID conflict before restricting the allowed targets.
    eligible = {
        origin: entry
        for origin, entry in known.items()
        if "binding_scope" not in entry or origin == league
    }
    if not eligible:
        return None, []
    entry = deepcopy(eligible.get(league, next(iter(eligible.values()))))
    scope = entry.get("binding_scope")
    if scope is not None and league not in scope.get("leagues", []):
        return None, []
    return entry, list(known)


def _daily_domestic_leagues():
    from zucai.cloud_apis import COMPETITION_CODES

    if APIF_LEAGUES == _DEFAULT_CONFIG_PATHS["apif"]:
        approved = provider_entries("apif", purpose="daily") | provider_entries(
            "apif", modes="nations"
        )
        apif = {code: entry["config"] for code, entry in approved.items()}
    else:
        apif = read_json(APIF_LEAGUES)
    if COMPETITIONS_PATH == _DEFAULT_CONFIG_PATHS["fdorg"]:
        fdorg, fdorg_codes = provider_config("fdorg"), daily_codes("fdorg")
    else:
        fdorg, fdorg_codes = read_json(COMPETITIONS_PATH), COMPETITION_CODES.split(",")
    return {
        "apif": {
            entry["league"]
            for entry in apif.values()
            if not entry.get("identity_only", False) and not entry.get("index_only", False)
        }
        - CUP_LEAGUES["apif"],
        "fdorg": {fdorg[code]["league"] for code in fdorg_codes} - CUP_LEAGUES["fdorg"],
    }


def _sfc_projection(session, match, game, pair):
    """An evidenced, empty SFC list row is not a second historical fixture."""
    if not (
        match.source == "c500"
        and match.match_id.startswith("c500:")
        and match.status == "scheduled"
        and match.league == game.league
        and (match.home_team_id, match.away_team_id) == pair
        and _utc(match.kickoff_utc) == _utc(game.kickoff_utc)
        and match.counterpart_id is None
        and session.scalar(select(Result.match_id).where(Result.match_id == match.match_id)) is None
        and session.scalar(select(Match.match_id).where(Match.counterpart_id == match.match_id))
        is None
    ):
        return False
    mappings = list(
        session.execute(
            select(SfcIssueMatch.seq, SfcIssue.snapshot)
            .join(SfcIssue, SfcIssue.issue_no == SfcIssueMatch.issue_no)
            .where(SfcIssueMatch.match_id == match.match_id)
        )
    )
    if not mappings:
        return False
    home, away = (session.get(Team, team_id).name for team_id in pair)
    for seq, snapshot in mappings:
        if not isinstance(snapshot, list):
            return False
        entries = [row for row in snapshot if isinstance(row, dict) and row.get("seq") == seq]
        if len(entries) != 1:
            return False
        row = entries[0]
        evidence, identity = row.get("mapping_evidence"), row.get("matched_identity")
        if not isinstance(evidence, dict) or not isinstance(identity, dict):
            return False
        if (
            row.get("match_id") != match.match_id
            or str(row.get("fixture_id")) != match.match_id.removeprefix("c500:")
            or row.get("mapping") != "matched"
            or row.get("league") != game.league
            or evidence.get("basis") != "sfc_own_fixture"
            or identity.get("source") != "c500"
            or identity.get("league") != game.league
            or (identity.get("home"), identity.get("away")) != (home, away)
        ):
            return False
        try:
            if any(
                _utc(value) != _utc(game.kickoff_utc)
                for value in (row.get("kickoff_utc"), identity.get("kickoff_utc"))
            ):
                return False
        except (AttributeError, TypeError, ValueError):
            return False
    return True


def _jc_links(session, games, existing, temporary_id, target_id):
    """Preflight every move; preserve JC checks and narrowly allow exact FDORG/FD pairs."""
    links = []
    reason = "同联赛三小时内规范身份已有比赛"
    projected = {
        game.match_id: tuple(
            target_id if team == temporary_id else team
            for team in (game.home_team_id, game.away_team_id)
        )
        for game in games
    }
    for game in games:
        conflicts = [
            match
            for match in existing
            if abs(_utc(game.kickoff_utc) - _utc(match.kickoff_utc)) <= WINDOW
        ]
        if not conflicts:
            continue
        pair = projected[game.match_id]
        if game.source == "fdorg" and any(match.source == "fd" for match in conflicts):
            conflicts = [
                match for match in conflicts if not _sfc_projection(session, match, game, pair)
            ]
            if len(conflicts) != 1 or conflicts[0].source != "fd":
                raise ValueError(reason)
            fd = conflicts[0]
            if _utc(game.kickoff_utc) != _utc(fd.kickoff_utc):
                raise ValueError("fd/fdorg 开球时刻不同")
            try:
                candidate = fd_counterpart.fdorg_candidate(
                    session, fd, projected_teams=projected, allow_apif_claims=False
                )
            except fd_counterpart.CounterpartConflict as exc:
                raise ValueError(str(exc)) from exc
            if candidate is None or candidate.match_id != game.match_id:
                raise ValueError("fdorg 候选无法唯一复核")
            links.append((game, fd))
            continue
        if len(conflicts) != 1 or conflicts[0].source != "jc":
            raise ValueError(reason)
        # Preserving the FD pointer requires an immutable proof. Legacy clocks
        # cannot be snapshotted, but still allow T41's original empty-pointer path.
        can_prove = game.source == "fdorg" and all(
            row.kickoff_utc
            == _utc(row.kickoff_utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
            for row in (game, conflicts[0])
        )
        try:
            candidate = jc_counterpart.late_jc_candidate(
                session, game, team_ids=pair, allow_fd_pointer=can_prove
            )
        except jc_counterpart.CounterpartConflict as exc:
            raise ValueError(reason) from exc
        if (
            candidate is None
            or candidate.match_id != conflicts[0].match_id
            or candidate.counterpart_id == game.match_id
        ):
            raise ValueError(reason)
        links.append((game, candidate))
    if {counterpart.source for _, counterpart in links} == {"jc", "fd"}:
        # T41's mixed conflict case remains conservative; T105 only adds the
        # FD exception without changing a league plan that also needs JC linking.
        raise ValueError(reason)
    return links


_FD_GROUP_CONFLICT = "FD 同场例外要求整支球队全部比赛检查通过"


def _rekey_fdorg(session, temporary_id, plans, report, *, uses_fd):
    """Stage proofs against projected IDs before publishing moves or audit rows."""
    # T105 requires all leagues to pass together for a stored FD pair. Otherwise
    # the atomic unit is one team in one league, as in the original T41 checks.
    groups = [plans] if uses_fd else [[plan] for plan in plans]
    ready = []
    for group in groups:
        proofs = [
            (game, peer, row)
            for _, _, _, links, row in group
            for game, peer in links
            if peer.source == "jc" and peer.counterpart_id is not None
        ]
        with session.begin_nested() if proofs else nullcontext() as savepoint:
            for target, _, games, _, _ in group:
                for game in games:
                    if game.home_team_id == temporary_id:
                        game.home_team_id = target.id
                    if game.away_team_id == temporary_id:
                        game.away_team_id = target.id
            for game, peer, row in proofs:
                try:
                    record_result_link(session, game, peer, datetime.now(UTC))
                except ValueError as exc:
                    savepoint.rollback()
                    for _, _, _, _, audit in group:
                        audit["reason"] = str(exc) if audit is row else _FD_GROUP_CONFLICT
                    report["skipped_conflicts"] += len(group)
                    report["status"] = "partial"
                    break
            else:
                ready.extend(group)
    return ready


def declined_evidence(decision, digest):
    """Keep the evidence stable when another league adds a binding to this club."""
    evidence = {
        key: decision[key]
        for key in (
            "provider",
            "league",
            "provider_team_id",
            "section",
            "reason",
            "origin_leagues",
            "sources",
            "checked_matches",
            "closest_matches",
            "evidence_matches",
            "closest_hours",
        )
        if key in decision
    }
    return json.dumps(
        dict(evidence, formal_aliases_sha256=digest), ensure_ascii=False, sort_keys=True
    )


def _automatic_evidence(decision, digest):
    source = decision["sources"][0]
    return dict(
        basis=AUTO,
        formal_aliases_sha256=digest,
        provider=decision["provider"],
        league=decision["league"],
        team_id=decision["provider_team_id"],
        pointer=source["pointer"],
        source_entry=decision["source_entry"],
        source_leagues=[s["league"] for s in decision["sources"]],
        sources=decision["sources"],
        canonical_team_row_id=decision["canonical_team_row_id"],
        checked_matches=decision["checked_matches"],
        closest_hours=decision["closest_hours"],
        closest_matches=decision["closest_matches"],
    )


def automatic_plan(session, decision, run_id, digest):
    """Use the identical APIF preflight and savepoint for either reconcile entrypoint."""
    league, key = decision["league"], decision["provider_team_id"]
    old = session.get(Team, decision["provisional_team_row_id"])
    target = session.get(Team, decision["canonical_team_row_id"])
    binding = f"apif:{league}:team:{key}"
    row = dict(
        run_id=run_id,
        league=league,
        team_id=key,
        provisional_team_row_id=old.id,
        canonical=target.name,
        matches_rekeyed=0,
        alias_status="automatic",
        alias_source=json.dumps(
            _automatic_evidence(decision, digest), ensure_ascii=False, sort_keys=True
        ),
        reason="",
    )
    if old.aliases:
        row["reason"] = "临时身份 aliases 非空"
        return row, None
    ids = {m["match_id"] for m in decision["matches"]}
    games = [m for m in _references(session, old.id, league) if m.match_id in ids]
    if (
        not games
        or len(games) != len(ids)
        or any(target.id in (m.home_team_id, m.away_team_id) for m in games)
    ):
        row["reason"] = "临时身份比赛组变化或主客队相同"
        return row, None
    return row, _apif_plan(
        session, old, target, binding, games, row, _references(session, target.id, league)
    )


def _apif_plan(session, temporary, target, binding, games, row, existing):
    conflicts = set()
    try:
        links = _jc_links(session, games, existing, temporary.id, target.id)
    except ValueError:
        conflicts = {
            m.match_id
            for m in games
            if any(
                abs(_utc(m.kickoff_utc) - _utc(other.kickoff_utc)) <= WINDOW for other in existing
            )
        }
        links = []
    return IdentityMove(temporary, target, binding, games, row, conflicts, links)


# Enabling this requires owner approval after the full T237-1 reconciliation.
DAILY_AUTO_MERGE = False
DAILY_LIMIT = 10


def merge_daily(database, run_id):
    """Narrow the ordinary transaction to new automatic decisions, never approvals."""
    if not DAILY_AUTO_MERGE:
        return ""
    groups = {}
    try:
        report = reconcile(database, run_id, _daily=groups)
    except Exception:
        LOG.exception("每天并队出错，回滚后照常出预测")
        failed = list(groups.values()) or ["核对名单时出错，未能列出各组"]
    else:
        if len(groups) > DAILY_LIMIT:
            return (
                f"程序自己认了 {len(groups)} 组要并，超过 {DAILY_LIMIT} 组，"
                "一组都没并，请派全量并队。"
            )
        failed = report.get("failed_groups", [])
    return f"每天并队没并上：{'、'.join(failed)}。预测照常。" if failed else ""


def reconcile(database, run_id, *, allow_legacy_reuse=False, _preview=None, _daily=None):
    """The legacy flag is accepted for compatibility, never as merge authority."""
    del allow_legacy_reuse
    database = Path(database)
    if not database.is_file():
        raise ValueError("待合并数据库不存在")
    paths = {"apif": Path(ALIASES), "fdorg": Path(FDORG_ALIASES)}
    formal = {provider: read_json(path) for provider, path in paths.items()}
    if _preview is not None:
        formal["apif"] = _preview.aliases
    for provider, aliases in formal.items():
        validate_approvals(aliases, require_metadata=provider == "apif")
    hashes = {
        provider: hashlib.sha256(path.read_bytes()).hexdigest() for provider, path in paths.items()
    }
    if _preview is not None:
        hashes["apif"] = _preview.digest
    daily_leagues = _daily_domestic_leagues()
    geography, exclusions = load_geography(), load_exclusions()
    engine = get_engine(database)
    report = dict(
        status="complete",
        operation="reconcile",
        requests=0,
        merged_teams=0,
        rekeyed_matches=0,
        deleted_teams=0,
        skipped_conflicts=0,
        skipped_identity_guard=0,
        skipped_unlisted_leagues=0,
        unresolved_pairs=0,
    )
    merged, rekeyed = set(), set()
    audits = {provider: [] for provider in paths}
    guard_rows = {provider: {} for provider in paths}
    relinks = []
    fd_relinks = []
    previous_audits = {}
    try:
        with session_scope(engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            if _preview is None and _daily is None:
                report["coverage_before"] = _coverage(session)
                # Flush before the provider lookups and the raw SQLite club index take snapshots.
                counts = create_first_teams(session, FIRST_TEAM_APPROVALS, formal["apif"])
                for field, count in zip(FIRST_TEAM_COUNTS, counts, strict=True):
                    if count:
                        report[field] = count
            excluded = excluded_database_matches(session, exclusions)
            provisional = [
                t
                for t in session.scalars(select(Team).order_by(Team.id))
                if PROVISIONAL.fullmatch(t.name)
            ]
            pending = []
            competitions = defaultdict(set)
            for mid, home, away, league in session.execute(
                select(Match.match_id, Match.home_team_id, Match.away_team_id, Match.league)
            ):
                if mid in excluded:
                    continue
                competitions[home].add(league)
                competitions[away].add(league)
            lookups = {provider: _Teams(session, aliases) for provider, aliases in formal.items()}
            raw = session.connection().connection.driver_connection
            rules = (
                {
                    provider: ClubIndex(raw, provider, aliases, excluded=excluded).decisions
                    for provider, aliases in formal.items()
                }
                if _preview is None
                else {}
            )
            if _daily is not None:
                # Count under the same write lock as the moves, before changing any row.
                for provider, decisions in rules.items():
                    for (league, pid), decision in decisions.items():
                        if decision["section"] == "automatic" and not _canonical(
                            formal[provider], league, pid
                        ):
                            _daily[provider, league, pid] = (
                                f"{provider} {league}／{pid} {decision['canonical']}"
                            )
                if not _daily or len(_daily) > DAILY_LIMIT:
                    session.rollback()
                    return report
            else:
                audit_database_exclusions(
                    guard_rows["apif"],
                    excluded,
                    [session.get(Match, mid) for mid in excluded],
                    formal["apif"],
                )
            for temporary in provisional:
                provider, key = PROVISIONAL.fullmatch(temporary.name).groups()
                aliases = formal[provider]
                all_games = _references(session, temporary.id) if provider == "fdorg" else []
                lookup = lookups[provider]
                leagues = sorted(competitions[temporary.id])
                plans, targets = [], {}
                existing_by_target_league = {}
                blocked = False
                for league in leagues:
                    if _daily is not None and (provider, league, key) not in _daily:
                        blocked = True  # Keep the FDORG whole-team guard for linked FD fixtures.
                        continue
                    automatic = rules.get(provider, {}).get((league, key))
                    if (
                        league not in aliases
                        and league not in daily_leagues[provider]
                        and not (automatic and automatic["section"] == "automatic")
                    ):
                        report["skipped_unlisted_leagues"] += 1
                        blocked = True
                        if provider == "fdorg" and not automatic:
                            continue
                    row = dict(
                        run_id=run_id,
                        league=league,
                        team_id=key,
                        provisional_team_row_id=temporary.id,
                        canonical="",
                        matches_rekeyed=0,
                        alias_status="",
                        alias_source="",
                        reason="",
                    )
                    direct = _canonical(aliases, league, key)
                    if direct is None and not (automatic and automatic["section"] == "automatic"):
                        candidate = aliases.get(league, {}).get(key, {})
                        row["reason"] = (
                            "目标赛事对照待批准"
                            if candidate.get("status") == "proposed"
                            else "本赛事没有批准条目"
                        )
                        if automatic:
                            row.update(
                                reason=automatic["reason"],
                                canonical=automatic.get("canonical", ""),
                                alias_source=declined_evidence(automatic, hashes[provider]),
                            )
                            guard_reason = row["reason"]
                            if geography.by_league(provider, league) is None and row["canonical"]:
                                guard_reason = "需人工核，目标赛事未登记国家或足联"
                            if guard_reason.startswith(("国别", "需人工核")):
                                record_block(
                                    guard_rows[provider],
                                    league,
                                    key,
                                    row["canonical"],
                                    guard_reason,
                                    [m["match_id"] for m in automatic["matches"]],
                                )
                        if league in daily_leagues[provider] and any(
                            _canonical(aliases, origin, key) for origin in aliases
                        ):
                            if not automatic:
                                row["reason"] = "目标联赛正式别名未传播"
                            report["skipped_conflicts"] += 1
                            report["status"] = "partial"
                        elif league in aliases:
                            report["unresolved_pairs"] += 1
                        audits[provider].append(row)
                        blocked = True
                        continue
                    if automatic and provider == "apif":
                        row, plan = automatic_plan(session, automatic, run_id, hashes[provider])
                        audits[provider].append(row)
                        if plan is not None:
                            pending.append(plan)
                        else:
                            report["skipped_conflicts"] += 1
                            report["status"] = "partial"
                        continue
                    try:
                        if automatic:
                            origins = [s["league"] for s in automatic["sources"]]
                            entry = aliases[origins[0]][key]
                        else:
                            entry, origins = _formal_entry(
                                session, aliases, league, key, lookup=lookup
                            )
                        if entry is None:
                            report["unresolved_pairs"] += 1
                            blocked = True
                            continue
                        entries = {**aliases.get(league, {}), key: entry}
                        canonical = _canonical({league: entries}, league, key)
                        row.update(
                            canonical=canonical,
                            alias_status=entry["status"],
                            alias_source=json.dumps(
                                dict(
                                    formal_aliases_sha256=hashes[provider],
                                    kind="same_provider_id",
                                    basis="本赛事批准条目",
                                    provider=provider,
                                    source_leagues=origins,
                                    source_entries={
                                        origin: aliases[origin][key] for origin in origins
                                    },
                                    evidence=entry.get("evidence", []),
                                    league=league,
                                    team_id=key,
                                ),
                                ensure_ascii=False,
                                sort_keys=True,
                            ),
                        )
                        if automatic:
                            row.update(
                                alias_status="automatic",
                                alias_source=json.dumps(
                                    _automatic_evidence(automatic, hashes[provider]),
                                    ensure_ascii=False,
                                    sort_keys=True,
                                ),
                            )
                        target_entry = aliases.get(league, {}).get(key, {})
                        if (
                            target_entry.get("status") == "proposed"
                            and "binding_scope" in target_entry
                        ):
                            raise ValueError("目标赛事对照待批准")
                        games = _references(session, temporary.id, league)
                        if provider == "apif":
                            audit_database_exclusions(
                                guard_rows[provider], excluded, games, aliases
                            )
                            games = [game for game in games if game.match_id not in excluded]
                            if not games:
                                blocked = True
                                continue
                        if (
                            not automatic
                            and "binding_scope" not in entry
                            and (
                                reason := legacy_reuse_reason(
                                    geography, provider, aliases, league, key, origins
                                )
                            )
                        ):
                            record_block(
                                guard_rows[provider],
                                league,
                                key,
                                canonical,
                                reason,
                                (game.match_id for game in games),
                            )
                            row["reason"] = reason
                            audits[provider].append(row)
                            blocked = True
                            continue
                        if canonical.casefold().startswith(("apif:", "fdorg:")):
                            raise ValueError("规范队名使用了来源 ID 保留前缀")
                        resolved = dict(aliases)
                        resolved[league] = entries
                        teams = lookup if league in origins else _Teams(session, resolved)
                        if (league, key) in teams.collisions:
                            raise ValueError("同一规范球队对应多个生效的来源球队 ID")
                        target = teams.one(canonical)
                        if target is None:
                            raise ValueError("规范球队在库中缺失")
                        if target.id == temporary.id or PROVISIONAL.fullmatch(target.name):
                            raise ValueError("规范身份仍为临时球队")
                        targets[target.id] = target
                        if temporary.aliases:
                            raise ValueError("临时身份 aliases 非空")
                        prefix = f"{provider}:{league}:team:"
                        binding = prefix + key
                        owner = teams.one(binding)
                        if owner and owner.id != target.id:
                            raise ValueError("来源 ID 已绑定其他球队")
                        if any(a.startswith(prefix) and a != binding for a in target.aliases):
                            raise ValueError(f"规范球队已有不同的本联赛 {provider.upper()} ID")
                        if not automatic and any(
                            not binding_scope_allows(entry, league, kickoff_utc=m.kickoff_utc)
                            for m in games
                        ):
                            raise ValueError("binding_scope does not authorize every target match")
                        if any(m.source != provider for m in games):
                            raise ValueError(f"临时身份被非 {provider.upper()} 比赛引用")
                        existing = _references(session, target.id, league)
                        existing_by_target_league[target.id, league] = existing
                        if provider == "apif":
                            pending.append(
                                _apif_plan(
                                    session, temporary, target, binding, games, row, existing
                                )
                            )
                            audits[provider].append(row)
                            continue
                        links = _jc_links(session, games, existing, temporary.id, target.id)
                        plans.append((target, binding, games, links, row))
                    except ValueError as exc:
                        row["reason"] = str(exc)
                        report["skipped_conflicts"] += 1
                        report["status"] = "partial"
                        blocked = True
                    audits[provider].append(row)
                # The new FD exception is atomic for the entire placeholder team,
                # including unlisted leagues and failures before link preflight.
                # Keep T29/T41/T68 per-league behavior for all unrelated old paths.
                uses_fd = False
                if provider == "fdorg":
                    for target in targets.values():
                        for league in leagues:
                            cache_key = target.id, league
                            if cache_key not in existing_by_target_league:
                                existing_by_target_league[cache_key] = _references(
                                    session, target.id, league
                                )
                            fd_times = [
                                _utc(match.kickoff_utc)
                                for match in existing_by_target_league[cache_key]
                                if match.source == "fd"
                            ]
                            if any(
                                abs(_utc(game.kickoff_utc) - when) <= WINDOW
                                for game in all_games
                                if game.league == league
                                for when in fd_times
                            ):
                                uses_fd = True
                                break
                        if uses_fd:
                            break
                if uses_fd and blocked:
                    for _, _, _, _, row in plans:
                        row["reason"] = _FD_GROUP_CONFLICT
                        report["skipped_conflicts"] += 1
                    report["status"] = "partial"
                    plans = []
                plans = _rekey_fdorg(session, temporary.id, plans, report, uses_fd=uses_fd)
                for target, binding, games, links, row in plans:
                    rekeyed.update(game.match_id for game in games)
                    for game, counterpart in links:
                        if counterpart.source == "fd":
                            if game.counterpart_id != counterpart.match_id:
                                game.counterpart_id = counterpart.match_id
                                fd_relinks.append(
                                    dict(
                                        fdorg_id=game.match_id,
                                        fd_id=counterpart.match_id,
                                        league=game.league,
                                        fdorg_kickoff_utc=game.kickoff_utc,
                                        fd_kickoff_utc=counterpart.kickoff_utc,
                                        outcome="linked",
                                        reason="reconcile",
                                        candidates=[counterpart.match_id],
                                    )
                                )
                        else:
                            # The only occupied JC pointer admitted by _jc_links is
                            # an unstored FD reference, already proved in _rekey_fdorg.
                            keep_fd = counterpart.counterpart_id is not None
                            if not keep_fd:
                                counterpart.counterpart_id = game.match_id
                            relinks.append(
                                dict(
                                    api_id=game.match_id,
                                    jc_id=counterpart.match_id,
                                    league=game.league,
                                    api_kickoff_utc=game.kickoff_utc,
                                    jc_kickoff_utc=counterpart.kickoff_utc,
                                    outcome="linked",
                                    reason="reconcile_fd_pointer" if keep_fd else "reconcile",
                                    candidates=[counterpart.match_id],
                                )
                            )
                    if binding not in target.aliases:
                        target.aliases.append(binding)
                    if row["alias_status"] == "automatic":
                        remember_auto(target, binding)
                    session.flush()
                    merged.add(temporary.id)
                    row.update(
                        matches_rekeyed=len(games),
                        reason="merged_and_linked" if links else "merged",
                    )
                if temporary.id in merged and not _references(session, temporary.id):
                    report["deleted_teams"] += delete_if_unused(session, temporary, plans[-1][4])
            completed = {}
            # Feeds contain the fixture index but not necessarily the technical
            # rows themselves. T154 and the frozen reader both receive this
            # manifest-bound audit, never an unfrozen sidecar.
            redirects = []
            external = (database.parent / "state/stats_rows_manifest.json").exists()
            for plan, ok in apply_moves(session, pending):
                if not ok:
                    report["skipped_conflicts"] += 1
                    report["status"] = "partial"
                    continue
                if plan.row["alias_status"] == "automatic":
                    remember_auto(plan.target, plan.binding)
                for game, counterpart in plan.links:
                    counterpart.counterpart_id = game.match_id
                    relinks.append(
                        dict(
                            api_id=game.match_id,
                            jc_id=counterpart.match_id,
                            league=game.league,
                            api_kickoff_utc=game.kickoff_utc,
                            jc_kickoff_utc=counterpart.kickoff_utc,
                            outcome="linked",
                            reason="reconcile",
                            candidates=[counterpart.match_id],
                        )
                    )
                merged.add(plan.temporary.id)
                rekeyed.update(m.match_id for m in plan.games)
                plan.row.update(
                    matches_rekeyed=len(plan.games),
                    reason="merged_and_linked"
                    if plan.links or json.loads(plan.row["alias_source"]).get("verified_groups")
                    else "merged",
                )
                evidence = json.loads(plan.row["alias_source"])
                if external or evidence.get("technical_rows"):
                    evidence["canonical_team_row_id"] = plan.target.id
                    redirects.append(
                        dict(
                            plan.row,
                            reason="ordinary_identity_merged",
                            alias_source=json.dumps(evidence, ensure_ascii=False, sort_keys=True),
                        )
                    )
                completed[plan.temporary.id] = plan
                if _preview is not None:
                    _preview.record(plan)
            for plan in completed.values():
                report["deleted_teams"] += delete_if_unused(session, plan.temporary, plan.row)
            if _preview is not None:
                _preview.finish(session, audits["apif"])
                session.rollback()
                return report
            if _daily is None:
                report["coverage_after"] = _coverage(session)
            else:
                waiting = _daily.copy()
                for provider, rows in audits.items():
                    for row in rows:
                        if row["matches_rekeyed"]:
                            key = provider, row["league"], row["team_id"]
                            waiting.pop(key)
                            evidence = json.loads(row["alias_source"])
                            evidence["daily_utc"] = datetime.now(UTC).isoformat()
                            evidence["match_ids"] = [
                                m["match_id"] for m in rules[provider][key[1:]]["matches"]
                            ]
                            row["alias_source"] = json.dumps(
                                evidence, ensure_ascii=False, sort_keys=True
                            )
                report["failed_groups"] = list(waiting.values())
            if not merged and not any(report.get(field) for field in FIRST_TEAM_COUNTS):
                # A rejected savepoint must not increment SQLite's change counter.
                session.rollback()
            for provider, rows in audits.items():
                audit_path = database.parent / f"state/audit/{provider}_identity_merges.csv"
                if not rows and (_daily is not None or not audit_path.exists()):
                    continue
                previous_audits[audit_path] = (
                    audit_path.read_bytes() if audit_path.exists() else None
                )
                write_audit(audit_path, rows)
            if redirects:
                audit_path = database.parent / "state/audit/apif_scoped_identity_merges.csv"
                previous_audits[audit_path] = (
                    audit_path.read_bytes() if audit_path.exists() else None
                )
                write_audit(audit_path, redirects)
            for provider, decisions in guard_rows.items():
                if not decisions:
                    continue
                audit_path = database.parent / f"state/audit/{provider}_identity_guard.csv"
                previous_audits[audit_path] = (
                    audit_path.read_bytes() if audit_path.exists() else None
                )
                write_guard_audit(audit_path, decisions, operation="reconcile", run_id=run_id)
            if relinks:
                audit_path = database.parent / "state/audit/jc_relink.csv"
                previous_audits[audit_path] = (
                    audit_path.read_bytes() if audit_path.exists() else None
                )
                jc_counterpart._write_audit(audit_path, relinks)
            if fd_relinks:
                audit_path = database.parent / "state/audit/fdorg_relink.csv"
                previous_audits[audit_path] = (
                    audit_path.read_bytes() if audit_path.exists() else None
                )
                fd_counterpart._write_audit(audit_path, fd_relinks)
    except Exception:
        # session_scope has rolled back; don't leave a successful audit of a failed commit.
        for audit_path, previous_audit in previous_audits.items():
            try:
                if previous_audit is None:
                    audit_path.unlink(missing_ok=True)
                elif not audit_path.exists() or audit_path.read_bytes() != previous_audit:
                    _atomic_write(audit_path, previous_audit)
            except OSError:
                LOG.exception("数据库已回滚，但恢复身份合并审计失败；本轮不得发布")
        raise
    finally:
        engine.dispose()
    report.update(
        merged_teams=len(merged),
        rekeyed_matches=len(rekeyed),
        skipped_identity_guard=sum(map(len, guard_rows.values())),
    )
    LOG.info(
        "APIF/FDORG 身份合并 %d 队，重定向 %d 场，冲突跳过 %d，"
        "非正式表赛事跳过 %d，身份防线跳过 %d",
        len(merged),
        len(rekeyed),
        report["skipped_conflicts"],
        report["skipped_unlisted_leagues"],
        report["skipped_identity_guard"],
    )
    return report


def write_summary(report):
    import os

    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as stream:
            stream.write(
                f"### APIF/FDORG 存量身份合并：{report['status']}\n\n"
                f"合并临时球队 {report['merged_teams']}；删除空临时行 {report['deleted_teams']}；"
                f"重定向不同比赛 {report['rekeyed_matches']}；"
                f"冲突跳过 {report['skipped_conflicts']}；"
                f"身份防线跳过 {report['skipped_identity_guard']} 个联赛/ID 决定；"
                f"非正式表赛事跳过 {report['skipped_unlisted_leagues']} 个联赛/ID；"
                f"尚无生效别名 {report['unresolved_pairs']} 个联赛/ID。\n\n"
                "不请求 API，不改 match_id、赛果或冻结预测。"
                "审计：state/audit/ 下的 apif/fdorg_identity_merges.csv 与 "
                "apif/fdorg_identity_guard.csv。\n\n"
            )
            for title, key in (("合并前", "coverage_before"), ("合并后", "coverage_after")):
                stream.write(
                    f"#### {title}\n\n" + "\n\n".join(coverage_lines(report[key])) + "\n\n"
                )
