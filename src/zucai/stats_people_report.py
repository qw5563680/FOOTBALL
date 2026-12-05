"""Compare API-Football coaching and transfer observations on a local database."""

import argparse
import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from zucai.models import Match, MatchLineup
from zucai.sources.apif_stats import instant
from zucai.stats_client import PEOPLE_ENDPOINTS
from zucai.stats_people_identity import REASONS, PeopleIdentity
from zucai.stats_people_store import people_as_of
from zucai.stats_storage import read_audit


def _latest_receipts(audit, cutoff):
    receipts = {}
    for row in audit:
        if (
            row["endpoint"] not in PEOPLE_ENDPOINTS
            or row["provider_fixture_id"]
            or row["outcome"] not in ("ok", "empty")
            or not (key := re.fullmatch(r"team:([1-9][0-9]*):capture:(.+)", row["record_key"]))
        ):
            continue
        observed = instant(row["captured_utc"])
        if observed != instant(key[2]):
            raise ValueError("球队补采回执的采集时间不一致")
        if observed >= cutoff:
            continue
        team = int(key[1])
        identity = (team, row["endpoint"])
        previous = receipts.get(identity)
        if previous is None or observed > previous[0]:
            receipts[identity] = observed, row
        elif observed == previous[0] and row != previous[1]:
            raise ValueError(f"同一时刻的球队补采回执冲突：{team} / {row['endpoint']}")
    return {key: row for key, (_, row) in receipts.items()}


def _lineup_coaches(session, cutoff):
    """Use the latest captured team lineup in the latest fixture with a lineup."""
    rows = session.execute(
        select(
            MatchLineup.provider_team_id,
            MatchLineup.match_id,
            MatchLineup.value,
            Match.kickoff_utc,
        )
        .join(Match, Match.match_id == MatchLineup.match_id)
        .where(
            MatchLineup.provider == "apif",
            MatchLineup.endpoint == "lineups",
            MatchLineup.role == "team",
            MatchLineup.provider_team_id > 0,
            MatchLineup.captured_utc < cutoff,
            Match.kickoff_utc < cutoff,
            Match.status != "cancelled",
        )
        .order_by(
            MatchLineup.captured_utc.desc(), MatchLineup.version.desc(), MatchLineup.id.desc()
        )
    )
    latest = {}
    for row in rows:
        latest.setdefault((row.provider_team_id, row.match_id), row)
    by_team = defaultdict(list)
    for row in latest.values():
        coach = row.value.get("coach") if isinstance(row.value, dict) else None
        coach_id = coach.get("id") if isinstance(coach, dict) else None
        coach_id = coach_id if type(coach_id) is int and coach_id > 0 else None
        by_team[row.provider_team_id].append((instant(row.kickoff_utc), coach_id))
    result = {}
    for team, fixtures in by_team.items():
        latest_kickoff = max(kickoff for kickoff, _ in fixtures)
        ids = {coach_id for kickoff, coach_id in fixtures if kickoff == latest_kickoff}
        result[team] = next(iter(ids)) if len(ids) == 1 else None
    return result


def _active_tenures(tenures, cutoff):
    spells = defaultdict(list)
    day = cutoff.date().isoformat()
    for tenure in tenures:
        if tenure["provider_team_id"] is not None and tenure["start_date"] <= day:
            key = tenure["provider_team_id"], tenure["coach_id"], tenure["start_date"]
            spells[key].append(tenure)
    active = defaultdict(dict)
    for (team, coach, start), records in spells.items():
        if any(record["end_date"] for record in records):
            continue
        starts = active[team]
        starts[coach] = max(start, starts.get(coach, start))
    return active


def compare(session, audit, as_of, *, aliases_path=None):
    """Count the observed coverage and provider identifiers at a fixed UTC cutoff."""
    cutoff = instant(as_of)
    receipts = _latest_receipts(audit, cutoff)
    lineups = _lineup_coaches(session, cutoff)
    identity = PeopleIdentity(session, aliases_path=aliases_path)
    people = people_as_of(session, cutoff, identity=identity)
    active = _active_tenures(people["coach_tenures"], cutoff)
    observed_coaches = {
        team
        for (team, endpoint), row in receipts.items()
        if endpoint == "coachs" and row["outcome"] == "ok"
    }
    matches = Counter(consistent=0, different=0, incomparable=0)
    no_lineup = Counter(one_active=0, multiple_active=0)
    for team, lineup_coach in lineups.items():
        candidates = active[team] if team in observed_coaches else {}
        newest = max(candidates.values(), default=None)
        ids = {coach for coach, start in candidates.items() if start == newest}
        if lineup_coach is None or len(ids) != 1:
            matches["incomparable"] += 1
        elif lineup_coach in ids:
            matches["consistent"] += 1
        else:
            matches["different"] += 1
    for team in observed_coaches - lineups.keys():
        count = len(active[team])
        if count:
            no_lineup["one_active" if count == 1 else "multiple_active"] += 1
    club_transfer_observations = [
        row
        for (_, endpoint), row in receipts.items()
        if endpoint == "transfers" and json.loads(row["detail"])["national"] is False
    ]
    unresolved = 0
    reasons = Counter()
    for table, records in people.items():
        prefixes = ("from_", "to_") if table == "player_transfers" else ("",)
        for row in records:
            codes = {row[f"{prefix}team_resolution_code"] for prefix in prefixes} - {None}
            unresolved += bool(codes)
            reasons.update(codes)
    return {
        "as_of_utc": cutoff.isoformat(),
        "coaches_with_lineup": dict(matches),
        "coaches_without_lineup": dict(no_lineup),
        "clubs_with_transfer_receipt": len(club_transfer_observations),
        "clubs_with_empty_transfers": sum(
            (row["outcome"] == "empty") for row in club_transfer_observations
        ),
        "identity_approvals": identity.provenance,
        "unresolved_current_team_ids": {
            "label": "解析不出当前行号的记录数",
            "records": unresolved,
            "by_reason": {
                code: {"count": count, "label": REASONS[code]}
                for code, count in sorted(reasons.items())
            },
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="离线核对接口教练任期与最近一场首发名单")
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--audit", required=True, type=Path)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--aliases", type=Path, help="与恢复库同版本的 API-Football 批准表")
    args = parser.parse_args(argv)
    if not args.audit.is_file():
        parser.error("技术数据审计文件不存在")
    uri = args.db.resolve().as_uri() + "?mode=ro"
    engine = create_engine("sqlite+pysqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
    try:
        with Session(engine) as session:
            report = compare(session, read_audit(args.audit), args.as_of, aliases_path=args.aliases)
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
