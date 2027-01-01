"""Prepare an isolated copy of the frozen training database and its technical rows."""

import argparse
import hashlib
import json
import logging
import re
import shutil
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from zucai.predict.goal_pricing import t263_halves, t263_transfers
from zucai.referees import FILES as REFEREES
from zucai.stats_archive import (
    INDEX_FILE,
    ROW_TABLES,
    ROWS_MANIFEST,
    row_snapshot,
    validate_stats_manifest,
)
from zucai.stats_audit import audit_files
from zucai.stats_failures import SCOPED_AUDIT
from zucai.stats_release import ReleaseStore, sha256
from zucai.stats_rows import restore_rows

LOG = logging.getLogger(__name__)
TECHNICAL_RESTORE_REASONS = {
    "technical_data_empty",
    "technical_restore_failed",
    "technical_restore_timeout",
    "technical_data_invalid",
    "technical_training_empty",
}
_PROOF = "state/goal_pricing_input.json"
_AUDITS = ("stats_ingest_audit.csv", "injuries_ingest_audit.csv", *REFEREES)


@dataclass(frozen=True)
class TechnicalInputs:
    database_sha256: str
    manifest_sha256: str
    rows: dict[str, int]


class TechnicalRestoreError(ValueError):
    def __init__(self, reason_code, message, *, manifest_sha256=None):
        super().__init__(message)
        self.reason_code = reason_code
        self.manifest_sha256 = manifest_sha256


def _static_database(path):
    wal = path.with_name(path.name + "-wal")
    if wal.exists() and wal.stat().st_size:
        raise ValueError("后台进球定价须使用完整的静态 SQLite 数据库副本")


def _read_manifest(path, expected=None):
    digest = None
    try:
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        block = json.loads(raw)
        if expected is not None and expected != digest:
            raise ValueError("技术行清单 SHA256 与冻结清单不符")
        if block.get("version") not in (2, 3):
            raise ValueError("需要 version 2/3 技术行分片清单")
        validate_stats_manifest({"technical_data": block, "files": {INDEX_FILE: ""}})
    except OSError as exc:
        raise TechnicalRestoreError("technical_restore_failed", "技术行清单不可读") from exc
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise TechnicalRestoreError(
            "technical_data_invalid", str(exc), manifest_sha256=digest
        ) from exc
    if not block["counts"]["match_stats"]:
        raise TechnicalRestoreError(
            "technical_data_empty", "技术行清单没有球队统计", manifest_sha256=digest
        )
    return raw, digest, block


def _restored_counts(path, block, *, verify_snapshot=False, scoped_snapshot=None):
    _static_database(path)
    uri = path.resolve(strict=True).as_uri() + "?mode=ro&immutable=1"
    expected = {table: block["counts"].get(table, 0) for table in ROW_TABLES}
    with closing(sqlite3.connect(uri, uri=True)) as db:
        actual = {
            table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in expected
        }
        if actual != expected:
            raise ValueError("技术行恢复后各表行数与清单不符")
        snapshot = scoped_snapshot if scoped_snapshot is not None else block.get("snapshot")
        if (
            verify_snapshot
            and snapshot is not None
            and row_snapshot(db, snapshot["counts"]) != snapshot
        ):
            raise ValueError("技术行恢复库的内容与清单快照不符")
    return actual


class _ReleaseReader:
    def __init__(self, release, manifest_sha256):
        self.release = release
        self.manifest_sha256 = manifest_sha256

    def download(self, tag, name, destination):
        try:
            return self.release.download(tag, name, destination)
        except (OSError, RuntimeError, ValueError) as exc:
            raise TechnicalRestoreError(
                "technical_restore_failed",
                f"无法取得清单所列的技术附件 {tag}/{name}",
                manifest_sha256=self.manifest_sha256,
            ) from exc


def restore_technical_database(
    source_db,
    dest_db,
    manifest_path,
    *,
    expected_database_sha256=None,
    expected_manifest_sha256=None,
    release=None,
    shard_cache=None,
    transfers=True,
):
    """Restore pinned shards into a new DB in the caller's private working directory."""
    source, destination = Path(source_db), Path(dest_db)
    manifest_path = Path(manifest_path)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    raw, manifest_sha, block = _read_manifest(manifest_path, expected_manifest_sha256)
    try:
        _static_database(source)
        shutil.copyfile(source, destination)
        original_sha = sha256(destination)
        if expected_database_sha256 is not None and original_sha != expected_database_sha256:
            raise ValueError("进球定价后台训练库与正式冻结记录不符")
        if release is None:
            release = ReleaseStore()
        scoped_snapshot = {}
        scoped_audit = manifest_path.parent / "audit" / Path(SCOPED_AUDIT).name
        with TemporaryDirectory(prefix="goal-pricing-manifest-", dir=destination.parent) as temp:
            pinned = Path(temp) / "stats_rows_manifest.json"
            pinned.write_bytes(raw)
            restore_rows(
                destination,
                pinned,
                release=_ReleaseReader(release, manifest_sha),
                shard_cache=shard_cache,
                scoped_audit=scoped_audit,
                scoped_snapshot=scoped_snapshot,
            )
        rows = _restored_counts(destination, block)
        (destination.parent / ROWS_MANIFEST).write_bytes(raw)
        proof = {"database_sha256": original_sha, "manifest_sha256": manifest_sha}
        if scoped_snapshot:
            proof["scoped_snapshot"] = scoped_snapshot
        (destination.parent / _PROOF).write_bytes((json.dumps(proof) + "\n").encode())
    except TechnicalRestoreError:
        destination.unlink(missing_ok=True)
        raise
    except OSError as exc:
        destination.unlink(missing_ok=True)
        raise TechnicalRestoreError(
            "technical_restore_failed", "技术行副本无法读取或写入", manifest_sha256=manifest_sha
        ) from exc
    except (AttributeError, KeyError, TypeError, ValueError, sqlite3.DatabaseError) as exc:
        destination.unlink(missing_ok=True)
        raise TechnicalRestoreError(
            "technical_data_invalid", str(exc), manifest_sha256=manifest_sha
        ) from exc
    if transfers:
        stage_transfers(destination.parent, release)
    return TechnicalInputs(original_sha, manifest_sha, rows)


