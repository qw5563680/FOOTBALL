"""Explicit offline consolidation for approved scoped APIF identities.

Identity projection is league-local and precedes counterpart validation, so two
provisional opponents do not deadlock. Neither route permission nor results change.
"""

import argparse
import json
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from sqlalchemy import select, text

from zucai.db import get_engine, session_scope
from zucai.identity_clubs import ClubIndex, remember_auto
from zucai.injuries_identity import KICKOFF_TOLERANCE
from zucai.league_registry import load_registry
from zucai.models import ApifFixtureIndex, Match, Team
from zucai.national_match_links import national_jc_candidate
from zucai.national_team_scope import NATIONS, RENAMED_NATIONAL_PREFIX
from zucai.nations import SENIOR_CATEGORY, senior_approval
from zucai.predict.goal_pricing.same_level_form import competition_kind
from zucai.sfc_notice_approvals import (
    RENAMED_PREFIX,
    approved_binding,
    load_approvals,
    validate_current,
)
from zucai.sources import jc_counterpart
from zucai.sources.apif_aliases import binding_scope_allows, validate_approvals
from zucai.sources.apif_command import ALIASES
from zucai.sources.apif_identity_guard import (
    audit_database_exclusions,
    excluded_database_matches,
    load_exclusions,
    write_guard_audit,
)
from zucai.sources.apif_ingest import _Teams
from zucai.sources.apif_move import IdentityMove, apply_moves, delete_if_unused
from zucai.sources.apif_national_identity import (
    conflicting_national_ids,
    scoped_national_aliases,
    validate_national_binding,
)
from zucai.sources.apif_reconcile import (
    _formal_entry,
    _references,
    automatic_plan,
    declined_evidence,
    write_audit,
)
from zucai.sources.apif_stats import instant
from zucai.sources.base import _atomic_write
from zucai.sources.teams import normalize_team

_APPLIED = {
    "scoped_identity_merged",
    "scoped_national_renamed",
    "scoped_national_binding_added",
    "scoped_sfc_notice_renamed",
}


def _audit_row(run_id, league, key, temporary, entry, aliases_sha):
    return dict(
        run_id=run_id,
        league=league,
        team_id=key,
        provisional_team_row_id=temporary.id if temporary is not None else "",
        canonical=entry.get("canonical", ""),
        matches_rekeyed=0,
        alias_status=entry.get("status", ""),
        reason="",
        alias_source=json.dumps(
            dict(
                basis="本赛事批准条目",
                formal_aliases_sha256=aliases_sha,
                entry=entry,
                verified_utc=datetime.now(UTC).isoformat(),
            ),
            ensure_ascii=False,
            sort_keys=True,
        ),
    )


def _notice_rename(session, teams, key, entry, approvals, row, excluded):
    league = row["league"]
    decision = approved_binding(approvals, league, key, entry)
    evidence = decision["evidence"]
    team = session.get(Team, evidence[f"{evidence['side']}_team_id"])
    row["provisional_team_row_id"] = team.id if team is not None else ""
    marker = RENAMED_PREFIX + key
    renamed = team is not None and marker in team.aliases
    validate_current(session, teams, key, decision, team, renamed=renamed)
    if renamed:
        return False
    if evidence["match_id"] in excluded:
        raise ValueError("体彩通知见证比赛被身份核验排除")
    _formal_entry(session, teams.aliases, league, key)
    source = json.loads(row["alias_source"])
    source.update(
        previous_name=team.name,
        canonical_team_row_id=team.id,
        affected_matches=len(_references(session, team.id)),
        t175_approval=decision,
    )
    team.name = decision["canonical"]
    team.aliases.extend((marker, f"apif:{league}:team:{key}"))
    teams.owners[source["previous_name"]].pop(team.id, None)
    teams.remember(team)
    row.update(
        reason="scoped_sfc_notice_renamed",
        alias_source=json.dumps(source, ensure_ascii=False, sort_keys=True),
    )
    return True


