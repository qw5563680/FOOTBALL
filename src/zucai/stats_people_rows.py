"""Archive people observations without including them in model input shards."""

import hashlib
import io
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import zstandard

from zucai.sources.apif_stats import instant
from zucai.sources.base import _atomic_write
from zucai.stats_archive import validate_asset
from zucai.stats_people_store import PEOPLE_COLUMNS, migrate_people
from zucai.stats_release import (
    sha256,
    upload_checksums,
    upload_verified,
    validate_name,
    validate_tag,
)

PEOPLE_MANIFEST = "state/stats_people_rows_manifest.json"
PEOPLE_TABLES = tuple(PEOPLE_COLUMNS)


def read_people_manifest(root):
    path = Path(root) / PEOPLE_MANIFEST
    if not path.exists():
        return None
    if (
        path.is_symlink()
        or not path.is_file()
        or not path.resolve().is_relative_to(Path(root).resolve())
    ):
        raise ValueError("人员技术归档清单路径无效")
    block = json.loads(path.read_bytes())
    if (
        not isinstance(block, dict)
        or type(block.get("version")) is not int
        or block["version"] != 1
        or not isinstance(block.get("shards"), dict)
        or not block["shards"].keys() <= set(PEOPLE_TABLES)
        or not isinstance(block.get("raw_archives"), list)
    ):
        raise ValueError("人员技术归档清单无效")
    for table, shard in block["shards"].items():
        validate_asset(shard)
        if (
            shard.get("columns") != list(PEOPLE_COLUMNS[table])
            or type(shard.get("rows")) is not int
            or shard["rows"] < 1
            or not re.fullmatch(r"[a-f0-9]{64}", str(shard.get("content_sha256")))
            or shard["name"] != f"stats-people-{table}-{shard['content_sha256'][:16]}.jsonl.zst"
        ):
            raise ValueError("人员技术档案分片字段、行数或内容哈希无效")
    for asset in block["raw_archives"]:
        validate_asset(asset)
        if "checksum_asset" in asset:
            validate_asset(asset["checksum_asset"])
    if "checksum_asset" in block:
        if not block["shards"]:
            raise ValueError("人员技术档案空分片不得登记校验文件")
        validate_asset(block["checksum_asset"])
    return block


def _table_rows(db, table, columns):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
        with closing(db.execute(f"SELECT {','.join(columns)} FROM {table} ORDER BY id")) as rows:
            yield from rows


