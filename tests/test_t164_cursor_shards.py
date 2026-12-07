"""Exercise lossless cursor migration, targeted writes, and archive integrity offline."""

import hashlib
import json
import os
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

import pytest

from zucai import stats_cursor
from zucai.stats_cursor import CURSOR_FILE, cursor_files, is_cursor_file, load_cursor, save_cursor
from zucai.stats_schedule import record, unit

NOW = datetime(2026, 12, 7, 9, tzinfo=UTC)


def make_cursor():
    cursor = {
        "owner_metadata": {"标签": ["原样", {"nested": None}]},
        "records": {},
        "version": 1,
        "unsupported": {"45:2026:lineups": "保留本季状态"},
        "empty_circuits": {"45:2026:events": {"fixture_ids": ["101", "102"]}},
    }
    rows = [
        unit("statistics", 45, 2026, "101", league="英足总杯"),
        unit("fd", "D1", 2022, league="德甲"),
        unit("events", 45, 2026, "102", league="英足总杯"),
        unit("statistics", 17, 2026, "103", league="亚冠精英"),
    ]
    for row in rows:
        record(cursor, row, "pending", NOW)
    return cursor


def write_legacy(path, cursor):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(cursor, ensure_ascii=False, indent=2) + "\n").encode()
    path.write_bytes(raw)
    return raw


def file_contents(path):
    return {file.name: file.read_bytes() for file in cursor_files(path)}


def test_legacy_migrates_to_a_complete_ordered_split(tmp_path):
    path = tmp_path / CURSOR_FILE
    cursor = make_cursor()
    write_legacy(path, cursor)
    assert cursor_files(path) == (path,)
    assert load_cursor(path) == cursor

    save_cursor(path, load_cursor(path))

    assert not path.exists()
    files = cursor_files(path)
    assert [item.name for item in files] == [
        "meta.json",
        "apif-17-2026.json",
        "apif-45-2026.json",
        "fd-D1-2022.json",
    ]
    assert all(is_cursor_file(item.relative_to(tmp_path).as_posix()) for item in files)
    assert not is_cursor_file("state/stats_backfill_cursor/apif-045-2026.json")
    assert not is_cursor_file("state/stats_backfill_cursor/nested/apif-45-2026.json")
    assert not is_cursor_file("state/stats_backfill_cursor/../meta.json")
    merged = load_cursor(path)
    assert merged == cursor
    assert list(merged) == list(cursor)
    assert list(merged["records"]) == list(cursor["records"])


def test_updating_two_groups_writes_only_those_groups_and_metadata(tmp_path):
    path = tmp_path / CURSOR_FILE
    cursor = make_cursor()
    save_cursor(path, cursor)
    before = file_contents(path)
    fixed = 1_000_000_000_000_000_000
    for file in cursor_files(path):
        os.utime(file, ns=(fixed, fixed))
    save_cursor(path, cursor)
    assert all(file.stat().st_mtime_ns == fixed for file in cursor_files(path))

    cursor["records"]["apif:45:2026:events:102:history"]["outcome"] = "ok"
    cursor["records"]["fd:D1:2022:fd::history"]["outcome"] = "ok"
    save_cursor(path, cursor)

    after = file_contents(path)
    changed = {"apif-45-2026.json", "fd-D1-2022.json", "meta.json"}
    assert {name for name, raw in after.items() if raw != before[name]} == changed
    assert {file.name for file in cursor_files(path) if file.stat().st_mtime_ns != fixed} == changed
    assert load_cursor(path) == cursor


def test_removing_scope_does_not_rewrite_unrelated_shards(tmp_path):
    path = tmp_path / CURSOR_FILE
    cursor = make_cursor()
    save_cursor(path, cursor)
    before = file_contents(path)
    del cursor["records"]["fd:D1:2022:fd::history"]
    save_cursor(path, cursor)
    after = file_contents(path)
    assert "fd-D1-2022.json" not in after
    assert after["apif-17-2026.json"] == before["apif-17-2026.json"]
    assert after["apif-45-2026.json"] == before["apif-45-2026.json"]
    assert load_cursor(path) == cursor
    assert list(load_cursor(path)["records"]) == list(cursor["records"])


