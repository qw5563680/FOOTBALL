"""Compare T155 ownership on two offline copies, never writing personnel or approvals."""

import argparse
import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from itertools import zip_longest
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from zucai.stats_people_identity import PeopleIdentity, annotate_team_ownership
from zucai.stats_people_store import PEOPLE_COLUMNS


@contextmanager
def _view(database, aliases):
    uri = Path(database).resolve(strict=True).as_uri() + "?mode=ro"
    engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
    try:
        with Session(engine) as session:
            session.connection().exec_driver_sql("BEGIN")
            yield PeopleIdentity(session, aliases_path=aliases)
    finally:
        engine.dispose()


def _targets(plan):
    trial = plan["trial"]
    if trial["differences"] or trial["approved_pending_after"]:
        raise ValueError("演练清单未核平")
    targets = {}
    for move in trial["applied"]:
        raw = str(move["provider_team_id"])
        target = move["canonical_team_row_id"]
        if not raw.isascii() or not raw.isdecimal() or raw.startswith("0"):
            raise ValueError("演练清单的接口球队编号无效")
        if type(target) is not int or target < 1:
            raise ValueError("演练清单的正式球队行号无效")
        if targets.setdefault(int(raw), target) != target:
            raise ValueError(f"接口编号 {raw} 对应多个正式球队")
    return targets


class _Counts:
    def __init__(self):
        self.digest = hashlib.sha256()
        self.records = 0
        self.missing = 0
        self.projected = 0
        self.errors = Counter()
        self.failures = defaultdict(Counter)
        self.outside = Counter()

    def observe(self, resolver, table, record, targets):
        row = dict(record)
        self.digest.update(json.dumps(row, sort_keys=True).encode() + b"\n")
        self.records += 1
        annotate_team_ownership(resolver, table, row)
        missing = False
        outside = {}
        for side in ("from_", "to_") if table == "player_transfers" else ("",):
            reason = row[side + "team_resolution_code"]
            missing |= reason == "missing_merge_evidence"
            if row["provider"] != "apif":
                continue
            pid = row[side + "provider_team_id"]
            owner = row["current_" + side + "team_id"]
            if pid not in targets:
                self.outside[reason or "projected"] += 1
                outside[side] = (pid, owner, reason)
            elif reason is None and owner == targets[pid]:
                self.projected += 1
            else:
                code = reason or "unexpected_owner"
                self.errors[code] += 1
                self.failures[str(pid)][code] += 1
        self.missing += missing
        return outside

    def summary(self):
        unbound = self.errors["no_approved_binding"]
        ambiguous = self.errors["ambiguous_team_owner"]
        return dict(
            records=self.records,
            sha256=self.digest.hexdigest(),
            missing_merge_evidence=self.missing,
            affected=self.projected + self.errors.total(),
            projected=self.projected,
            no_approved_binding=unbound,
            ambiguous_team_owner=ambiguous,
            other=self.errors.total() - unbound - ambiguous,
            unresolved_sides=dict(self.errors),
            unresolved_by_provider=dict(self.failures),
            outside=self.outside.total(),
            outside_by_reason=dict(self.outside),
        )


def _compare_table(before, after, table, columns, targets):
    # Pair raw records in primary-key order, so even changes that cancel in totals are visible.
    query = f"SELECT {','.join(columns)} FROM {table} ORDER BY id"
    prior, current = _Counts(), _Counts()
    changes = Counter()
    with (
        closing(before.session.connection().exec_driver_sql(query).mappings()) as left,
        closing(after.session.connection().exec_driver_sql(query).mappings()) as right,
    ):
        for old, new in zip_longest(left, right):
            if old is None or new is None:
                raise ValueError(f"两份副本的人员原始记录不同 {table}")
            previous = prior.observe(before, table, old, targets)
            updated = current.observe(after, table, new, targets)
            for side, projection in previous.items():
                if updated.get(side) != projection:
                    changes[str(projection[0])] += 1
    if prior.digest.digest() != current.digest.digest():
        raise ValueError(f"两份副本的人员原始记录不同 {table}")
    return prior.summary(), current.summary(), dict(changes)


def compare(before, after, plan, *, before_aliases=None, after_aliases=None):
    targets = _targets(plan)
    original, current, changes = {}, {}, {}
    with _view(before, before_aliases) as left, _view(after, after_aliases) as right:
        for table, columns in PEOPLE_COLUMNS.items():
            original[table], current[table], changes[table] = _compare_table(
                left, right, table, columns, targets
            )
    return dict(before=original, after=current, outside_changes=changes)


def main(argv=None):
    parser = argparse.ArgumentParser(description="按本批接口编号核对人员归属，只读两份副本")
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
