"""Prepare a private trial database using the reviewed app and the project's data checkout."""

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from zucai.cloud_feeds import digest, restore_feeds
from zucai.forecast_archive import LATEST, MANIFEST, _path
from zucai.injuries_storage import (
    AUDIT_NAME,
    RECEIPT_VERSION,
    read_capture_receipt,
    verify_capture_row,
)
from zucai.predict.base import utc
from zucai.report.batch import _models
from zucai.stats_archive import check_stats
from zucai.stats_release import ReleaseStore, validate_name, validate_tag
from zucai.stats_rows import _apply, _download_shards
from zucai.stats_storage import read_audit

# #282 used these frozen artifacts. Never unpickle a model chosen by a dispatch input.
MODEL_SNAPSHOT = "ed765b92a580a229f304df7d9eba2c7993136da3"


def checked_fixture(database, match_id):
    from zucai.prematch.command import _eligible

    with sqlite3.connect(database) as db:
        db.row_factory = sqlite3.Row
        row = db.execute(
            """SELECT m.match_id, m.source, m.league, m.status, m.kickoff_utc,
                      h.name AS home, a.name AS away
                 FROM matches m JOIN teams h ON h.id = m.home_team_id
                                JOIN teams a ON a.id = m.away_team_id
                WHERE m.match_id = ?""",
            (match_id,),
        ).fetchone()
    match = dict(row) if row else None
    reason = _eligible(match, datetime.now(UTC), False, {})
    if reason:
        raise ValueError(f"该场不能进行赛前实测（{match_id}）：{reason}")
    return match


def frozen_model(archive, match, *, work=None):
    def frozen_bytes(name):
        return subprocess.check_output(["git", "-C", archive, "show", f"{MODEL_SNAPSHOT}:{name}"])

    entry = json.loads(frozen_bytes(LATEST))["models"].get(match["league"])
    if not entry or entry["status"] != "trained":
        raise ValueError("审查过的数据快照没有该联赛的冻结模型")
    manifest = json.loads(frozen_bytes(MANIFEST))
    model_name = entry["model_path"]
    run_id = model_name.split("/")[1]
    if manifest["runs"][run_id]["leagues"][match["league"]] != entry:
        raise ValueError("冻结模型与该次训练归档不符")
    if manifest["files"][model_name] != entry["sha256"]:
        raise ValueError("冻结模型哈希与训练记录不符")
    model = _path(archive, model_name)
    model_bytes = None
    for name in (model_name, entry["training_json_path"]):
        path = _path(archive, name)
        if path.exists():
            checked = digest(path)
        else:
            original = frozen_bytes(name)
            checked = hashlib.sha256(original).hexdigest()
            if name == model_name:
                model_bytes = original
        if checked != manifest["files"][name]:
            raise ValueError(f"冻结文件哈希不符：{name}")
    if model_bytes is not None:
        if work is None or work.resolve().is_relative_to(archive.resolve()):
            raise ValueError("恢复冻结模型需要位于数据归档之外的试跑目录")
        model = _path(work, model_name)
        model.parent.mkdir(parents=True, exist_ok=True)
        with model.open("xb") as output:
            output.write(model_bytes)
    registry = _models([model], utc(datetime.now(UTC)), sfc_only=True)
    selected = registry.get((match["source"], match["league"]))
    if selected is None or selected[2]:
        raise ValueError("冻结模型不能预测该来源、联赛或时间的比赛")
    return model, entry["sha256"]


class TrialReleaseReader(ReleaseStore):
    def download(self, tag, name, dest):
        if self.token:
            return super().download(tag, name, dest)
        # A local run against this public repository needs no anonymous API listing quota.
        validate_tag(tag)
        validate_name(name)
        url = f"https://github.com/{self.repository}/releases/download/{tag}/{name}"
        with self.session.get(url, stream=True, timeout=(10, 60)) as response:
            response.raise_for_status()
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("wb") as output:
                for block in response.iter_content(1024 * 1024):
                    output.write(block)
        return dest


def restore_league(database, block, league):
    # restore_feeds checks the full archive, but v2/v3 keeps indexed stats rows in Releases.
    if not block or block["version"] == 1:
        return {"storage": "inline" if block else "no_technical_archive"}
    release = TrialReleaseReader()
    shards = [item for item in block["row_shards"] if item["league"] == league]
    with TemporaryDirectory(dir=database.parent) as tmp:
        prepared = _download_shards({"row_shards": shards}, Path(tmp), release)
        with sqlite3.connect(database) as db:
            db.execute("PRAGMA foreign_keys=ON")
            inserted = _apply(db, prepared, database)
            check_stats(db)
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("目标联赛技术记录外键无效")

    assets = {a["relative_path"]: a for a in block.get("injury_receipts", [])}
    receipts = set()
    for row in read_audit(database.parent / "state/audit" / AUDIT_NAME):
        if row["league"] != league:
            continue
        detail = json.loads(row["detail"])
        if not isinstance(detail, dict) or detail.get("receipt_version") != RECEIPT_VERSION:
            continue
        name = detail["receipt_path"]
        asset = assets[name]
        if name not in receipts:
            release.download(asset["tag"], asset["name"], _path(database.parent, name))
            receipts.add(name)
        verify_capture_row(row, read_capture_receipt(database.parent, detail))
    return {
        "storage": "release",
        "shards": len(shards),
        "rows": inserted,
        "receipts": len(receipts),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--match-id", required=True)
    args = parser.parse_args()
    archive, work = args.archive.resolve(strict=True), args.work.resolve()
    if work.is_relative_to(archive):
        raise ValueError("试跑目录须位于数据归档之外")
    work.mkdir(mode=0o700, parents=True, exist_ok=False)
    database = work / "facts.db"
    meta = restore_feeds(archive, database)
    match = checked_fixture(database, args.match_id)
    model, checksum = frozen_model(archive, match, work=work)
    stats = restore_league(database, meta.get("technical_data"), match["league"])
    checked_fixture(database, args.match_id)
    database.chmod(0o444)
    record = {
        "match": match,
        "data_commit": subprocess.check_output(
            ["git", "-C", archive, "rev-parse", "HEAD"], text=True
        ).strip(),
        "archive_created_utc": meta.get("created_utc"),
        "database_sha256": digest(database),
        "model_snapshot": MODEL_SNAPSHOT,
        "model_path": model.relative_to(
            archive if model.is_relative_to(archive) else work
        ).as_posix(),
        "model_sha256": checksum,
        "technical_data": stats,
    }
    (work / "preparation.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(record, ensure_ascii=False), flush=True)
    paths = {"archive": archive, "work": work, "database": database, "model": model}
    if os.environ.get("GITHUB_OUTPUT"):
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
            for key, path in paths.items():
                print(f"{key}={path}", file=output)


if __name__ == "__main__":
    main()
