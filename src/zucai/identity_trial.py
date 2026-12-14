"""Check archived technical rows against a proposed identity change before export."""

import csv
import json
import logging
import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from zucai.stats_archive import check_stats, write_rows_manifest
from zucai.stats_audit import audit_files
from zucai.stats_failures import SCOPED_AUDIT
from zucai.stats_release import ReleaseStore
from zucai.stats_rows import restore_rows

LOG = logging.getLogger(__name__)
REJECTED = "并队以后技术数据存档恢复不了，本次没有生效"


def _summary(text):
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(path).open("a", encoding="utf-8") as output:
            output.write(f"\n### 并队发布前试恢复\n\n{text}\n")


def _rejection(details, error):
    lines = [REJECTED + "。", f"失败类型为 `{type(error).__name__}`。"]
    if counts := details.get("team_rows"):
        lines.extend(
            [
                f"\n共 {sum(counts.values())} 条技术行的球队无法对上。\n",
                "| 分片 | 旧球队行号 | 当前球队行号 | 技术行数 |",
                "| --- | ---: | ---: | ---: |",
            ]
        )
        for (tag, name, old, current), number in sorted(counts.items()):
            lines.append(f"| `{tag}/{name}` | {old} | {current} | {number} |")
    elif asset := details.get("asset"):
        lines.append(f"分片 `{asset[0]}/{asset[1]}` 校验失败，未能核实球队行号及行数。")
    else:
        lines.append("无法定位到球队行号；分片及行数未核实。")
    return "\n".join(lines)


def _technical_audit(database, run_id, counts):
    """Record observed shard counts without rewriting the trial's authority."""
    from zucai.sources.apif_reconcile import write_audit
    from zucai.stats_people_identity import ORDINARY_AUDIT

    if not counts or not run_id:
        return
    path = database.parent / ORDINARY_AUDIT
    updated = []
    ordinary = set()
    for filename in (path, database.parent / SCOPED_AUDIT):
        if not filename.exists():
            continue
        with filename.open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                key = row["league"], row["team_id"], row["provisional_team_row_id"]
                if row["reason"] in {"merged", "merged_and_linked"}:
                    ordinary.add(key[:2])
                elif row["reason"] != "scoped_identity_merged" or key[:2] in ordinary:
                    continue
                if row["run_id"] != run_id or key not in counts:
                    continue
                evidence = json.loads(row["alias_source"])
                evidence.setdefault("technical_rows", {}).update(counts[key])
                updated.append(
                    dict(row, alias_source=json.dumps(evidence, ensure_ascii=False, sort_keys=True))
                )
    if updated:
        write_audit(path, updated)


def verify_merge_restore(database, block, run_id=None):
    """Use the original shard manifest and this operation's staged team audit."""
    if block is None:
        _summary("归档未包含技术数据，发布前检查通过。")
        return
    database = Path(database).resolve()
    diagnostics = {}
    try:
        with TemporaryDirectory(prefix="identity-trial-", dir=database.parent.parent) as temp:
            scratch = Path(temp) / database.name
            with (
                closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as source,
                closing(sqlite3.connect(scratch)) as copy,
            ):
                source.backup(copy)
                if block["version"] == 1:
                    check_stats(copy)
                    if copy.execute("PRAGMA foreign_key_check").fetchone():
                        raise ValueError("内联技术数据外键校验失败")
            if block["version"] != 1:
                for key in (
                    SCOPED_AUDIT,
                    "state/audit/injuries_ingest_audit.csv",
                    *(
                        path.relative_to(database.parent).as_posix()
                        for path in audit_files(
                            database.parent / "state/audit/stats_ingest_audit.csv"
                        )
                    ),
                    *(asset["relative_path"] for asset in block.get("injury_receipts", [])),
                ):
                    path = database.parent / key
                    if path.is_symlink():
                        raise ValueError("试恢复的审计或回执不接受符号链接")
                    if path.is_file():
                        target = scratch.parent / key
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(path, target)
                write_rows_manifest(scratch, block)
                assets = block["row_shards"] or block.get("injury_receipts")
                restore_rows(
                    scratch,
                    release=ReleaseStore() if assets else None,
                    shard_cache=Path(temp) / "history-shards",
                    diagnostics=diagnostics,
                )
                _technical_audit(database, run_id, diagnostics.get("merged_technical"))
    except Exception as exc:
        message = _rejection(diagnostics, exc)
        _summary(message)
        LOG.error("%s", message)
        raise ValueError(REJECTED) from None
    count = len(block.get("row_shards", []))
    rows = sum(number for table, number in block["counts"].items() if table != "apif_fixture_index")
    message = f"试恢复通过。已核对 {count} 个技术分片、{rows} 条技术行，可以发布。"
    _summary(message)
    LOG.info("%s", message)
