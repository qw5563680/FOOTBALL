"""Offline-only, append-only backfill of schedule rounds from stored APIF fixtures."""

import argparse
import csv
import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from zucai.db import get_engine
from zucai.match_rounds import RoundTargets, append_changes, write_csv
from zucai.models import MatchRound
from zucai.sources.api_common import round_text

SOURCES = "state/audit/apif_round_sources.csv"
FIELDS = (
    "path",
    "sha256",
    "stamp",
    "fixtures",
    "inserted",
    "skipped",
    "reasons",
    "processed_utc",
    "observations",
)
PATTERN = "state/catalogue/*/backfill/api-football/*/fixtures_*.json"


def _sources(root, prior, known, now):
    # The daily restore already verified the manifest. A local repeat can
    # also skip hashing a path whose inode, size and change times are unchanged.
    seen = {(row["path"], row["sha256"]) for row in prior}
    stamps = {(row["path"], row["stamp"]) for row in prior}
    for file in sorted(root.glob(PATTERN)):
        key = file.relative_to(root).as_posix()
        if file.is_symlink() or not file.resolve().is_relative_to(root.resolve()):
            raise ValueError("轮次原件路径不安全")
        if known is not None and (key, known.get(key)) in seen:
            continue
        stamp = ""
        sha = ""
        raw = None
        try:
            # Machine-local file identity must never enter a cloud publication.
            if known is None:
                stat = file.stat()
                stamp = f"{stat.st_ino}-{stat.st_size}-{stat.st_mtime_ns}-{stat.st_ctime_ns}"
                if (key, stamp) in stamps:
                    continue
            raw = file.read_bytes()
            sha = hashlib.sha256(raw).hexdigest()
            if (key, sha) in seen:
                continue
        except OSError:
            pass
        yield (
            dict(
                path=key,
                sha256=sha,
                stamp=stamp,
                fixtures=0,
                inserted=0,
                skipped=0,
                reasons=Counter(),
                processed_utc=now,
                observations=[],
            ),
            raw,
        )


def _read(root, prior, known, now):
    reports = []
    labels = defaultdict(list)
    metadata = {}
    for report, raw in _sources(root, prior, known, now):
        reports.append(report)
        path = report["path"]
        try:
            if raw is None:
                raise ValueError
            doc = json.loads(raw)
            if path.endswith(".meta.json"):
                time = datetime.fromisoformat(doc["fetched_at_utc"])
                if time.tzinfo is None:
                    raise ValueError
                metadata[path.removesuffix(".meta.json")] = (
                    time.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z"),
                    doc.get("sha256"),
                )
                continue
            games = doc["response"]
            if not isinstance(games, list):
                raise ValueError
            report["fixtures"] = len(games)
            for row in games:
                try:
                    fid = row["fixture"]["id"]
                    label = round_text(row["league"].get("round"))
                    if type(fid) is not int or fid <= 0 or not label:
                        raise ValueError
                except (KeyError, TypeError, AttributeError, ValueError):
                    report["reasons"]["缺编号或轮次"] += 1
                    continue
                labels[f"apif:{fid}"].append((label, report))
                report["observations"].append((fid, label))
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            report["reasons"]["读不开"] += 1
    return reports, labels, metadata


def _conflicts(labels, prior):
    # Keep the evidence even for an unmatched fixture. A new page must not
    # silently override an older disagreement on a later, incremental run.
    seen = {key: {label for label, _ in values} for key, values in labels.items()}
    for record in prior:
        for fid, label in json.loads(record["observations"]):
            key = f"apif:{fid}"
            if key in seen:
                seen[key].add(label)
    return {key for key, values in seen.items() if len(values) > 1}


def _insert(db, labels, metadata, now, conflicts):
    index = RoundTargets(db)
    existing = {
        key: (fid, label, day)
        for key, fid, label, day in db.execute(
            "SELECT match_id,provider_match_id,round_label,matchday FROM match_rounds "
            "WHERE provider='apif'"
        )
    }
    changes = []
    additions = []
    for fid, values in labels.items():
        if fid in conflicts:
            for _, r in values:
                r["reasons"][f"原件写法冲突 {fid}"] += 1
            continue

        def captured(item):
            r = item[1]
            return metadata.get(r["path"], (now, None))[0]

        values.sort(key=captured)
        label, report = values[0]
        for _, duplicate in values[1:]:
            duplicate["reasons"]["重复原件"] += 1
        sha = report["sha256"]
        at, expected = metadata.get(report["path"], (now, None))
        if expected and expected != sha:
            report["reasons"]["原件哈希不符"] += 1
            continue
        found = index.resolve(fid)
        inserted = False
        for match, via in found.items():
            if match in existing:
                old, previous, day = existing[match]
                if old != fid:
                    changes.append(
                        dict(
                            match_id=match,
                            provider_match_id=fid,
                            previous_id=old,
                            old_round=previous,
                            old_matchday=day,
                            round_label=label,
                            matchday=None,
                            captured_utc=at,
                            origin_sha256=sha,
                            reason="同一行两个编号",
                        )
                    )
                continue
            additions.append((match, fid, label, via, at, sha))
            existing[match] = (fid, label, None)
            inserted = True
            report["inserted"] += 1
        if not inserted:
            report["reasons"]["已有轮次" if found else "无已记录关联"] += 1
    db.executemany(
        """INSERT INTO match_rounds
         (match_id,provider,provider_match_id,round_label,via,captured_utc,origin_sha256)
         VALUES (?,'apif',?,?,?,?,?)""",
        additions,
    )
    return changes


def backfill_rounds(database, *, known=None, processed_at=None):
    database = Path(database).resolve(strict=True)
    root = database.parent
    path = root / SOURCES
    prior = []
    if path.is_file():
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames != list(FIELDS):
                raise ValueError("轮次原件审计字段不符")
            prior = list(reader)
    now = (
        (processed_at or datetime.now(UTC))
        .astimezone(UTC)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )
    reports, labels, metadata = _read(root, prior, known, now)
    if not reports:
        return dict(files=0, inserted=0)
    engine = get_engine(database)
    try:
        MatchRound.__table__.create(engine, checkfirst=True)
    finally:
        engine.dispose()
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        changes = _insert(db, labels, metadata, now, _conflicts(labels, prior))
    append_changes(root / "state/audit/apif_round_changes.csv", changes)
    for row in reports:
        row["observations"] = json.dumps(
            row["observations"], ensure_ascii=False, separators=(",", ":")
        )
        row["skipped"] = sum(v for k, v in row["reasons"].items() if k != "读不开")
        row["reasons"] = json.dumps(row["reasons"], ensure_ascii=False, sort_keys=True)
    write_csv(path, FIELDS, prior + reports)
    return dict(
        files=len(reports),
        fixtures=len(labels),
        inserted=sum(r["inserted"] for r in reports),
        conflicts=len(changes),
        unreadable=sum("读不开" in r["reasons"] for r in reports),
    )


def main():
    parser = argparse.ArgumentParser(description="只从本地存档原件补比赛轮次")
    parser.add_argument("--database", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(backfill_rounds(args.database), ensure_ascii=False))


if __name__ == "__main__":
    main()
