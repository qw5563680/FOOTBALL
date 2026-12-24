"""Recover agreed shootouts from archived API-Football fixtures, without requests."""

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from zucai.db import get_engine, session_scope
from zucai.match_shootouts import store_shootouts
from zucai.models import MatchShootout
from zucai.round_backfill import FIELDS as ROUND_FIELDS
from zucai.round_backfill import _sources, capture, retained, source_history, write_reports
from zucai.sources.api_common import penalty_score

SOURCES = "state/audit/apif_shootout_sources.csv"
FIELDS = (*ROUND_FIELDS, "fetched_at_utc")


def _read(report, raw):
    try:
        games = json.loads(raw)["response"]
        if not isinstance(games, list):
            raise ValueError
    except (ValueError, TypeError, KeyError):
        report["reasons"]["读不开"] += 1
        return
    report["fixtures"] = len(games)
    for row in games:
        try:
            fixture = row["fixture"]
            fid = fixture["id"]
            if type(fid) is not int or fid <= 0:
                raise ValueError
            state = (fixture.get("status") or {}).get("short")
            pair = (row.get("score") or {}).get("penalty")
        except (KeyError, ValueError, TypeError, AttributeError):
            report["reasons"]["比赛字段无效"] += 1
            continue
        if isinstance(pair, dict):
            pair = [pair.get("home"), pair.get("away")]
        elif pair is not None:
            pair = "invalid"
        report["observations"].append((fid, state, pair))


def _agreed(values):
    if any(state != "PEN" for state, _, _ in values):
        return None, "非点球决胜"
    scores = set()
    valid = []
    for _, pair, row in values:
        if pair is None or pair == [None, None]:
            continue
        score = (
            penalty_score({"home": pair[0], "away": pair[1]})
            if isinstance(pair, list) and len(pair) == 2
            else None
        )
        if score is None:
            return None, "点球数无效"
        scores.add(score)
        valid.append(row)
    if not scores:
        return None, "点球数空"
    if len(scores) != 1:
        return None, "点球数冲突"
    if any(not row["fetched_at_utc"] for row in valid):
        return None, "采集时刻或原件哈希无效"
    first = min(valid, key=lambda row: (row["fetched_at_utc"], row["path"]))
    return (scores.pop(), first), None


def backfill_shootouts(database, *, known=None, processed_at=None):
    database = Path(database).resolve(strict=True)
    root = database.parent
    path = root / SOURCES
    prior, now = source_history(path, processed_at, FIELDS)
    reports = []
    for report, raw in _sources(root, prior, known, now):
        _read(report, raw)
        at, sha = capture(root, report)
        report["fetched_at_utc"] = at if not sha or sha == report["sha256"] else None
        reports.append(report)
    fixtures = defaultdict(list)
    for report in [*retained(prior), *reports]:
        for fid, state, pair in report["observations"]:
            has_number = isinstance(pair, list) and any(type(n) in (int, float) for n in pair)
            if state == "PEN" or has_number:
                fixtures[f"apif:{fid}"].append((state, pair, report))
            else:
                report["reasons"]["无点球字段"] += 1
    skipped = Counter()
    observations = []
    sources = {}
    for key, values in fixtures.items():
        agreed, reason = _agreed(values)
        if reason:
            skipped[reason] += 1
            for _, _, row in values:
                row["reasons"][reason] += 1
            continue
        score, first = agreed
        sources[key] = first
        observations.append(
            (key, None, score, datetime.fromisoformat(first["fetched_at_utc"]), first["sha256"])
        )
        for _, _, row in values:
            if row is not first:
                row["reasons"]["重复原件"] += 1
    engine = get_engine(database)
    try:
        MatchShootout.__table__.create(engine, checkfirst=True)
        with session_scope(engine) as session:
            counts = store_shootouts(session, observations, backfill=True)
    finally:
        engine.dispose()
    total = 0
    for key, report in sources.items():
        inserted = counts[key].pop("inserted", 0)
        total += inserted
        report["inserted"] += inserted
        skipped.update(counts[key])
        if not inserted:
            report["reasons"][next(iter(counts[key]), "已有点球数")] += 1
    write_reports(path, prior, reports, FIELDS)
    return dict(
        files=len(reports),
        fixtures=len(fixtures),
        agreed=len(observations),
        inserted=total,
        skipped=dict(skipped),
    )


def main():
    parser = argparse.ArgumentParser(description="只从本地存档原件补点球胜负")
    parser.add_argument("--database", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(backfill_shootouts(args.database), ensure_ascii=False))


if __name__ == "__main__":
    main()
