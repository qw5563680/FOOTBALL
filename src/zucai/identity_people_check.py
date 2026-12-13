"""Compare T155 ownership on two offline copies, never writing personnel or approvals."""

import argparse
import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from zucai.stats_people_identity import PeopleIdentity, annotate_team_ownership
from zucai.stats_people_store import PEOPLE_COLUMNS


def _counts(database, aliases, targets):
    uri = Path(database).resolve(strict=True).as_uri() + "?mode=ro"
    engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
    result = {}
    try:
        with Session(engine) as session:
            resolver = PeopleIdentity(session, aliases_path=aliases)
            for table, columns in PEOPLE_COLUMNS.items():
                digest = hashlib.sha256()
                total = missing = affected = projected = 0
                errors = Counter()
                query = f"SELECT {','.join(columns)} FROM {table} ORDER BY id"
                rows = session.connection().exec_driver_sql(query).mappings()
                with closing(rows) as stream:
                    for record in stream:
                        row = dict(record)
                        digest.update(json.dumps(row, sort_keys=True).encode() + b"\n")
                        annotate_team_ownership(resolver, table, row)
                        reasons = set()
                        involved = unresolved = False
                        for side in ("from_", "to_") if table == "player_transfers" else ("",):
                            reason = row[side + "team_resolution_code"]
                            reasons.add(reason)
                            key = row[side + "team_id"]
                            if row["provider"] == "apif" and key in targets:
                                involved = True
                                if row["current_" + side + "team_id"] != targets[key]:
                                    errors[reason or "unexpected_owner"] += 1
                                    unresolved = True
                        total += 1
                        missing += "missing_merge_evidence" in reasons
                        affected += involved
                        projected += involved and not unresolved
                result[table] = dict(
                    records=total,
                    sha256=digest.hexdigest(),
                    missing_merge_evidence=missing,
                    affected=affected,
                    projected=projected,
                    unresolved_sides=dict(errors),
                )
    finally:
        engine.dispose()
    return result


def compare(before, after, plan, *, before_aliases=None, after_aliases=None):
    trial = plan["trial"]
    if trial["differences"] or trial["approved_pending_after"]:
        raise ValueError("演练清单未核平")
    targets = {}
    for move in trial["applied"]:
        old, new = move["provisional_team_row_id"], move["canonical_team_row_id"]
        if targets.setdefault(old, new) != new:
            raise ValueError("一个临时身份对应多个正式球队")
    original = _counts(before, before_aliases, targets)
    current = _counts(after, after_aliases, targets)
    for table, stats in original.items():
        if stats["sha256"] != current[table]["sha256"]:
            raise ValueError(f"两份副本的人员原始记录不同 {table}")
    return dict(before=original, after=current)


def main(argv=None):
    parser = argparse.ArgumentParser(description="逐表核对本批临时球队的人员投影，只读两份副本")
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--before-aliases", type=Path)
    parser.add_argument("--after-aliases", type=Path)
    args = parser.parse_args(argv)
    report = compare(
        args.before,
        args.after,
        json.loads(args.plan.read_bytes()),
        before_aliases=args.before_aliases,
        after_aliases=args.after_aliases,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if any(row["unresolved_sides"] for row in report["after"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
