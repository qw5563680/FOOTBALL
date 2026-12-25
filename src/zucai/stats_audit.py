"""Ordered technical audit shards and buffered receipt indexes."""

import csv
import io
import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from zucai.sources.apif_stats import instant
from zucai.sources.base import _atomic_write
from zucai.stats_scope import DETAILS

AUDIT_FILE = "state/audit/stats_ingest_audit.csv"
AUDIT_PART_BYTES = 40_000_000
AUDIT_FIELDS = (
    "provider_fixture_id",
    "endpoint",
    "record_key",
    "league",
    "season",
    "outcome",
    "reason",
    "detail",
    "candidates",
    "captured_utc",
    "raw_sha256",
    "raw_location",
)
AUDIT_KEY = ("provider_fixture_id", "endpoint", "record_key", "raw_sha256", "outcome", "reason")
_LEGACY = Path(AUDIT_FILE)
_PART_NAME = re.compile(r"(?!000000)[0-9]{6}\.csv")
_ACTIVE = ContextVar("stats_audit_batches", default=None)


def is_stats_audit(path):
    return Path(path).name == _LEGACY.name


def is_audit_file(path):
    """Recognize physical technical audit paths in a frozen archive manifest."""
    path = Path(path)
    if ".." in path.parts:
        return False
    return path.parts[-3:] == _LEGACY.parts or (
        path.parts[-4:-1] == _LEGACY.with_suffix("").parts
        and _PART_NAME.fullmatch(path.name) is not None
    )


def audit_files(path):
    """Return the legacy CSV, if present, followed by its contiguous numbered parts."""
    path = Path(path)
    if not is_stats_audit(path):
        return (path,) if path.exists() else ()
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("技术审计旧文件无效")
    directory = path.with_suffix("")
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
        raise ValueError("技术审计分片目录无效")
    # Ignore atomic-write temporary files, which do not have a CSV suffix.
    parts = sorted(directory.glob("*.csv"))
    for number, part in enumerate(parts, start=1):
        if part.name != f"{number:06d}.csv" or part.is_symlink() or not part.is_file():
            raise ValueError("技术审计分片文件编号或类型不符")
    return ((path,) if path.is_file() else ()) + tuple(parts)


def _file_rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != list(AUDIT_FIELDS):
            raise ValueError("技术数据审计列头不符")
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError("技术数据审计行不完整")
            yield row


def iter_audit(path):
    if (batch := active_audit(path)) is not None:
        yield from batch.records
        return
    for part in audit_files(path):
        yield from _file_rows(part)


def read_audit(path):
    if (batch := active_audit(path)) is not None:
        return [row.copy() for row in batch.records]
    return list(iter_audit(path))


def _row_key(row):
    return tuple(row[key] for key in AUDIT_KEY)


def _normalize(row):
    values = (row.get(key, "") for key in AUDIT_FIELDS)
    return dict(
        zip(
            AUDIT_FIELDS,
            (
                json.dumps(value, ensure_ascii=False, sort_keys=True)
                if isinstance(value, (dict, list))
                else str(value)
                for value in values
            ),
            strict=True,
        )
    )


def _csv(rows, *, header=False):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, AUDIT_FIELDS, lineterminator="\n")
    if header:
        writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode()


_HEADER = _csv((), header=True)


def write_audit(path, rows):
    path = Path(path)
    if (batch := active_audit(path)) is not None:
        batch.add(rows)
    elif is_stats_audit(path):
        with audit_batch(path) as batch:
            batch.add(rows)
            batch.flush()
    else:
        previous = read_audit(path)
        seen = {_row_key(row) for row in previous}
        records = previous.copy()
        for row in rows:
            normalized = _normalize(row)
            key = _row_key(normalized)
            if key not in seen:
                seen.add(key)
                records.append(normalized)
        if len(records) > len(previous):
            path.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write(path, _csv(records, header=True))


def active_audit(path):
    states = _ACTIVE.get()
    return states.get(Path(path).resolve()) if states and is_stats_audit(path) else None


def has_receipt(path, row):
    """Check the six audit fields, including receipts buffered in this transaction."""
    key = tuple(str(row.get(field, "")) for field in AUDIT_KEY)
    if (batch := active_audit(path)) is not None:
        return key in batch._seen
    return any(_row_key(previous) == key for previous in iter_audit(path))