def _scoped_fixture_indexes(session, games, league, code, temporary, key):
    """An indexed APIF match can keep its original evidence under the same rekey."""
    by_id = {game.match_id: game for game in games}
    indexes = []
    for index in session.scalars(
        select(ApifFixtureIndex).where(ApifFixtureIndex.match_id.in_(by_id))
    ):
        game = by_id[index.match_id]
        side = "home" if game.home_team_id == temporary.id else "away"
        if (
            f"apif:{index.provider_fixture_id}" != game.match_id
            or index.provider != "apif"
            or index.league != league
            or index.provider_league_id != int(code)
            or abs(instant(index.kickoff_utc) - instant(game.kickoff_utc)) > KICKOFF_TOLERANCE
            or index.home_team_id != game.home_team_id
            or index.away_team_id != game.away_team_id
            or getattr(index, f"{side}_provider_id") != int(key)
        ):
            raise ValueError("国家队接口比赛索引的赛事、开球或主客编号不一致")
        indexes.append((index, side))
    return indexes


def _jc_link(session, game, report, relinks, *, national=False):
    row = dict(
        api_id=game.match_id,
        league=game.league,
        api_kickoff_utc=game.kickoff_utc,
    )
    try:
        target = (national_jc_candidate if national else jc_counterpart.late_jc_candidate)(
            session, game
        )
        if target is not None and target.counterpart_id != game.match_id:
            target.counterpart_id = game.match_id
            report["linked"] += 1
            relinks.append(
                dict(
                    **row,
                    jc_id=target.match_id,
                    jc_kickoff_utc=target.kickoff_utc,
                    outcome="linked",
                    reason="t156_national_reconcile" if national else "scoped_reconcile",
                    candidates=[target.match_id],
                )
            )
    except jc_counterpart.CounterpartConflict as exc:
        report["pending_links"].append(
            dict(
                match_id=game.match_id,
                league=game.league,
                reason=str(exc),
                candidates=exc.candidates,
            )
        )
        relinks.append(
            dict(
                **row,
                jc_id="",
                jc_kickoff_utc="",
                outcome="skipped",
                reason=str(exc),
                candidates=exc.candidates,
            )
        )


