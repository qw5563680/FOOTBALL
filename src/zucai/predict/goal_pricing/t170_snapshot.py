"""Restore the pinned personnel and identity evidence in a private T170 database."""

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

from zucai.stats_audit import is_audit_file
from zucai.stats_people_identity import APPROVAL_SNAPSHOT, ORDINARY_AUDIT, RECEIPTS, SCOPED_AUDIT
from zucai.stats_people_rows import (
    PEOPLE_MANIFEST,
    PeopleCaptureCutoffError,
    read_people_manifest,
    restore_people_rows,
)

FEED_MANIFEST = "feed_manifest.json"
PERSONNEL_RESTORE_REASONS = {
    "turnover_manifest_missing": "冻结采集记录没有人员表清单",
    "turnover_data_invalid": "人员表或球队归属证据校验失败",
    "turnover_restore_failed": "人员表分片未能恢复",
    "turnover_data_empty": "冻结人员表没有转会记录",
    "turnover_capture_after_cutoff": "人员表含不早于当班截点的采集记录",
}
_IDENTITY_FILES = (APPROVAL_SNAPSHOT, ORDINARY_AUDIT, SCOPED_AUDIT, RECEIPTS)
_TRANSFER_SHARD = "player_transfers"


class PeopleSnapshotError(ValueError):
    def __init__(self, reason_code):
        super().__init__(PERSONNEL_RESTORE_REASONS[reason_code])
        self.reason_code = reason_code


@dataclass(frozen=True)
class PeopleSnapshot:
    manifest_sha256: str
    feed_manifest_sha256: str
    approval_sha256: str
    files: dict[str, str]
    rows: dict[str, int]
    restore_seconds: float

    @property
    def transfer_rows(self):
        return self.rows[_TRANSFER_SHARD]


def snapshot_keys(files, *, archived_approval_required=True):
    if PEOPLE_MANIFEST not in files:
        raise PeopleSnapshotError("turnover_manifest_missing")
    audit = [key for key in sorted(files) if is_audit_file(key)]
    if (archived_approval_required and APPROVAL_SNAPSHOT not in files) or not audit:
        raise PeopleSnapshotError("turnover_data_invalid")
    return (PEOPLE_MANIFEST, *(key for key in _IDENTITY_FILES if key in files), *audit)


def _pinned_bytes(root, key, expected=None):
    path = root / key
    if path.is_symlink() or not path.resolve().is_relative_to(root):
        raise ValueError(f"人员表证据路径无效：{key}")
    raw = path.read_bytes()
    if expected is not None and hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"人员表证据哈希不符：{key}")
    return raw


class _ReleaseReader:
    def __init__(self, release):
        self.release = release

    def download(self, tag, name, destination):
        try:
            return self.release.download(tag, name, destination)
        except (OSError, ValueError, RuntimeError) as exc:
            raise PeopleSnapshotError("turnover_restore_failed") from exc


def restore_people_snapshot(
    database,
    archive,
    *,
    release,
    shard_cache=None,
    expected_feed_sha256=None,
    daily_cutoff=None,
    replay_aliases=None,
    source_database=None,
):
    """Materialize checked sidecars and personnel rows in a private technical DB."""
    started = perf_counter()
    root = Path(archive).resolve()
    destination = Path(database)
    directory = destination.resolve().parent
    try:
        if source_database is not None and (
            daily_cutoff is not None
            or directory.is_relative_to(root)
            or directory == Path(source_database).resolve().parent
            or destination.exists()
            or destination.is_symlink()
        ):
            raise ValueError("人员表独立恢复需要新的离线回放数据库路径")
        raw = _pinned_bytes(root, FEED_MANIFEST, expected_feed_sha256)
        feed_sha = hashlib.sha256(raw).hexdigest()
        files = json.loads(raw)["files"]
        if not isinstance(files, dict) or not isinstance(files.get(PEOPLE_MANIFEST, ""), str):
            raise ValueError("人员表证据清单无效")
        if replay_aliases is not None and (daily_cutoff is not None or directory == root):
            raise ValueError("只有独立回放副本可以指定归属批准表")
        pinned = {
            key: files[key]
            for key in snapshot_keys(files, archived_approval_required=replay_aliases is None)
        }
        if any(not isinstance(value, str) or len(value) != 64 for value in pinned.values()):
            raise ValueError("人员表证据哈希格式无效")
        # Reject undeclared identity files in a reused working directory.
        for key in _IDENTITY_FILES:
            if key not in pinned and (directory / key).exists():
                raise ValueError(f"复算目录含非当班球队归属证据：{key}")
        for key, want in pinned.items():
            content = _pinned_bytes(root, key, want)
            if directory != root:
                path = directory / key
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
        approval_sha = pinned.get(APPROVAL_SNAPSHOT)
        if replay_aliases is not None:
            aliases = Path(replay_aliases)
            approval = _pinned_bytes(aliases.parent.resolve(), aliases.name, approval_sha)
            if approval_sha is None:
                approval_sha = hashlib.sha256(approval).hexdigest()
                path = directory / APPROVAL_SNAPSHOT
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(approval)
        if directory != root:
            (directory / FEED_MANIFEST).write_bytes(raw)
        manifest = read_people_manifest(directory)
        if _TRANSFER_SHARD not in manifest["shards"]:
            raise PeopleSnapshotError("turnover_data_empty")
        expected = {table: item["rows"] for table, item in manifest["shards"].items()}
        restored = restore_people_rows(
            database,
            release=_ReleaseReader(release) if release is not None else None,
            shard_cache=shard_cache,
            captured_before=daily_cutoff,
            source_database=source_database,
        )
        # restore_people_rows also compares full hashes. A fresh technical copy has no prior rows.
        if {table: count for table, count in restored.items() if count} != expected:
            raise ValueError("人员表恢复行数与冻结清单不符")
    except PeopleSnapshotError:
        raise
    except PeopleCaptureCutoffError as exc:
        raise PeopleSnapshotError("turnover_capture_after_cutoff") from exc
    except (KeyError, TypeError, ValueError, sqlite3.DatabaseError) as exc:
        raise PeopleSnapshotError("turnover_data_invalid") from exc
    except OSError as exc:
        raise PeopleSnapshotError("turnover_restore_failed") from exc
    return PeopleSnapshot(
        pinned[PEOPLE_MANIFEST], feed_sha, approval_sha, pinned, expected, perf_counter() - started
    )
