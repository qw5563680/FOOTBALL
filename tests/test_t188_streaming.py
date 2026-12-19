"""T188 keeps SQL values, immutable assets and failed restore semantics."""

import hashlib
import io
import json
import logging
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest
import zstandard

from test_stats_rows import LocalRelease, publish, rows, seed
from zucai import stats_benchmark, stats_rows
from zucai.stats_archive import ROWS_MANIFEST, row_snapshot
from zucai.stats_release import sha256
from zucai.stats_schema import STATS_COLUMNS


@pytest.fixture
def archive(tmp_path):
    database = tmp_path / "input.db"
    seed(database, versions=3)
    release = LocalRelease(tmp_path / "local")
    block = publish(database, tmp_path / "published", release)
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("DELETE FROM match_stats")
    return database, block, release


def _raw_rows(shard, release):
    path = release.root / shard["tag"] / shard["name"]
    with zstandard.ZstdDecompressor().stream_reader(io.BytesIO(path.read_bytes())) as stream:
        return stream.read().splitlines(keepends=True)


def _split(database, block, release, *, duplicate=False):
    (shard,) = block["row_shards"]
    lines = _raw_rows(shard, release)
    if duplicate:
        lines[-1] = lines[0]
    parts = []
    for number, line in enumerate(lines):
        data = zstandard.ZstdCompressor().compress(line)
        name = f"part-{number}.jsonl.zst"
        (release.root / shard["tag"] / name).write_bytes(data)
        parts.append(
            dict(
                shard,
                name=name,
                sha256=hashlib.sha256(data).hexdigest(),
                size=len(data),
                rows=1,
                counts=dict(shard["counts"], match_stats=1),
            )
        )
    block["row_shards"] = parts
    (database.parent / ROWS_MANIFEST).write_text(json.dumps(block))


def test_streams_one_asset_without_plaintext_and_checks_conflicts(
    archive, monkeypatch, caplog, tmp_path
):
    database, block, release = archive
    _split(database, block, release)
    download = release.download
    decode = stats_rows._decode_row
    decoded = []

    def count(line):
        table, row = decode(line)
        decoded.append(row)
        return table, row

    def next_shard(tag, name, dest):
        assert not list(dest.parent.glob("*.jsonl*"))
        return download(tag, name, dest)

    monkeypatch.setattr(release, "download", next_shard)
    monkeypatch.setattr(stats_rows, "_decode_row", count)
    caplog.set_level(logging.INFO, logger="zucai.stats_rows")
    stats_rows.restore_rows(database, release=release)
    assert len(decoded) == 3
    assert [list(row) for row in rows(database)] == decoded
    decoded.clear()
    published = publish(database, tmp_path / "second", release)
    assert len(decoded) == 3
    assert block["snapshot"] == published["snapshot"]
    for stage in ("restore_rows", "publish_rows"):
        assert caplog.text.count(f"{stage} 开始") == 1
        assert caplog.text.count(f"{stage} 结束（成功），用时") == 1
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("UPDATE match_stats SET value=999 WHERE id=3")
    before = sha256(database)
    with pytest.raises(ValueError, match="技术数据行 ID 冲突"):
        stats_rows.restore_rows(database, release=release)
    assert before == sha256(database)
    assert "restore_rows 结束（失败），用时" in caplog.text


@pytest.mark.parametrize("failure", ["duplicate", "digest", "bad_json", "wrong_count"])
def test_last_shard_failure_keeps_original_db_and_manifest(archive, failure, tmp_path, caplog):
    db, block, release = archive
    _split(db, block, release, duplicate=failure == "duplicate")
    last = block["row_shards"][-1]
    file = release.root / last["tag"] / last["name"]
    if failure == "digest":
        file.write_bytes(b"wrong")
    if failure in {"bad_json", "wrong_count"}:
        raw = b"not a JSON line\n" if failure == "bad_json" else b""
        file.write_bytes(zstandard.ZstdCompressor().compress(raw))
        last.update(size=file.stat().st_size, sha256=sha256(file))
    manifest = tmp_path / ROWS_MANIFEST
    manifest.write_text(json.dumps(block))
    before = sha256(db), sha256(manifest)
    caplog.set_level(logging.INFO, logger="zucai.stats_rows")
    with pytest.raises(ValueError, match="重复行 ID|SHA256|JSON 校验|行数校验"):
        stats_rows.restore_rows(db, release=release)
    assert before == (sha256(db), sha256(manifest))
    assert len(release.downloads) == 3
    assert not list(tmp_path.glob("stats-restore-*"))
    assert "restore_rows 结束（失败），用时" in caplog.text


