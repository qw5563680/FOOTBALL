"""T164-6 audit order, immutable shards and per-match rollback using offline data."""

import csv
import hashlib
import io
import json
import shutil

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from test_stats_storage import FIX, setup_link, stats
from test_stats_storage import database as database
from zucai import stats_audit, stats_storage
from zucai.sources.apif_stats import instant
from zucai.sources.base import RawStore
from zucai.stats_audit import (
    AUDIT_FIELDS,
    AUDIT_FILE,
    AUDIT_KEY,
    audit_batch,
    audit_files,
    is_audit_file,
)
from zucai.stats_storage import (
    ingest_apif,
    observation_clocks,
    read_audit,
    transaction,
    write_audit,
)


def _legacy_rows(path):
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, strict=True))


def _legacy_append(path, rows):
    """Independent reference for the former one-file append-and-rewrite behavior."""
    previous = _legacy_rows(path)
    result = previous.copy()

    def key(row):
        return tuple(row[name] for name in AUDIT_KEY)

    seen = set(map(key, previous))
    for row in rows:
        entry = {}
        for field in AUDIT_FIELDS:
            value = row.get(field, "")
            entry[field] = (
                json.dumps(value, ensure_ascii=False, sort_keys=True)
                if isinstance(value, (dict, list))
                else str(value)
            )
        if key(entry) not in seen:
            seen.add(key(entry))
            result.append(entry)
    if result != previous:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, AUDIT_FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(result)


def _receipt(number):
    return {
        "provider_fixture_id": str(number),
        "endpoint": "statistics",
        "record_key": "side:home",
        "outcome": "rejected",
        "reason": "离线",
        "detail": {"text": '逗号, 引号"\n第二行', "flag": False},
        "raw_sha256": "a" * 64,
        "captured_utc": "2026-11-04T12:00:00+00:00",
    }


def _original(tmp_path, timestamp, *, shots=4):
    payload = json.loads((FIX / "t30/statistics.json").read_text())
    payload["response"][0]["statistics"][0]["value"] = shots
    return RawStore(tmp_path / "raw").save(
        "api-football",
        "statistics",
        json.dumps(payload).encode(),
        "json",
        captured_at=instant(f"2026-11-04T{timestamp}:00:00Z"),
        url="https://v3.football.api-sports.io/fixtures/statistics?fixture=102",
        status_code=200,
    )


def test_batched_ingestion_matches_legacy_order_and_rewinds_one_failed_match(
    database, tmp_path, monkeypatch
):
    fixture = setup_link(database, tmp_path)
    reference = tmp_path / "reference" / "feeds.db"
    reference.parent.mkdir()
    shutil.copyfile(database, reference)
    path = database.parent / AUDIT_FILE
    reference_audit = reference.parent / AUDIT_FILE
    for audit in (path, reference_audit):
        _legacy_append(audit, [_receipt(1)])
    legacy_bytes = path.read_bytes()

    original = _original(tmp_path, 12)
    newer_same_bytes = _original(tmp_path, 14)
    earlier_correction = _original(tmp_path, 13, shots=5)
    latest_correction = _original(tmp_path, 15, shots=9)

    def ingest(db, raw):
        return ingest_apif(db, raw, fixture_file=fixture, endpoint="statistics")

    watched = []
    old_file_rows = stats_audit._file_rows

    def traced(file):
        watched.append(file)
        yield from old_file_rows(file)

    def fail_commit(_session):
        raise RuntimeError("synthetic commit failure")

    with monkeypatch.context() as legacy:
        legacy.setattr(stats_storage, "is_stats_audit", lambda _: False)
        legacy.setattr(stats_storage, "read_audit", _legacy_rows)
        legacy.setattr(stats_storage, "write_audit", _legacy_append)
        expected = [
            ingest(reference, raw)
            for raw in (original, newer_same_bytes, earlier_correction, latest_correction)
        ]
        expected_clocks = observation_clocks(reference_audit)

    with monkeypatch.context() as buffered:
        buffered.setattr(stats_audit, "_file_rows", traced)
        with audit_batch(path) as batch:
            actual = [
                ingest(database, raw) for raw in (original, newer_same_bytes, earlier_correction)
            ]
            before = read_audit(path)
            before_clocks = dict(observation_clocks(path))
            before_values = stats(database)
            event.listen(Session, "before_commit", fail_commit)
            try:
                with pytest.raises(RuntimeError, match="synthetic commit failure"):
                    ingest(database, latest_correction)
            finally:
                event.remove(Session, "before_commit", fail_commit)
            assert read_audit(path) == before
            assert observation_clocks(path) == before_clocks
            assert stats(database) == before_values
            latest_hash = hashlib.sha256(latest_correction.read_bytes()).hexdigest()
            assert batch.latest(102, "statistics", latest_hash) is None
            assert audit_files(path) == (path,)

            # A checkpoint flush preserves the cached audit for the next batch.
            batch.flush()
            actual.append(ingest(database, latest_correction))
            duplicate = ingest(database, latest_correction)
            assert duplicate["duplicate"]
            assert actual == expected
            assert observation_clocks(path) == expected_clocks
            assert watched == [path]
            batch.flush()
    assert actual[:3] == [
        {"inserted": 36, "rejected": 0, "empty": False},
        {"inserted": 0, "rejected": 0, "duplicate": True},
        {"inserted": 0, "rejected": 0, "empty": False},
    ]
    assert actual[3]["inserted"] == 1
    assert stats(database) == stats(reference)
    assert path.read_bytes() == legacy_bytes
    assert read_audit(path) == _legacy_rows(reference_audit)


