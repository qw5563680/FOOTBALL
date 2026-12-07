"""Offline proof of technical sidecar migration, exact hashes and reused restores."""

import csv
import json
import shutil
from datetime import date

import pytest

from zucai.cloud_feeds import MANIFEST, archive_info, digest, export_feeds, restore_feeds
from zucai.db import get_engine, init_db
from zucai.stats_audit import AUDIT_FIELDS, AUDIT_FILE, audit_files, iter_audit
from zucai.stats_cursor import CURSOR_FILE, cursor_files, load_cursor, save_cursor


def _receipt(path, key):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=AUDIT_FIELDS)
        writer.writeheader()
        writer.writerow({"record_key": key})


@pytest.fixture
def migrated(tmp_path):
    data = tmp_path / "working"
    data.mkdir()
    database = data / "feeds.db"
    engine = get_engine(database)
    try:
        init_db(engine)
    finally:
        engine.dispose()
    audit = data / AUDIT_FILE
    _receipt(audit, "legacy")
    cursor = data / CURSOR_FILE
    keys = ("apif:45:2026:events:10:history", "fd:D1:2022:fd::history")
    original = dict(
        version=1,
        records={key: {"unit": {"key": key}, "attempts": 1} for key in keys},
        unsupported={},
    )
    cursor.write_text(json.dumps(original))
    archive = tmp_path / "archive"
    old = export_feeds(database, archive, date(2026, 12, 7), "before")
    assert {AUDIT_FILE, CURSOR_FILE} <= old["files"].keys()
    legacy = archive.with_name("legacy")
    shutil.copytree(archive, legacy)

    for index in (1, 2):
        _receipt(audit.with_suffix("") / f"{index:06}.csv", f"part-{index}")
    save_cursor(cursor, original)
    meta = export_feeds(database, archive, date(2026, 12, 7), "after")
    paths = (*audit_files(audit), *cursor_files(cursor))
    expected = {path.relative_to(data).as_posix(): path.read_bytes() for path in paths}
    return database, legacy, archive, old, meta, expected, original


def test_export_and_restore_copy_every_shard_and_remove_stale_representation(migrated, tmp_path):
    database, legacy, archive, old, meta, expected, original = migrated
    assert meta == archive_info(archive)
    assert meta["files"][AUDIT_FILE] == old["files"][AUDIT_FILE]
    assert CURSOR_FILE not in meta["files"] and not (archive / CURSOR_FILE).exists()
    assert {key: (archive / key).read_bytes() for key in expected} == expected
    assert {key: meta["files"][key] for key in expected} == {
        key: digest(archive / key) for key in expected
    }
    unchanged = archive / AUDIT_FILE
    original_stat = unchanged.stat().st_mtime_ns
    export_feeds(database, archive, date(2026, 12, 7), "again")
    assert unchanged.stat().st_mtime_ns == original_stat

    dest = tmp_path / "reused" / "feeds.db"
    assert restore_feeds(legacy, dest) == old
    assert (dest.parent / CURSOR_FILE).exists()
    assert restore_feeds(archive, dest) == archive_info(archive)
    assert not (dest.parent / CURSOR_FILE).exists()
    assert {key: (dest.parent / key).read_bytes() for key in expected} == expected
    assert [row["record_key"] for row in iter_audit(dest.parent / AUDIT_FILE)] == [
        "legacy",
        "part-1",
        "part-2",
    ]
    assert load_cursor(dest.parent / CURSOR_FILE) == original

    # Reusing the working target with an older archive cannot leave later shards behind.
    restore_feeds(legacy, dest)
    assert cursor_files(dest.parent / CURSOR_FILE) == (dest.parent / CURSOR_FILE,)
    assert audit_files(dest.parent / AUDIT_FILE) == (dest.parent / AUDIT_FILE,)
    assert load_cursor(dest.parent / CURSOR_FILE) == original


@pytest.mark.parametrize("part", ["audit", "cursor"])
def test_restore_rejects_unlisted_audit_or_missing_cursor_part(migrated, tmp_path, part):
    _, _, archive, _, meta, _, _ = migrated
    if part == "audit":
        del meta["files"]["state/audit/stats_ingest_audit/000002.csv"]
    else:
        key = "state/stats_backfill_cursor/apif-45-2026.json"
        (archive / key).unlink()
        del meta["files"][key]
    (archive / MANIFEST).write_text(json.dumps(meta))
    dest = tmp_path / "unchanged" / "feeds.db"
    dest.parent.mkdir()
    dest.write_bytes(b"untouched target")
    with pytest.raises(ValueError, match="审计|游标"):
        restore_feeds(archive, dest)
    assert dest.read_bytes() == b"untouched target"
