"""Offline restore and re-publication on private copies of a frozen SQLite database."""

import argparse
import json
import logging
import multiprocessing
import os
import shutil
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from zucai.run_resources import _existing_processes, _peak, _tree
from zucai.stats_archive import INDEX_FILE, ROW_TABLES, row_snapshot, validate_stats_manifest
from zucai.stats_audit import AUDIT_FILE, audit_files
from zucai.stats_failures import SCOPED_AUDIT
from zucai.stats_release import descriptor, sha256
from zucai.stats_rows import publish_rows, restore_rows


class _LocalAssets:
    def __init__(self, assets):
        self.assets = assets

    def download(self, tag, name, destination):
        path = self.assets / tag / name
        return shutil.copyfile(path if path.is_file() else self.assets / name, destination)

    def upload(self, tag, path):
        return descriptor(tag, path)


def _sample(block, every):
    validate_stats_manifest({"technical_data": block, "files": {INDEX_FILE: ""}})
    if every < 1:
        raise ValueError("抽样步长必须为正整数")
    if every == 1:
        return block
    shards = block["row_shards"][::every]
    sample = dict(block, row_shards=shards, counts=block["counts"].copy())
    sample.pop("snapshot", None)
    for table in sample["counts"].keys() & set(ROW_TABLES):
        sample["counts"][table] = sum(s["counts"][table] for s in shards)
    return sample


def _write(path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )


def _worker(stage, root, assets, out):
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    database = root / "data.db"
    sample = out / "sample.json"
    previous = json.loads(sample.read_bytes())
    local = _LocalAssets(assets)
    checksum = previous.get("checksum_asset") or {}
    run_id = checksum.get("name", "benchmark").removeprefix("SHA256SUMS-")
    started = time.monotonic()
    if stage == "restore":
        restore_rows(database, sample, release=local)
    else:
        published = publish_rows(
            database,
            out / "assets",
            release=local,
            previous=previous,
            tag=checksum.get("tag", "stats-raw-200001"),
            run_id=run_id,
        )
    duration = time.monotonic() - started
    _write(out / (stage + ".json"), {"seconds": round(duration, 3), "peak_bytes": _peak()})
    if stage == "publish":
        _write(out / "manifest.json", published)


def _temp_bytes(root):
    # Count the working files, including SQLite journals and uninstalled receipts.
    # The staging file becomes the output database by atomic rename.
    total = 0
    for directory, _, names in os.walk(root):
        for name in names:
            if name == "rows.db":
                continue
            try:
                total += os.stat(os.path.join(directory, name)).st_size
            except FileNotFoundError:
                pass
    return total


def _measure(stage, root, assets, out):
    existing = _existing_processes()
    rss = disk = 0
    scratch = root if stage == "restore" else out / "assets"
    worker = multiprocessing.get_context("spawn").Process(
        target=_worker, args=(stage, root, assets, out)
    )
    worker.start()
    try:
        while worker.is_alive():
            rss = max(rss, sum(_tree(worker.pid, existing).values()))
            for path in scratch.glob(f"stats-{stage}-*"):
                disk = max(disk, _temp_bytes(path))
            worker.join(timeout=0.1)
        if worker.exitcode:
            raise RuntimeError(f"{stage} 失败，退出码 {worker.exitcode}")
    finally:
        if worker.is_alive():
            worker.terminate()
        worker.join()
        worker.close()
    record = json.loads((out / (stage + ".json")).read_bytes())
    record["peak_bytes"] = max(rss, record["peak_bytes"])
    record["temp_bytes"] = disk
    _write(out / (stage + ".json"), record)
    logging.info("%s %s", stage, record)
    return record


def benchmark(database, manifest, assets, out, *, every=10, copy_dir=None):
    if sys.platform != "linux":
        raise RuntimeError("进程树内存测量需要 Linux /proc")
    document = json.loads(manifest.read_bytes())
    block = _sample(document.get("technical_data", document), every)
    out.mkdir(parents=True, exist_ok=False)
    _write(out / "sample.json", block)
    state = manifest.parent.parent if manifest.parent.name == "state" else manifest.parent
    if not (state / "state/audit").is_dir():
        state = database.parent
    with TemporaryDirectory(dir=out) as work, TemporaryDirectory(dir=copy_dir or out) as duplicate:
        root, copy = Path(work), Path(duplicate)
        if Path(str(database) + "-wal").exists():
            raise ValueError("请提供已关闭的静态底库")
        shutil.copyfile(database, root / "data.db")
        audit = state / AUDIT_FILE
        for path in (
            *audit_files(audit),
            state / "state/audit/injuries_ingest_audit.csv",
            state / SCOPED_AUDIT,
        ):
            if path.is_file():
                target = root / path.relative_to(state)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
        report = {
            "database_sha256": sha256(root / "data.db"),
            "manifest_sha256": sha256(manifest),
            "every": every,
            "shards": len(block["row_shards"]),
        }
        report["restore"] = _measure("restore", root, assets, out)
        with closing(
            sqlite3.connect((root / "data.db").resolve().as_uri() + "?mode=ro", uri=True)
        ) as db:
            report["snapshot"] = row_snapshot(db)
            report["index_rows"] = db.execute("SELECT COUNT(*) FROM apif_fixture_index").fetchone()[
                0
            ]
        report["database_bytes"] = (root / "data.db").stat().st_size
        shutil.copytree(root, copy, dirs_exist_ok=True)
        shutil.rmtree(root)
        report["publish"] = _measure("publish", copy, assets, out)
    published = json.loads((out / "manifest.json").read_bytes())
    old = {(s["tag"], s["name"]): s for s in block["row_shards"]}
    report["reused"] = 0
    for shard in published["row_shards"]:
        tag, name = shard["tag"], shard["name"]
        target = out / "assets" / name
        if old.get((tag, name)) == shard:
            report["reused"] += 1
        if not target.exists():
            _LocalAssets(assets).download(tag, name, target)
        if (
            descriptor(tag, target)["sha256"] != shard["sha256"]
            or target.stat().st_size != shard["size"]
        ):
            raise ValueError("输出附件与存档清单不符")
    if published["snapshot"] != report["snapshot"]:
        raise ValueError("存档与还原库行快照不同")
    report["changed_fields"] = sorted(
        k for k in block.keys() | published.keys() if block.get(k) != published.get(k)
    )
    _write(out / "report.json", report)
    return report


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "manifest", "assets", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--every", type=int, default=10)
    parser.add_argument("--copy-dir", type=Path)
    sys.stdout.write(
        json.dumps(benchmark(**vars(parser.parse_args())), ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