def _line(row):
    return (
        json.dumps(row, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()


def _snapshot(rows, output=None):
    count, digest = 0, hashlib.sha256()
    for row in rows:
        raw = _line(row)
        digest.update(raw)
        if output is not None:
            output.write(raw)
        count += 1
    return count, digest.hexdigest()


def verify_people_export(db, source):
    """Prevent publishing local changes without recording their full Release snapshot."""
    block = read_people_manifest(Path(source).parent) if source is not None else None
    actual = {
        table: _snapshot(_table_rows(db, table, columns))
        for table, columns in PEOPLE_COLUMNS.items()
    }
    if not any(count for count, _ in actual.values()):
        return  # The standard feeds restore intentionally keeps only the descriptor.
    shards = (block or {}).get("shards", {})
    if {table: (count, sha) for table, (count, sha) in actual.items() if count} != {
        table: (shard["rows"], shard["content_sha256"]) for table, shard in shards.items()
    }:
        raise ValueError("人员技术行尚未发布；先发布完整 Release 分片")


@contextmanager
def _read_rows(shard, working, release, shard_cache):
    cache = Path(shard_cache) if shard_cache is not None else None
    if cache is not None:
        cache.mkdir(parents=True, exist_ok=True)
    path = (cache or working) / f"{shard['sha256']}.jsonl.zst"
    if cache is not None and not path.exists() and (named := cache / shard["name"]).exists():
        path = named
    if not path.exists():
        if release is None:
            raise ValueError(f"本地缺少人员技术附件 {shard['name']}")
        release.download(shard["tag"], shard["name"], path)
    if path.is_symlink() or path.stat().st_size != shard["size"] or sha256(path) != shard["sha256"]:
        raise ValueError("人员技术档案分片 SHA256 或大小不符")
    try:
        with (
            path.open("rb") as raw,
            zstandard.ZstdDecompressor().stream_reader(raw) as decoded,
            io.BufferedReader(decoded) as stream,
        ):
            yield _validated_rows(stream, shard)
    except (zstandard.ZstdError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("人员技术档案分片无法解压或解析") from exc


def _validated_rows(stream, shard):
    fields = shard["columns"]
    digest = hashlib.sha256()
    count, last_id = 0, 0
    id_index = fields.index("id")
    for line in stream:
        row = json.loads(line)
        if (
            not isinstance(row, list)
            or len(row) != len(fields)
            or any(type(value) not in (int, str, type(None)) for value in row)
            or type(row[id_index]) is not int
            or row[id_index] <= last_id
            or _line(row) != line
        ):
            raise ValueError("人员技术档案分片行或 ID 无效")
        last_id = row[id_index]
        count += 1
        digest.update(line)
        yield row
    if count != shard["rows"] or digest.hexdigest() != shard["content_sha256"]:
        raise ValueError("人员技术档案分片解压后行数或哈希不符")


def _verify_previous(db, table, previous, working, release, shard_cache):
    columns = previous["columns"]
    mutable = columns.index("last_captured_utc") if "last_captured_utc" in columns else None
    id_index = columns.index("id")
    with (
        closing(_table_rows(db, table, columns)) as new,
        _read_rows(previous, working, release, shard_cache) as rows,
    ):
        current = next(new, None)
        for original in rows:
            while current is not None and current[id_index] < original[id_index]:
                current = next(new, None)
            if (
                current is not None
                and mutable is not None
                and current[mutable] >= original[mutable]
            ):
                original[mutable] = current[mutable]
            if current is None or original != list(current):
                raise ValueError("人员技术档案历史行缺失或改变")


def publish_people_rows(database, out, *, release, tag, run_id, raw_archives=(), shard_cache=None):
    """Reuse unchanged assets and require all prior observations before publishing."""
    database, out = Path(database).absolute(), Path(out)
    validate_tag(tag)
    validate_name(run_id)
    if not database.is_file():
        raise ValueError("人员技术档案需要已有数据库")
    previous = read_people_manifest(database.parent) or {"shards": {}, "raw_archives": []}
    raw = {(item["tag"], item["name"]): item for item in previous["raw_archives"]}
    for asset in raw_archives:
        validate_asset(asset)
        if "checksum_asset" in asset:
            validate_asset(asset["checksum_asset"])
        key = (asset["tag"], asset["name"])
        if key in raw and raw[key] != asset:
            raise ValueError("人员技术档案原件同名但哈希不同")
        raw[key] = asset
    out.mkdir(parents=True, exist_ok=True)
    block = {"version": 1, "shards": {}, "raw_archives": list(raw.values())}
    with (
        closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db,
        TemporaryDirectory(prefix="stats-people-publish-", dir=out) as temp,
    ):
        db.execute("BEGIN")
        working = Path(temp)
        pending = []
        for table, columns in PEOPLE_COLUMNS.items():
            old = previous["shards"].get(table)
            compressed = working / f"{table}.jsonl.zst"
            with (
                compressed.open("wb") as file,
                zstandard.ZstdCompressor(level=3).stream_writer(file) as stream,
            ):
                count, sha = _snapshot(_table_rows(db, table, columns), stream)
            if old and (count, sha) == (old["rows"], old["content_sha256"]):
                block["shards"][table] = old
                continue
            if old:
                if not count:
                    raise ValueError("人员技术档案历史表缺失；先恢复历史分片")
                _verify_previous(db, table, old, working, release, shard_cache)
            if count:
                target = out / f"stats-people-{table}-{sha[:16]}.jsonl.zst"
                compressed.replace(target)
                pending.append((table, columns, target, count, sha))
        for table, columns, target, count, sha in pending:
            asset = upload_verified(release, tag, target)
            block["shards"][table] = dict(
                asset, columns=list(columns), rows=count, content_sha256=sha
            )
        if not pending and previous.get("checksum_asset"):
            block["checksum_asset"] = previous["checksum_asset"]
        elif block["shards"]:
            block["checksum_asset"] = upload_checksums(
                release,
                tag,
                out,
                f"people-{run_id}",
                [block["shards"][table] for table in sorted(block["shards"])],
            )
    path = database.parent / PEOPLE_MANIFEST
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(
        path, (json.dumps(block, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    )
    return block


class PeopleCaptureCutoffError(ValueError):
    """A shard contains a capture at or after the frozen prediction cutoff."""


def restore_people_rows(
    database,
    archive=None,
    *,
    release,
    shard_cache=None,
    captured_before=None,
    source_database=None,
):
    """Install a verified snapshot atomically, optionally from a separate frozen source."""
    database = Path(database).absolute()
    source_path = database
    if source_database is not None:
        if database.exists() or database.is_symlink():
            raise ValueError("人员技术档案的独立恢复目标必须是新路径")
        source_path = Path(source_database).absolute()
    block = read_people_manifest(database.parent)
    if archive is not None:
        from zucai.cloud_feeds import archive_info

        meta = archive_info(Path(archive))
        remote = read_people_manifest(archive) if PEOPLE_MANIFEST in meta["files"] else None
        if remote != block:
            raise ValueError("人员技术档案和数据库旁的清单不同；先恢复同一份 feeds 归档")
    result = dict.fromkeys(PEOPLE_TABLES, 0)
    if block is None:
        return result
    if not source_path.is_file():
        raise ValueError("人员技术档案需要已有数据库")
    cutoff = instant(captured_before) if captured_before is not None else None
    from zucai.db import get_engine

    with TemporaryDirectory(prefix="stats-people-restore-", dir=database.parent) as temp:
        working = Path(temp)
        stage = working / "people.db"
        with (
            closing(sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True)) as source,
            closing(sqlite3.connect(stage)) as copy,
        ):
            source.backup(copy)
        engine = get_engine(stage)
        try:
            migrate_people(engine)
        finally:
            engine.dispose()
        with closing(sqlite3.connect(stage)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for table, columns in PEOPLE_COLUMNS.items():
                fields = ",".join(columns)
                marks = ",".join("?" for _ in columns)
                id_index = columns.index("id")
                captured_index = columns.index("captured_utc")
                shard = block["shards"].get(table)
                if not shard:
                    if db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
                        raise ValueError("人员技术档案恢复快照缺表")
                    continue
                with _read_rows(shard, working, release, shard_cache) as rows:
                    for row in rows:
                        if cutoff is not None and instant(row[captured_index]) >= cutoff:
                            raise PeopleCaptureCutoffError("人员表含不早于当班截点的采集记录")
                        old = db.execute(
                            f"SELECT {fields} FROM {table} WHERE id=?", (row[id_index],)
                        ).fetchone()
                        if old is not None:
                            if list(old) != row:
                                raise ValueError("人员技术档案恢复时 ID 冲突")
                            continue
                        db.execute(
                            f"INSERT INTO {table} ({fields}) VALUES ({marks})",
                            row,
                        )
                        result[table] += 1
                if _snapshot(_table_rows(db, table, columns)) != (
                    shard["rows"],
                    shard["content_sha256"],
                ):
                    raise ValueError("人员技术档案恢复快照行数或哈希不符")
        if source_database is not None or any(result.values()):
            stage.replace(database)
    return result
