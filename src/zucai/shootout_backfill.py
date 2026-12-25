"""Recover agreed shootouts from archived schedules and verified original packages."""

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from zucai.db import get_engine, session_scope
from zucai.match_rounds import write_csv
from zucai.match_shootouts import store_shootouts
from zucai.models import MatchShootout
from zucai.round_backfill import FIELDS as ROUND_FIELDS
from zucai.round_backfill import _sources, capture, retained, source_history, write_reports
from zucai.shootout_sources import (
    FINAL,
    LIVE,
    PACKAGES,
    PENDING,
    candidate,
    read_packages,
    read_page,
)
from zucai.sources.api_common import penalty_score

SOURCES = "state/audit/apif_shootout_sources.csv"
FIELDS = (*ROUND_FIELDS, "fetched_at_utc")
PACKAGE_FIELDS = ("tag", "package", "package_sha256", "provider", *FIELDS)
PENDING_FIELDS = ("provider_match_id", "reason", "scores")


def _agreed(provider, finished):
    if not finished:
        return None, "只有比赛进行中"
    if any(state != FINAL[provider] for state, _, _ in finished):
        return None, "非点球决胜"
    scores = set()
    valid = []
    for _, pair, row in finished:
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


def _pending(path, reasons, fixtures):
    if reasons or path.exists():
        rows = []
        for key, reason in sorted(reasons.items()):
            scores = sorted(
                {json.dumps(pair, separators=(",", ":")) for _, pair, _ in fixtures[key]}
            )
            rows.append(dict(provider_match_id=key, reason=reason, scores=" | ".join(scores)))
        write_csv(path, PENDING_FIELDS, rows)


def backfill_shootouts(database, *, known=None, processed_at=None, store=None):
    database = Path(database).resolve(strict=True)
    root = database.parent
    path = root / SOURCES
    prior, now = source_history(path, processed_at, FIELDS)
    reports = []
    for report, raw in _sources(root, prior, known, now):
        read_page(report, raw)
        at, sha = capture(root, report)
        report["fetched_at_utc"] = at if not sha or sha == report["sha256"] else None
        reports.append(report)
    history, _ = source_history(root / PACKAGES, processed_at, PACKAGE_FIELDS)
    packages, complete = read_packages(root, store, history, now)
    evidence = [*retained(prior), *reports, *retained(history), *packages]
    if not complete:
        for report in packages:
            if report["observations"]:
                report["reasons"]["等包读完再判"] += len(report["observations"])
    fixtures = defaultdict(list)
    for report in evidence:
        provider = report.get("provider", "apif")
        for fid, state, pair in report["observations"]:
            if candidate(provider, state, pair):
                fixtures[f"{provider}:{fid}"].append((state, pair, report))
            else:
                report["reasons"]["无点球字段"] += 1
    skipped = Counter()
    observations = defaultdict(list)
    sources = {}
    pending = {}
    for key, values in fixtures.items():
        if not complete and all("package" in row for _, _, row in values):
            continue
        provider = key.split(":")[0]
        finished = []
        for state, pair, row in values:
            status = state.partition(":")[0] if provider == "fdorg" else state
            if isinstance(status, str) and status in LIVE[provider]:
                row["reasons"]["比赛进行中"] += 1
            else:
                finished.append((state, pair, row))
        agreed, reason = _agreed(provider, finished)
        if not complete and not reason:
            # All known votes can veto, but only the catalogue can supply
            # a score, capture time or provenance before the scan completes.
            finished = [item for item in finished if "package" not in item[2]]
            agreed, reason = _agreed(provider, finished)
        if reason:
            skipped[reason] += 1
            pending[key] = reason
            for _, _, row in finished:
                row["reasons"][reason] += 1
            continue
        score, first = agreed
        sources[key] = first
        observations[provider].append(
            (key, None, score, datetime.fromisoformat(first["fetched_at_utc"]), first["sha256"])
        )
        for _, _, row in finished:
            if row is not first:
                row["reasons"]["重复原件"] += 1
    engine = get_engine(database)
    counts = defaultdict(Counter)
    try:
        MatchShootout.__table__.create(engine, checkfirst=True)
        with session_scope(engine) as session:
            # store_shootouts resolves existing rows by provider. Never mix their ID spaces.
            preserve = {key for key, source in sources.items() if "package" in source}
            for batch in observations.values():
                counts.update(
                    store_shootouts(session, batch, backfill=True, preserve_captures=preserve)
                )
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
            if "无已记录关联" in counts[key]:
                pending[key] = "无已记录关联"
    write_reports(path, prior, reports, FIELDS)
    write_reports(root / PACKAGES, history, packages, PACKAGE_FIELDS)
    _pending(root / PENDING, pending, fixtures)
    return dict(
        files=len(reports),
        packages=len({(r["package"], r["package_sha256"]) for r in packages}),
        fixtures=len(fixtures),
        agreed=len(sources),
        inserted=total,
        skipped=dict(skipped),
    )


def main():
    parser = argparse.ArgumentParser(description="只从本地存档原件和已存审计补点球胜负")
    parser.add_argument("--database", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(backfill_shootouts(args.database), ensure_ascii=False))


if __name__ == "__main__":
    main()