def test_new_rows_insert_without_id_probes_and_repeat_reads_in_batches(archive, monkeypatch):
    db, block, release = archive
    connect = sqlite3.connect
    statements = []

    def trace(path, *args, **kwargs):
        conn = connect(path, *args, **kwargs)
        if Path(str(path)).name == "rows.db":
            conn.set_trace_callback(statements.append)
        return conn

    monkeypatch.setattr(stats_rows.sqlite3, "connect", trace)
    monkeypatch.setattr(stats_rows, "_BATCH", 2)
    assert stats_rows.restore_rows(db, release=release)["match_stats"] == 3
    assert not any("FROM match_stats WHERE id" in sql for sql in statements)
    statements.clear()
    assert stats_rows.restore_rows(db, release=release)["match_stats"] == 0
    assert sum("FROM match_stats WHERE id IN" in sql for sql in statements) == 2
    with closing(connect(db)) as conn:
        digest = row_snapshot(conn)
        for table, value in digest["sha256"].items():
            query = f"SELECT {','.join(STATS_COLUMNS[table])} FROM {table} ORDER BY id"
            raw = "".join(
                json.dumps(list(row), ensure_ascii=False, separators=(",", ":")) + "\n"
                for row in conn.execute(query)
            )
            assert hashlib.sha256(raw.encode()).hexdigest() == value
    assert digest == block["snapshot"]


def test_subset_recounts_without_changing_original(archive):
    db, block, release = archive
    _split(db, block, release)
    sample = stats_benchmark._sample(block, 2)
    assert "snapshot" not in sample
    assert sample["row_shards"] == block["row_shards"][::2]
    assert sample["counts"]["match_stats"] == 2
    assert block["snapshot"]["counts"]["match_stats"] == block["counts"]["match_stats"] == 3
    with pytest.raises(ValueError, match="正整数"):
        stats_benchmark._sample(block, 0)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux process tree")
def test_benchmark_real_copy_and_hash_only_publish(archive, tmp_path):
    database, block, release = archive
    manifest = tmp_path / ROWS_MANIFEST
    before = sha256(database), sha256(manifest)
    out = tmp_path / "result"
    report = stats_benchmark.benchmark(database, manifest, release.root, out, every=1)
    assert report["snapshot"] == block["snapshot"]
    assert not report["changed_fields"] and report["shards"] == report["reused"] == 1
    assert json.loads((out / "manifest.json").read_bytes()) == block
    for name in ("publish", "restore"):
        assert report[name]["seconds"] > 0 and report[name]["peak_bytes"] > 0
        assert report[name]["temp_bytes"] >= 0
    (shard,) = block["row_shards"]
    assert sha256(out / "assets" / shard["name"]) == shard["sha256"]
    assert before == (sha256(database), sha256(manifest))


def test_compact_and_legacy_lines_check_the_entire_header(archive):
    _, block, release = archive
    line = _raw_rows(block["row_shards"][0], release)[0].decode()
    entry = json.loads(line)
    expected = entry["table"], entry["row"]
    assert stats_rows._decode_row(line) == expected
    assert stats_rows._decode_row(json.dumps(entry, sort_keys=True)) == expected
    with pytest.raises(ValueError, match="字段"):
        stats_rows._decode_row(json.dumps(dict(entry, columns=entry["columns"][::-1])))
    with pytest.raises(ValueError, match="字段"):
        stats_rows._decode_row(line[:-2] + ',"columns":[]}')
    with pytest.raises(json.JSONDecodeError):
        stats_rows._decode_row(line + "ignored")