def reconcile_scoped(database, codes, run_id, *, aliases_path=None, notice_approvals_path=None):
    database = Path(database)
    if not database.is_file():
        raise ValueError("待合并数据库不存在")
    path = Path(aliases_path or ALIASES)
    raw = path.read_bytes()
    aliases = json.loads(raw)
    validate_approvals(aliases, require_metadata=True)
    aliases_sha = sha256(raw).hexdigest()
    national_review = {}
    aliases, national_bindings = scoped_national_aliases(
        aliases, aliases_sha, decisions=national_review
    )
    exclusions = load_exclusions()
    from zucai.jc_catalogue_kickoffs import APPROVED_ROUTE_IDS, cup_identity_route

    registry = load_registry()["providers"]["apif"]
    codes = sorted(set(str(c) for c in codes))
    allowed = {
        c
        for c in codes
        if (c in APPROVED_ROUTE_IDS or cup_identity_route(c, registry.get(c)))
        and c in registry
        and registry[c]["status"] == "verified"
        and registry[c].get("mode") == "import"
    }
    nations_route = registry.get("5", {})
    if (
        nations_route.get("status") == "verified"
        and nations_route.get("mode") == "nations"
        and any(
            senior_approval(aliases[NATIONS][key])
            for league, key in national_bindings
            if league == NATIONS
        )
    ):
        allowed.add("5")
    if not codes or set(codes) - allowed:
        raise ValueError("须明确选择已核验的 import 路线")
    notice_approvals = (
        load_approvals(notice_approvals_path)
        if any(
            "t175_evidence_sha256" in entry
            for code in codes
            for entry in aliases.get(registry[code]["config"]["league"], {}).values()
        )
        else {}
    )
    report = dict(
        operation="scoped-reconcile",
        requests=0,
        daily_changed=False,
        rekeyed_matches=0,
        linked=0,
        pending_links=[],
        decisions=[],
    )
    audit_path = database.parent / "state/audit/apif_scoped_identity_merges.csv"
    link_path = database.parent / "state/audit/jc_relink.csv"
    guard_path = database.parent / "state/audit/apif_identity_guard.csv"
    previous = {
        p: p.read_bytes() if p.exists() else None for p in (audit_path, link_path, guard_path)
    }
    guard_rows = {}
    engine = get_engine(database)
    moved, audit, relinks, national_links = set(), [], [], set()
    try:
        with session_scope(engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            excluded = excluded_database_matches(session, exclusions)
            national_conflicts = conflicting_national_ids(session, national_bindings)
            rules = ClubIndex(
                session.connection().connection.driver_connection,
                "apif",
                json.loads(raw),
                excluded=excluded,
            )
            for code in codes:
                league = registry[code]["config"]["league"]
                teams = _Teams(session, aliases)
                plans = []
                # Only the national path below may issue decisions about its
                # own approvals, holds and conflicts during scoped reconciliation.
                location = rules.geography.by_league("apif", league)
                national_competition = competition_kind(league) == "national" or (
                    location is not None and location.kind == "national"
                )
                for (competition, key), decision in rules.decisions.items():
                    if (
                        league != competition
                        or national_competition
                        or (league, key) in national_bindings
                        or key not in rules.active
                    ):
                        continue
                    if decision["section"] == "automatic":
                        row, plan = automatic_plan(session, decision, run_id, aliases_sha)
                        if plan is not None:
                            plans.append(plan)
                            continue
                    else:
                        temporary = session.get(Team, decision["provisional_team_row_id"])
                        row = _audit_row(run_id, league, key, temporary, {}, aliases_sha)
                        row.update(
                            reason=decision["reason"],
                            canonical=decision.get("canonical", ""),
                            alias_source=declined_evidence(decision, aliases_sha),
                        )
                    audit.append(row)
                for key in sorted(
                    national_review["held"].keys() | national_review["approved"].keys()
                ):
                    if (league, key) in national_bindings:
                        continue
                    temporary = teams.one(f"apif:team:{key}") or teams.one(
                        f"{RENAMED_NATIONAL_PREFIX}{key}"
                    )
                    if temporary is None or not _references(session, temporary.id, league):
                        continue
                    entry = national_review["approved"].get(key, {})
                    row = _audit_row(run_id, league, key, temporary, entry, aliases_sha)
                    row["reason"] = national_review["held"].get(
                        key, "此赛事不在已批准国家队适用范围，或已有独立赛事批准"
                    )
                    audit.append(row)
                for key, entry in sorted(aliases.get(league, {}).items()):
                    if "t175_evidence_sha256" in entry:
                        row = _audit_row(run_id, league, key, None, entry, aliases_sha)
                        try:
                            if not _notice_rename(
                                session, teams, key, entry, notice_approvals, row, excluded
                            ):
                                continue
                        except ValueError as exc:
                            row["reason"] = str(exc)
                        audit.append(row)
                        continue
                    if entry.get("status") != "approved" or "binding_scope" not in entry:
                        continue  # This entry cannot authorize any legacy migration.
                    if code == "5" and not senior_approval(entry):
                        continue  # Keep the original European scope from authorizing new moves.
                    new_national = (league, key) in national_bindings and senior_approval(entry)
                    provisional = f"apif:team:{key}"
                    marker = f"{RENAMED_NATIONAL_PREFIX}{key}"
                    temporary = teams.one(provisional)
                    named = teams.one(marker) if new_national else None
                    temporary = temporary or named
                    if temporary is None:
                        continue
                    row = _audit_row(run_id, league, key, temporary, entry, aliases_sha)
                    try:
                        if senior_approval(entry) and not new_national:
                            raise ValueError("国家队新增证据须在已批准的国家队编号表内")
                        if (league, key) in national_bindings:
                            validate_national_binding(
                                teams,
                                key,
                                entry,
                                national_conflicts,
                                session=session,
                                allow_rename=new_national,
                            )
                        _formal_entry(session, aliases, league, key)
                        target = teams.one(normalize_team(entry["canonical"]))
                        rename = new_national and target is None
                        if named is not None and (named is not temporary or named is not target):
                            raise ValueError("已定名国家队的接口编号或规范行冲突")
                        if named is None and (temporary.name != provisional or temporary.aliases):
                            raise ValueError("临时身份名称或 aliases 冲突")
                        if rename:
                            target = temporary
                        elif target is None or target.name.startswith(("apif:", "fdorg:")):
                            raise ValueError("规范身份缺失或仍为临时身份")
                        if (league, key) in teams.collisions:
                            raise ValueError("同联赛规范身份对应多个来源编号")
                        binding = f"apif:{league}:team:{key}"
                        owner = teams.one(binding)
                        if owner is not None and owner.id != target.id:
                            raise ValueError("来源编号已绑定其他球队")
                        prefix = f"apif:{league}:team:"
                        if any(a.startswith(prefix) and a != binding for a in target.aliases):
                            raise ValueError("规范身份已有另一个同联赛来源编号")
                        same_row = target is temporary and new_national
                        if same_row and binding in target.aliases:
                            continue
                        references = _references(session, temporary.id, league)
                        if any(m.source != "apif" for m in references):
                            raise ValueError("临时身份被非 APIF 比赛引用")
                        games = [
                            m
                            for m in references
                            if binding_scope_allows(entry, league, kickoff_utc=m.kickoff_utc)
                        ]
                        audit_database_exclusions(
                            guard_rows, excluded, games, aliases, scoped_only=True
                        )
                        games = [game for game in games if game.match_id not in excluded]
                        if not games:
                            if new_national and references:
                                row["reason"] = "本赛事比赛未通过获批开球范围或身份核验"
                                audit.append(row)
                            continue
                        if new_national:
                            _scoped_fixture_indexes(session, games, league, code, temporary, key)
                            source = json.loads(row["alias_source"])
                            source["canonical_team_row_id"] = target.id
                            if rename:
                                source["previous_name"] = provisional
                            row["alias_source"] = json.dumps(
                                source, ensure_ascii=False, sort_keys=True
                            )
                        if same_row:
                            if rename:
                                target.name = entry["canonical"]
                                target.aliases.append(marker)
                            target.aliases.append(binding)
                            teams.remember(target)
                            row["reason"] = (
                                "scoped_national_renamed"
                                if rename
                                else "scoped_national_binding_added"
                            )
                            audit.append(row)
                            continue
                        if not new_national:
                            # Legacy unverified index shells are not authority to rekey.
                            for index, _side in _scoped_fixture_indexes(
                                session, games, league, code, temporary, key
                            ):
                                if not index.evidence:
                                    raise ValueError("已有接口快照缺少核对证据")
                        conflicts = set()
                        if not new_national:
                            from zucai.sources.fd_ingest import WINDOW
                            from zucai.sources.fd_verify import _utc

                            existing = _references(session, target.id, league)
                            conflicts = {
                                m.match_id
                                for m in games
                                if any(
                                    abs(_utc(m.kickoff_utc) - _utc(other.kickoff_utc)) <= WINDOW
                                    for other in existing
                                )
                            }
                        plans.append(
                            IdentityMove(
                                temporary, target, binding, games, row, conflicts, [], scoped=True
                            )
                        )
                    except ValueError as exc:
                        row["reason"] = str(exc)
                        audit.append(row)
                projected = set()
                completed = []
                for plan, ok in apply_moves(session, plans):
                    row = plan.row
                    audit.append(row)
                    if not ok:
                        for mid in sorted(plan.conflicts):
                            report["pending_links"].append(
                                dict(
                                    match_id=mid, league=league, reason=row["reason"], candidates=[]
                                )
                            )
                        continue
                    if row["alias_status"] == "automatic":
                        remember_auto(plan.target, plan.binding)
                    projected.update(game.match_id for game in plan.games)
                    completed.append(plan)
                    row.update(matches_rekeyed=len(plan.games), reason="scoped_identity_merged")
                moved.update(projected)
                # Re-check stored authorized pairs too: a JC row can arrive after migration.
                current = _Teams(session, aliases)
                authorized = {}
                for key, entry in aliases.get(league, {}).items():
                    if "t175_evidence_sha256" in entry:
                        continue  # The notice supports the name, not a new JC counterpart.
                    if entry.get("status") != "approved" or "binding_scope" not in entry:
                        continue
                    if senior_approval(entry) and (league, key) not in national_bindings:
                        continue
                    try:
                        if (league, key) in national_bindings:
                            validate_national_binding(
                                current, key, entry, national_conflicts, session=session
                            )
                        _formal_entry(session, aliases, league, key)
                        target = current.one(normalize_team(entry["canonical"]))
                        if (
                            target is not None
                            and (league, key) not in current.collisions
                            and f"apif:{league}:team:{key}" in target.aliases
                        ):
                            authorized.setdefault(target.id, []).append(entry)
                    except ValueError:
                        continue  # A conflicting formal identity never authorizes a new link.
                link_ids = set(projected)
                for game in session.scalars(
                    select(Match).where(Match.source == "apif", Match.league == league)
                ):
                    entries = [
                        [
                            e
                            for e in authorized.get(tid, [])
                            if binding_scope_allows(e, league, kickoff_utc=game.kickoff_utc)
                        ]
                        for tid in (game.home_team_id, game.away_team_id)
                    ]
                    national = any(senior_approval(e) for side in entries for e in side)
                    if national:
                        link_ids.discard(game.match_id)
                        if game.match_id not in excluded and all(
                            any(e["binding_scope"]["category"] == SENIOR_CATEGORY for e in side)
                            for side in entries
                        ):
                            national_links.add(game.match_id)
                    if all(entries):
                        if game.match_id in excluded:
                            audit_database_exclusions(
                                guard_rows, excluded, [game], aliases, scoped_only=True
                            )
                            continue
                        if not national:
                            link_ids.add(game.match_id)
                for mid in sorted(link_ids):
                    _jc_link(session, session.get(Match, mid), report, relinks)
                # Shared provisional rows in other competitions remain intact.
                for plan in completed:
                    delete_if_unused(session, plan.temporary, plan.row)
                session.flush()
            for mid in sorted(national_links):
                _jc_link(session, session.get(Match, mid), report, relinks, national=True)
            if (
                not moved
                and not report["linked"]
                and not any(r["reason"] in _APPLIED for r in audit)
            ):
                session.rollback()
            if audit:
                write_audit(audit_path, audit)
            write_guard_audit(guard_path, guard_rows, operation="scoped-reconcile", run_id=run_id)
            if relinks:
                jc_counterpart._write_audit(link_path, relinks)
    except Exception:
        for p, content in previous.items():
            if content is None:
                p.unlink(missing_ok=True)
            else:
                _atomic_write(p, content)
        raise
    finally:
        engine.dispose()
    report.update(
        rekeyed_matches=len(moved),
        skipped_identity_guard=len(guard_rows),
        changed_match_ids=sorted(moved),
        decisions=audit,
        status="partial"
        if report["pending_links"] or any(r["reason"] not in _APPLIED for r in audit)
        else "complete",
    )
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--codes", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    result = reconcile_scoped(args.db, args.codes.split(","), args.run_id)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(args.out, (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode())


if __name__ == "__main__":
    main()