def test_numbered_parts_keep_order_and_do_not_rewrite_closed_files(tmp_path, monkeypatch):
    path = tmp_path / AUDIT_FILE
    _legacy_append(path, [_receipt(1)])
    directory = path.with_suffix("")
    first, second, third = (directory / f"{index:06d}.csv" for index in range(1, 4))
    _legacy_append(first, [_receipt(2), _receipt(3)])
    _legacy_append(second, [_receipt(4)])
    assert stats_audit.AUDIT_PART_BYTES == 40_000_000
    limit = first.stat().st_size
    monkeypatch.setattr(stats_audit, "AUDIT_PART_BYTES", limit)
    saved = {file: file.read_bytes() for file in (path, first)}
    before = (*_legacy_rows(path), *_legacy_rows(first), *_legacy_rows(second))
    assert tuple(read_audit(path)) == before

    with audit_batch(path) as batch:
        write_audit(path, [_receipt(3), _receipt(5)])
        batch.flush()
        assert audit_files(path) == (path, first, second)
        assert second.stat().st_size == limit
        full_second = second.read_bytes()
        write_audit(path, [_receipt(6)])
        batch.flush()

    assert audit_files(path) == (path, first, second, third)
    assert all(file.read_bytes() == content for file, content in saved.items())
    assert second.read_bytes() == full_second
    expected = tmp_path / "former.csv"
    _legacy_append(expected, [_receipt(index) for index in range(1, 7)])
    assert read_audit(path) == _legacy_rows(expected)
    for file in audit_files(path):
        assert is_audit_file(file)
    assert not is_audit_file(directory / "000000.csv")
    assert not is_audit_file(directory / "000002.csv" / ".." / "000003.csv")


def test_standalone_commit_failure_cleans_new_parts_and_keeps_the_previous_part(
    database, monkeypatch
):
    path = database.parent / AUDIT_FILE
    write_audit(path, [_receipt(1)])
    before = {file: file.read_bytes() for file in audit_files(path)}
    # Add one row to the existing part and spill the next to a newly created part.
    current = next(iter(before.values()))
    with io.StringIO(newline="") as stream:
        writer = csv.DictWriter(stream, AUDIT_FIELDS, lineterminator="\n")
        writer.writeheader()
        header_bytes = len(stream.getvalue().encode())
    monkeypatch.setattr(stats_audit, "AUDIT_PART_BYTES", len(current) * 2 - header_bytes)

    def fail_commit(_session):
        raise RuntimeError("synthetic commit failure")

    event.listen(Session, "before_commit", fail_commit)
    try:
        with pytest.raises(RuntimeError, match="synthetic commit failure"):
            with transaction(database, "stats_ingest_audit.csv") as (_, audit):
                write_audit(audit, [_receipt(2), _receipt(3)])
    finally:
        event.remove(Session, "before_commit", fail_commit)
    assert {file: file.read_bytes() for file in audit_files(path)} == before
    write_audit(path, [_receipt(2), _receipt(3)])
    assert [row["provider_fixture_id"] for row in read_audit(path)] == ["1", "2", "3"]
    assert len(audit_files(path)) == 2