def stage_transfers(root, release):
    """Only a version that reads transfers needs the list. Nothing here may stop the others."""
    try:
        t263_transfers.stage(root, release=release)
    except Exception as exc:
        LOG.warning("转会名单没有还原，要用它的版本这一班出不来：%s", exc)


def read_technical_inputs(database, *, checked_sha256=None):
    """Verify the restored database against the manifest and provenance of its original copy."""
    database = Path(database)
    try:
        proof = json.loads((database.parent / _PROOF).read_bytes())
        has_scoped_snapshot = "scoped_snapshot" in proof
        scoped_snapshot = proof.pop("scoped_snapshot", None)
        if proof.keys() != {"database_sha256", "manifest_sha256"} or not all(
            isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest)
            for digest in proof.values()
        ):
            raise ValueError("技术行复算依据格式无效")
        _, manifest_sha, block = _read_manifest(
            database.parent / ROWS_MANIFEST, proof["manifest_sha256"]
        )
        snapshot_tables = block.get("snapshot", {}).get("counts", ROW_TABLES)
        if has_scoped_snapshot and (
            not isinstance(scoped_snapshot, dict)
            or scoped_snapshot.get("counts")
            != {table: block["counts"].get(table, 0) for table in snapshot_tables}
        ):
            raise ValueError("并队后技术行复算快照不完整")
        # A job receipt binds the exact file whose snapshot was checked at restore.
        # Standalone readers have no such receipt and must recompute the snapshot.
        if checked_sha256 is not None and sha256(database) != checked_sha256:
            raise ValueError("还原库 SHA256 与本班已核验行快照不符")
        counts = _restored_counts(
            database, block, verify_snapshot=checked_sha256 is None, scoped_snapshot=scoped_snapshot
        )
        return TechnicalInputs(proof["database_sha256"], manifest_sha, counts)
    except TechnicalRestoreError:
        raise
    except (AttributeError, KeyError, OSError, TypeError, ValueError, sqlite3.DatabaseError) as exc:
        raise ValueError(f"复算技术库与清单或恢复依据不符：{exc}") from exc


class _LocalRelease:
    def __init__(self, directory):
        self.directory = directory

    def download(self, tag, name, destination):
        return shutil.copyfile(self.directory / tag / name, destination)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path, help="正式阶段冻结的原始静态库")
    parser.add_argument("--manifest", required=True, type=Path, help="同一数据提交的技术行清单")
    parser.add_argument("--database-sha256", help="正式冻结库的预期 SHA256")
    parser.add_argument("--manifest-sha256", help="技术行清单的预期 SHA256")
    parser.add_argument("--shard-cache", required=True, type=Path, help="仅使用已下载的本地附件")
    parser.add_argument("--out", required=True, type=Path, help="新的输出目录")
    args = parser.parse_args(argv)
    if args.out.exists() or args.out.is_symlink():
        raise FileExistsError(args.out)
    if not args.shard_cache.is_dir():
        raise FileNotFoundError(args.shard_cache)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".goal-pricing-", dir=args.out.parent) as temp:
        stage = Path(temp) / "complete"
        stage.mkdir()
        for name in _AUDITS:
            directory = args.manifest.parent / "audit"
            for source in audit_files(directory / name):
                audit = stage / "state/audit" / source.relative_to(directory)
                audit.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, audit)
        for source in t263_halves.list_files(args.manifest.parent.parent):
            half = stage / t263_halves.FOLDER / source.name
            half.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, half)
        people = args.manifest.parent / Path(t263_transfers.MANIFEST).name
        if people.exists():
            (stage / "state").mkdir(exist_ok=True)
            shutil.copyfile(people, stage / t263_transfers.MANIFEST)
        restore_technical_database(
            args.database,
            stage / "zucai.db",
            args.manifest,
            expected_database_sha256=args.database_sha256,
            expected_manifest_sha256=args.manifest_sha256,
            release=_LocalRelease(args.shard_cache),
            shard_cache=args.shard_cache,
        )
        stage.rename(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