@contextmanager
def audit_batch(path):
    """Buffer audit rows for an isolated writer. The caller chooses when to flush."""
    path = Path(path).absolute()
    if not is_stats_audit(path):
        raise ValueError("只有逐场技术审计支持分批保存")
    if (current := active_audit(path)) is not None:
        yield current
        return
    state = AuditBatch(path)
    token = _ACTIVE.set({**(_ACTIVE.get() or {}), path.resolve(): state})
    try:
        yield state
    finally:
        _ACTIVE.reset(token)


class AuditBatch:
    def __init__(self, path):
        self._directory = path.with_suffix("")
        self.records = []
        self.clocks = {}
        self._seen = set()
        self._latest = {}
        self._pending = []
        files = audit_files(path)
        self._parts = len(files) - int(bool(files) and files[0] == path)
        for file in files:
            for row in _file_rows(file):
                self.records.append(row)
                self._seen.add(_row_key(row))
                self._index(row)

    def _index(self, row):
        if row["outcome"] != "ingested":
            return {}, None, None
        fixture, endpoint = row["provider_fixture_id"], row["endpoint"]
        detail = json.loads(row["detail"])
        stamp = instant(row["captured_utc"])
        keys = dict.fromkeys((fixture, endpoint, key) for key in detail.get("valid_keys", []))
        previous = {
            key: self.clocks.get(key)
            for key in keys
            if key not in self.clocks or stamp > self.clocks[key]
        }
        self.clocks.update(dict.fromkeys(previous, stamp))
        duplicate = (fixture, endpoint, row["raw_sha256"])
        older = self._latest.get(duplicate)
        if not (endpoint in DETAILS and detail.get("rejected")) and (
            older is None or stamp > older[0]
        ):
            self._latest[duplicate] = (stamp, row)
            return previous, duplicate, older
        return previous, None, None

    def latest(self, fixture, endpoint, sha256):
        result = self._latest.get((str(fixture), endpoint, sha256))
        return result[1] if result is not None else None

    def add(self, rows):
        for row in rows:
            normalized = _normalize(row)
            key = _row_key(normalized)
            if key in self._seen:
                continue
            previous, duplicate, older = self._index(normalized)
            self.records.append(normalized)
            self._seen.add(key)
            self._pending.append((key, previous, duplicate, older))

    @contextmanager
    def change(self):
        """Discard only the receipts and index updates from a failed DB transaction."""
        start = len(self._pending)
        try:
            yield
        except BaseException:
            while len(self._pending) > start:
                key, previous, duplicate, older = self._pending.pop()
                self.records.pop()
                self._seen.remove(key)
                for clock, old in previous.items():
                    if old is None:
                        del self.clocks[clock]
                    else:
                        self.clocks[clock] = old
                if duplicate is not None:
                    if older is None:
                        del self._latest[duplicate]
                    else:
                        self._latest[duplicate] = older
            raise

    def _part(self, number):
        return self._directory / f"{number:06d}.csv"

    def _new_contents(self):
        number = max(1, self._parts)
        part = self._part(number)
        previous = part.read_bytes() if self._parts else None
        current = bytearray(previous if previous is not None else _HEADER)
        if not current.endswith(b"\n"):
            current.extend(b"\n")
        contents = []
        changed = False
        for row in self.records[-len(self._pending) :]:
            encoded = _csv((row,))
            if len(_HEADER) + len(encoded) > AUDIT_PART_BYTES:
                raise ValueError("单条技术审计行超过分片大小")
            if len(current) + len(encoded) > AUDIT_PART_BYTES:
                if changed:
                    contents.append((part, previous, bytes(current)))
                number += 1
                part = self._part(number)
                previous = None
                current = bytearray(_HEADER)
            current.extend(encoded)
            changed = True
        contents.append((part, previous, bytes(current)))
        return number, contents

    @contextmanager
    def persistence(self):
        """Publish pending shards, restoring their prior bytes on a commit failure."""
        if not self._pending:
            yield
            return
        number, contents = self._new_contents()
        self._directory.mkdir(parents=True, exist_ok=True)
        completed = []
        try:
            for part, previous, payload in contents:
                _atomic_write(part, payload)
                completed.append((part, previous))
            yield
        except BaseException:
            for part, previous in reversed(completed):
                if previous is None:
                    part.unlink()
                else:
                    _atomic_write(part, previous)
            raise
        else:
            self._parts = number
            self._pending.clear()

    def flush(self):
        with self.persistence():
            pass
