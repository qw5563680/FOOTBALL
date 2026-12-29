"""APIF-only audit compaction; retain different original hashes and rejection reasons."""

import csv
import io
import json

from zucai.sources.base import _atomic_write

FIELDS = (
    "raw_sha256",
    "row_number",
    "competition_code",
    "league",
    "provider_match_id",
    "home_provider_id",
    "away_provider_id",
    "home",
    "away",
    "kickoff_utc",
    "status",
    "reason",
    "candidates",
)


def _key(row):
    # An unparsable row may have no provider ID; its original row number is evidence.
    identity = row["provider_match_id"] or "row:" + row["row_number"]
    return identity, row["raw_sha256"], row["reason"]


def _read(path, fields):
    previous = []
    if path.exists():
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            if reader.fieldnames != list(fields):
                raise ValueError("APIF 审计字段无效，拒绝覆盖已有证据")
            previous = list(reader)
        if any(None in row or any(v is None for v in row.values()) for row in previous):
            raise ValueError("APIF 审计行无效，拒绝覆盖已有证据")
    return previous


def _write(path, fields, rows):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fields)
    writer.writeheader()
    writer.writerows(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, buffer.getvalue().encode("utf-8"))


def audit_apif(path, rows, sha):
    previous = _read(path, FIELDS)
    records = {_key(row): row for row in previous}
    for row in rows:
        item = {key: "" if row.get(key) is None else str(row[key]) for key in FIELDS}
        item.update(
            raw_sha256=sha, candidates=json.dumps(row.get("candidates", []), ensure_ascii=False)
        )
        records.setdefault(_key(item), item)
    if list(records.values()) != previous:
        _write(path, FIELDS, records.values())


def audit_score_doubts(path, rows):
    """Keep the first capture of each score/rule combination, even across different pages."""
    if not rows:
        return set()
    identity = ("provider_match_id", "fulltime", "goals", "extratime", "reason")
    fields = (*identity, "status", "round_label", "raw_sha256")
    previous = _read(path, fields)
    seen = {tuple(row[k] for k in identity) for row in previous}
    added = set()
    for row in rows:
        key = tuple(str(row[k]) for k in identity)
        if key not in seen:
            previous.append(row)
            seen.add(key)
            added.add(row["provider_match_id"])
    if added:
        _write(path, fields, previous)
    return added


def audit_cup_aliases(path, rows):
    """Deduplicate identity evidence, retaining the first original provenance."""
    fields = ["league", "team_id", "name", "canonical", "status", "reason", "evidence"]
    previous = []
    if path.exists():
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            if reader.fieldnames != fields:
                raise ValueError("APIF 欧战别名审计字段无效")
            previous = list(reader)
        if any(None in row or any(v is None for v in row.values()) for row in previous):
            raise ValueError("APIF 欧战别名审计行无效")

    def stable(value):
        if isinstance(value, dict):
            return {k: stable(v) for k, v in value.items() if k not in {"seen_utc", "sidecar"}}
        if isinstance(value, list):
            return [stable(v) for v in value]
        return value

    records = {}
    for row in [*previous, *rows]:
        evidence = json.dumps(
            stable(json.loads(row.get("evidence") or "[]")), ensure_ascii=False, sort_keys=True
        )
        key = tuple(row.get(k, "") for k in fields[:-1]) + (evidence,)
        records.setdefault(key, row)
    if list(records.values()) == previous:
        return
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fields)
    writer.writeheader()
    writer.writerows(records.values())
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, output.getvalue().encode("utf-8"))