def test_failed_migration_keeps_readable_legacy_file(tmp_path, monkeypatch):
    path = tmp_path / CURSOR_FILE
    cursor = make_cursor()
    original = write_legacy(path, cursor)
    write = Path.write_bytes

    def failed_write(file, data):
        if file.name == "fd-D1-2022.json":
            raise OSError("offline simulated write failure")
        return write(file, data)

    monkeypatch.setattr(Path, "write_bytes", failed_write)
    with pytest.raises(OSError, match="offline simulated"):
        save_cursor(path, cursor)
    assert path.read_bytes() == original
    assert cursor_files(path) == (path,)
    assert load_cursor(path) == cursor


def test_failed_split_update_restores_previous_bytes(tmp_path, monkeypatch):
    path = tmp_path / CURSOR_FILE
    initial = make_cursor()
    save_cursor(path, initial)
    before = file_contents(path)
    replace = Path.replace

    def failed_replacement(source, target):
        if source.parent.name == "cursor" and source.name == "fd-D1-2022.json":
            raise OSError("offline simulated replacement failure")
        return replace(source, target)

    monkeypatch.setattr(Path, "replace", failed_replacement)
    changed = deepcopy(initial)
    changed["records"]["apif:45:2026:events:102:history"]["outcome"] = "ok"
    changed["records"]["fd:D1:2022:fd::history"]["outcome"] = "ok"
    with pytest.raises(OSError, match="offline simulated"):
        save_cursor(path, changed)
    assert file_contents(path) == before
    assert load_cursor(path) == initial


@pytest.mark.parametrize("damage", ["missing", "hash", "scope", "order", "mixed", "symlink"])
def test_invalid_split_does_not_silently_return_incomplete_records(tmp_path, damage):
    path = tmp_path / CURSOR_FILE
    cursor = make_cursor()
    save_cursor(path, cursor)
    meta_path, _, shard, _ = cursor_files(path)
    if damage == "missing":
        shard.unlink()
    elif damage == "hash":
        shard.write_bytes(shard.read_bytes() + b"\n")
    elif damage == "scope":
        raw = shard.read_bytes().replace(b"apif:45:2026:", b"apif:46:2026:")
        shard.write_bytes(raw)
        meta = json.loads(meta_path.read_bytes())
        meta["shards"][shard.name] = hashlib.sha256(raw).hexdigest()
        meta_path.write_text(json.dumps(meta))
    elif damage == "order":
        meta = json.loads(meta_path.read_bytes())
        meta["order"].pop()
        meta_path.write_text(json.dumps(meta))
    elif damage == "mixed":
        write_legacy(path, cursor)
    else:
        substitute = tmp_path / "substitute.json"
        shard.rename(substitute)
        shard.symlink_to(substitute)
    with pytest.raises(ValueError, match="游标"):
        load_cursor(path)


@pytest.mark.parametrize(
    "key", ["apif:045:2026:x", "fd:../D1:2022:x", "apif:45:026:x", "other:45:2026:x"]
)
def test_legacy_scope_parts_are_validated_without_writing(tmp_path, key):
    path = tmp_path / CURSOR_FILE
    cursor = make_cursor()
    cursor["records"][key] = {"unit": {"key": key}, "attempts": 0}
    write_legacy(path, cursor)
    with pytest.raises(ValueError, match="键范围"):
        load_cursor(path)
    with pytest.raises(ValueError, match="键范围"):
        save_cursor(path, cursor)
    assert cursor_files(path) == (path,)


def test_oversized_split_fails_before_legacy_migration(tmp_path, monkeypatch):
    path = tmp_path / CURSOR_FILE
    cursor = make_cursor()
    original = write_legacy(path, cursor)
    monkeypatch.setattr(stats_cursor, "MAX_CURSOR_PART_BYTES", 100)
    with pytest.raises(ValueError, match="50 MB.*apif-17-2026"):
        save_cursor(path, cursor)
    assert path.read_bytes() == original
    assert cursor_files(path) == (path,)
