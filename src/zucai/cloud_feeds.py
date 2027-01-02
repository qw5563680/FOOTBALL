"""Persist four football feeds as portable, versioned tables in the data branch."""

import argparse
import csv
import hashlib
import html
import json
import logging
import os
import re
import shutil
import sqlite3
import sys
import time
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory

from requests import RequestException

from zucai.api_missed_dates import MISSED_DATES_FILE, read_missed_dates
from zucai.cross_day_decisions import RECEIPT_FILE, read_receipts
from zucai.db import get_engine, init_db
from zucai.fd_collection import FD_COLLECTION_FILE, read_fd_success
from zucai.fd_stats_archive import export_fd_links, restore_fd_links, validate_fd_links_manifest
from zucai.fd_stats_links import FD_LINK_FILE
from zucai.kickoff_moves import MOVE_FILE, export_moves, restore_moves, validate_moves_manifest
from zucai.referee_backfill import SOURCES as REFEREE_SOURCES
from zucai.referee_backfill import backfill_referees
from zucai.referees import FILES as REFEREE_FILES
from zucai.result_source_identity import (
    RESULT_IDENTITY_FILE,
    export_result_identities,
    restore_result_identities,
    validate_result_identities_manifest,
)
from zucai.result_source_links import (
    RESULT_LINK_FILE,
    export_result_links,
    restore_result_links,
    validate_result_links_manifest,
)
from zucai.round_archive import (
    ROUND_FILE,
    SHOOTOUT_FILE,
    SHOOTOUTS,
    export_rounds,
    restore_rounds,
    validate_round_manifest,
)
from zucai.round_backfill import backfill_rounds
from zucai.sfc_state import export_sfc_state, restore_sfc_state
from zucai.shootout_backfill import backfill_shootouts
from zucai.shootout_sources import PACKAGES as SHOOTOUT_PACKAGES
from zucai.shootout_sources import PENDING as SHOOTOUT_PENDING
from zucai.shootout_sources import SCAN as SHOOTOUT_SCAN
from zucai.sources.results import ResultRowsRejected, fetch_results
from zucai.sources.sporttery import BEIJING, fetch_schedule
from zucai.sources.sporttery_aliases import FULL_NAMES, JC_OTHER_NAME_USES
from zucai.stats_archive import (
    INDEX_FILE,
    ROWS_MANIFEST,
    STATS_FILES,
    check_stats,
    export_stats,
    restore_stats,
    validate_stats_manifest,
    write_rows_manifest,
)
from zucai.stats_audit import AUDIT_FILE as TECHNICAL_AUDIT
from zucai.stats_audit import audit_files, is_audit_file
from zucai.stats_cursor import CURSOR_FILE, cursor_files, is_cursor_file, load_cursor
from zucai.stats_people_rows import PEOPLE_MANIFEST, read_people_manifest, verify_people_export

LOG = logging.getLogger(__name__)

# Roll back by disabling export alone. Keep readers until an entire run has
# published an archive without the optional file. Never revert T215-1 wholesale.
EXPORT_SHOOTOUTS = True

TABLES = {
    "teams": ("id", "name", "aliases"),
    "matches": (
        "match_id",
        "source",
        "league",
        "home_team_id",
        "away_team_id",
        "kickoff_utc",
        "jc_num",
        "status",
        "result_checked_utc",
        "result_provider",
        "counterpart_id",
    ),
    "results": (
        "match_id",
        "home_goals",
        "away_goals",
        "ht_home_goals",
        "ht_away_goals",
        "available_utc",
        "available_source",
    ),
    "odds": ("id", "match_id", "pool", "line", "selection", "price", "snapshot_utc"),
    "closing_odds": ("match_id", "bookmaker", "pool", "h", "d", "a", "basis"),
}
MANIFEST = "feed_manifest.json"
TEAM_ID_HIGH = "team_id_high"
TEAM_ID_FLOOR = 10_000  # Where an archive without the key starts: far above any number used so far.
BACKFILL_COLLECTIONS = {source: f"{source}_backfill" for source in ("apif", "fdorg", "fd")}
MANUAL_COLLECTIONS = {"apif_scoped", "canonical_apply", "identity_evidence"}
# T68 第八节第 10 项的体积限制：单个赛事单次运行进数据分支的内容不超过 1 MB。
EVIDENCE_LEAGUE_LIMIT = 1_000_000
EVIDENCE_DOCUMENT_LIMIT = 64_000
CANONICAL_APPROVALS_PATH = (
    Path(__file__).resolve().parents[2] / "data/identity_reviews/t68-canonical-approvals.json"
)
BACKFILL_OPERATIONS = {"backfill", "catalogue-backfill"}
MONTH = r"[0-9]{4}-(?:0[1-9]|1[0-2])"
CANDIDATE_REVIEW_DIR = "state/audit/jc_candidate_reviews"
CANDIDATE_REVIEW_RUN_ID = r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}"
CANDIDATE_REVIEW_FILE = (
    rf"{CANDIDATE_REVIEW_DIR}/{CANDIDATE_REVIEW_RUN_ID}/"
    r"(?:plan|identity_inventory|review|operation)\.json"
)
CATALOGUE_RUN_ID = r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}"
CATALOGUE_DATE = rf"{MONTH}-(?:0[1-9]|[12][0-9]|3[01])"
CATALOGUE_FILE = (
    rf"state/catalogue/(?:(?:latest|backfill-checkpoint)\.json|{CATALOGUE_RUN_ID}/(?:"
    r"(?:apif(?:-raw|-meta)?|fdorg(?:-raw|-meta)?|fd|jc(?:-leagues|-kickoff-plan|-kickoffs)?|summary|backfill)\.json|"
    r"season-pages/(?:manifest|summary|teams)\.json|"
    r"apif-team-countries/(?:index\.json|(?:3|848)\.json(?:\.meta\.json)?)|"
    r"jc-heads/(?:[1-9][0-9]*|conflicts/[1-9][0-9]*-[0-9a-f]{64})\.json(?:\.meta\.json)?|"
    r"jc-schedules/[0-9a-f]{64}\.json(?:\.meta\.json)?|"
    r"jc-db-(?:aliases\.json|(?:matches|teams)\.jsonl|manifests/[0-9a-f]{64}\.json)|"
    rf"jc/{MONTH}/{CATALOGUE_DATE}-p[1-9][0-9]*\.json(?:\.meta\.json)?|"
    rf"backfill/(?:api-football|football-data-org|football-data-co-uk)/{CATALOGUE_DATE}/"
    r"[A-Za-z0-9_][A-Za-z0-9_.-]*_[0-9]{12}Z_[0-9a-f]{32}\.(?:json|csv|txt)(?:\.meta\.json)?)|"
    rf"supplement/(?:summary\.json|(?:jc|superseded/{CATALOGUE_RUN_ID}/jc)/{MONTH}/{CATALOGUE_DATE}-p[1-9][0-9]*\.json(?:\.meta\.json)?))"
)
STATE_FILE = (
    r"state/(?:(?:api_football_quota|nations_league|fd_collection|t68_cross_day_receipts|jc_fixture_backup)\.json|"
    r"stats_(?:rows_manifest|people_rows_manifest|coverage|backfill_cursor)\.json|"
    rf"half_statistics/(?:{MONTH}\.jsonl|packages\.json)|"
    rf"audit/jc_(?:catalog|skipped)/{MONTH}\.csv|"
    r"audit/(?:jc|fd|fdorg|apif|sfc|stats|injuries)_[a-z_]+\.csv|"
    r"audit/standings_probe\.json|"
    r"audit/archive_originals_repairs\.csv|"
    r"alias_candidates/(?:fdorg|apif|jc)\.json|publication/(?:forecast|sfc)_history\.json)"
    rf"|{CANDIDATE_REVIEW_FILE}|{CATALOGUE_FILE}|{re.escape(MISSED_DATES_FILE)}|{re.escape(JC_OTHER_NAME_USES)}"
)
VIEW = """
WITH triples AS (
 SELECT o.match_id,o.snapshot_utc,MAX(CASE WHEN selection='h' THEN price END) AS h,
   MAX(CASE WHEN selection='d' THEN price END) AS d,MAX(CASE WHEN selection='a' THEN price END) AS a
 FROM odds o JOIN matches m ON m.match_id=o.match_id
 WHERE o.pool='had' AND o.line=0 AND o.selection IN ('h','d','a') AND o.snapshot_utc<m.kickoff_utc
 GROUP BY o.match_id,o.snapshot_utc HAVING COUNT(DISTINCT o.selection)=3
), ranked AS (
 SELECT *,ROW_NUMBER() OVER (PARTITION BY match_id ORDER BY snapshot_utc DESC) AS n FROM triples
)
SELECT m.match_id,m.jc_num,m.league,m.kickoff_utc,
 datetime(m.kickoff_utc,'+8 hours') AS kickoff_beijing,m.source,
 h.name AS home,a.name AS away,m.status,r.home_goals,r.away_goals,r.ht_home_goals,r.ht_away_goals,
 r.available_utc,r.available_source,m.result_provider,
 q.h AS had_home,q.d AS had_draw,q.a AS had_away,q.snapshot_utc AS had_snapshot_utc
FROM matches m JOIN teams h ON h.id=m.home_team_id JOIN teams a ON a.id=m.away_team_id
LEFT JOIN results r ON m.match_id=r.match_id LEFT JOIN ranked q ON m.match_id=q.match_id AND q.n=1
ORDER BY m.kickoff_utc,m.match_id
"""


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _technical_state_key(key):
    audit_prefix = TECHNICAL_AUDIT.removesuffix(".csv") + "/"
    return is_cursor_file(key) or (
        (key == TECHNICAL_AUDIT or (key.startswith(audit_prefix) and key.count("/") == 3))
        and is_audit_file(key)
    )


def _technical_state_files(root):
    if (root / "state/audit").is_symlink():
        raise ValueError("技术审计目录不允许符号链接")
    audit = audit_files(root / TECHNICAL_AUDIT)
    cursor = cursor_files(root / CURSOR_FILE)
    if cursor and cursor[0] != root / CURSOR_FILE:
        load_cursor(root / CURSOR_FILE)
    return {path.relative_to(root).as_posix(): path for path in (*audit, *cursor)}


def _previous_technical_state(root):
    """Find stale working state even if the destination has an interrupted copy."""
    if (root / "state/audit").is_symlink():
        raise ValueError("技术审计目录不允许符号链接")
    files = {}
    for key in (TECHNICAL_AUDIT, CURSOR_FILE):
        legacy = root / key
        folder = legacy.with_suffix("")
        if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            raise ValueError("技术状态分片目录无效")
        for path in (legacy, *folder.glob("*")):
            name = path.relative_to(root).as_posix()
            if not _technical_state_key(name):
                raise ValueError(f"未知技术状态文件 {name}")
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise ValueError(f"技术状态文件无效 {name}")
            if path.exists():
                files[name] = path
    return files


def _remove_empty_technical_folders(root):
    for key in (TECHNICAL_AUDIT, CURSOR_FILE):
        folder = (root / key).with_suffix("")
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()


def _candidate_review_files(root: Path) -> list[Path]:
    """Find only owned review evidence, rejecting symlinks before any state changes."""
    folder = root
    for part in CANDIDATE_REVIEW_DIR.split("/"):
        folder /= part
        if folder.is_symlink():
            raise ValueError("竞彩候选核验审计不允许符号链接")
        if not folder.exists():
            return []
        if not folder.is_dir():
            raise ValueError("竞彩候选核验审计目录无效")
    files = []
    for run in sorted(folder.iterdir()):
        if not re.fullmatch(CANDIDATE_REVIEW_RUN_ID, run.name):
            continue
        if run.is_symlink():
            raise ValueError("竞彩候选核验审计不允许符号链接")
        if not run.is_dir():
            raise ValueError("竞彩候选核验审计目录无效")
        for path in sorted(run.iterdir()):
            if not re.fullmatch(CANDIDATE_REVIEW_FILE, path.relative_to(root).as_posix()):
                continue
            if path.is_symlink():
                raise ValueError("竞彩候选核验审计不允许符号链接")
            if not path.is_file():
                raise ValueError("竞彩候选核验审计文件无效")
            files.append(path)
    return files


def _catalogue_files(root: Path) -> list[Path]:
    """Reject symlinks and list all owned state, including unexported runtime aliases."""
    folder = root
    for part in ("state", "catalogue"):
        folder /= part
        if folder.is_symlink():
            raise ValueError("赛事目录不允许符号链接")
        if not folder.exists():
            return []
        if not folder.is_dir():
            raise ValueError("赛事目录路径无效")
    files = []
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            raise ValueError("赛事目录不允许符号链接")
        if path.is_file():
            files.append(path)
        elif re.fullmatch(CATALOGUE_FILE, path.relative_to(root).as_posix()):
            raise ValueError("赛事目录证据文件无效")
    return files


def dump_rows(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as output:
        for row in rows:
            output.write(json.dumps(list(row), ensure_ascii=False, separators=(",", ":")) + "\n")


def source_inventory(db: sqlite3.Connection) -> dict:
    """Hash ordered canonical rows, attributing shared closing prices to their match owner."""
    inventory = {}
    sources = {"jc", "fd", "fdorg", "apif"}
    sources.update(row[0] for row in db.execute("SELECT DISTINCT source FROM matches"))
    for source in sorted(sources):
        counts, hashes = {}, {}
        for table, cols in TABLES.items():
            if table == "teams":  # Shared identities are covered by the file-level hash.
                continue
            names = ",".join(f"t.{c}" for c in cols)
            join = "" if table == "matches" else " JOIN matches m USING(match_id)"
            owner = "t" if table == "matches" else "m"
            rows = db.execute(
                f"SELECT {names} FROM {table} t{join} WHERE {owner}.source=? ORDER BY {names}",
                (source,),
            )
            count, sha = 0, hashlib.sha256()
            for row in rows:
                sha.update(
                    (
                        json.dumps(list(row), ensure_ascii=False, separators=(",", ":")) + "\n"
                    ).encode()
                )
                count += 1
            counts[table], hashes[table] = count, sha.hexdigest()
        inventory[source] = {"counts": counts, "sha256": hashes}
    return inventory


def check_db(db: sqlite3.Connection) -> None:
    if (
        db.execute("PRAGMA quick_check").fetchone() != ("ok",)
        or db.execute("PRAGMA foreign_key_check").fetchone()
    ):
        raise ValueError("数据库结构或外键校验失败")
    if db.execute("""SELECT 1 FROM matches m LEFT JOIN results r USING(match_id)
                  WHERE (m.status='finished') <> (r.match_id IS NOT NULL) LIMIT 1""").fetchone():
        raise ValueError("完赛状态与比分表不一致")
    from zucai.sources.fd_apif_counterpart import validate_apif_fd_links

    validate_apif_fd_links(db)
    check_stats(db, rows=False)


def pending_results(source: Path) -> list[dict[str, str]]:
    """Keep a rejection pending until a strictly later, accepted same-source observation."""
    audit = source.parent / "rejected_results.csv"
    if not audit.is_file():
        return []
    latest = {}
    with audit.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != ["date", "match_id", "observed_utc", "reason"]:
            raise ValueError("拒绝清单字段不完整")
        for row in reader:
            key = (date.fromisoformat(row["date"]), row["match_id"])
            observed = datetime.fromisoformat(row["observed_utc"])
            if observed.tzinfo is None:
                raise ValueError("拒绝记录缺少采集时区")
            if key not in latest or observed > latest[key][0]:
                latest[key] = (observed, row)
    pending = []
    with closing(sqlite3.connect(source)) as db:
        for (_, match_id), (observed, row) in sorted(latest.items()):
            accepted = db.execute(
                "SELECT status,result_provider,result_checked_utc FROM matches WHERE match_id=?",
                (match_id,),
            ).fetchone()
            if (
                accepted
                and accepted[0] in {"finished", "cancelled"}
                and accepted[1] == match_id.split(":")[0]
                and accepted[2]
                and datetime.fromisoformat(accepted[2]) > observed
            ):
                continue
            pending.append(row)
    return pending


def _legacy_backfill(source, record):
    return (
        source in BACKFILL_COLLECTIONS
        and record.get("operation") in BACKFILL_OPERATIONS
        and record.get("source") in (None, source)
    )


def separate_backfill_collection(collection):
    """Move only explicitly identified legacy history; never infer an old daily status."""
    separated = dict(collection)
    for source, key in BACKFILL_COLLECTIONS.items():
        record = separated.get(source, {})
        if not _legacy_backfill(source, record):
            continue
        del separated[source]
        if key in separated and separated[key] != record:
            # Preserve both records when an archive already contains the new namespace.
            suffix = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
            key = f"{key}_legacy_{suffix}"
        separated[key] = record
    return separated


def daily_collection(collection):
    """Read daily state without relabelling known history as a daily observation."""
    return {
        name: record
        for name, record in collection.items()
        if name not in MANUAL_COLLECTIONS
        and not _legacy_backfill(name, record)
        and not any(
            name == key or name.startswith(f"{key}_legacy_")
            for key in BACKFILL_COLLECTIONS.values()
        )
    }


def _team_id_high(db) -> int:
    """The largest team number ever handed out, including teams deleted since."""
    high = db.execute("SELECT max(id) FROM teams").fetchone()[0] or 0
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='sqlite_sequence'").fetchone():
        row = db.execute("SELECT seq FROM sqlite_sequence WHERE name='teams'").fetchone()
        high = max(high, row[0] if row else 0)
    return high


def _restore_team_id_high(db, meta) -> None:
    saved = meta.get(TEAM_ID_HIGH, TEAM_ID_FLOOR)
    if type(saved) is not int or not 0 <= saved <= 2**63 - 1:
        raise ValueError("清单 team_id_high 须为非负的 SQLite 整数")
    high = max(saved, _team_id_high(db))
    if not high:
        return
    if not db.execute("UPDATE sqlite_sequence SET seq=? WHERE name='teams'", (high,)).rowcount:
        db.execute("INSERT INTO sqlite_sequence(name,seq) VALUES('teams',?)", (high,))


def export_feeds(
    source: Path,
    archive: Path,
    through: date,
    run_id: str,
    *,
    collection=None,
    status_collection=None,
) -> dict:
    if not source.is_file():
        raise ValueError("采集数据库缺失")
    if (source.parent / FD_COLLECTION_FILE).exists():
        read_fd_success(source.parent / FD_COLLECTION_FILE, latest=datetime.now(UTC))
    read_missed_dates(source.parent)
    _candidate_review_files(source.parent)
    _candidate_review_files(archive)
    _catalogue_files(source.parent)
    _catalogue_files(archive)
    read_receipts(source.parent / RECEIPT_FILE)
    pending = pending_results(source)
    archive.mkdir(parents=True, exist_ok=True)
    if (archive / MANIFEST).is_file():
        known = archive_info(archive)["files"]
    else:
        if _previous_technical_state(archive):
            raise ValueError("已有技术状态缺少归档清单")
        known = {}
    previous = set(known)
    technical = _technical_state_files(source.parent)
    technical_hashes = {key: digest(path) for key, path in technical.items()}
    if any(is_audit_file(key) and key not in technical for key in previous):
        raise ValueError("本批导出缺少已存档的技术审计文件")
    if TECHNICAL_AUDIT in known and technical_hashes[TECHNICAL_AUDIT] != known[TECHNICAL_AUDIT]:
        raise ValueError("旧版技术审计原件不得改写")
    files = []
    totals = {}
    with sqlite3.connect(source) as db:
        db.execute("BEGIN")
        check_db(db)
        team_high = _team_id_high(db)
        for table, cols in TABLES.items():
            totals[table] = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            query = f"SELECT {','.join(cols)} FROM {table}"
            if table == "odds":
                rows = db.execute(query + " ORDER BY substr(snapshot_utc,1,7),id")
                for month, group in groupby(rows, key=lambda r: r[-1][:7]):
                    if not re.fullmatch(MONTH, month):
                        raise ValueError("无效的赔率月份")
                    key = f"state/odds/{month}.jsonl"
                    dump_rows(archive / key, group)
                    files.append(key)
            else:
                key = f"state/{table}.jsonl"
                dump_rows(archive / key, db.execute(query + f" ORDER BY {','.join(cols)}"))
                files.append(key)
        files.extend(export_sfc_state(db, archive))
        fd_links = export_fd_links(db, archive)
        if fd_links is not None:
            files.append(FD_LINK_FILE)
        rounds = export_rounds(db, archive)
        if rounds is not None:
            files.append(ROUND_FILE)
        shootouts = export_rounds(db, archive, SHOOTOUTS) if EXPORT_SHOOTOUTS else None
        if shootouts is not None:
            files.append(SHOOTOUT_FILE)
        moves = export_moves(db, archive)
        if moves is not None:
            files.append(MOVE_FILE)
        result_links = export_result_links(db, archive)
        if result_links is not None:
            files.append(RESULT_LINK_FILE)
        result_identities = export_result_identities(db, archive)
        if result_identities is not None:
            files.append(RESULT_IDENTITY_FILE)
        verify_people_export(db, source)
        technical_data = export_stats(db, archive, source)
        files.extend((INDEX_FILE, ROWS_MANIFEST))
        sources = source_inventory(db)
        data = db.execute(VIEW)
        for month, group in groupby(data, key=lambda r: r[3][:7]):
            if not re.fullmatch(MONTH, month):
                raise ValueError("无效的比赛月份")
            key = f"matches/{month}.csv"
            out = archive / key
            out.parent.mkdir(exist_ok=True)
            with out.open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f, lineterminator="\n")
                writer.writerow(c[0] for c in data.description)
                writer.writerows(group)
            files.append(key)
    for name in ("unmatched_teams.csv", "rejected_results.csv"):
        audit = source.parent / name
        if audit.is_file():
            key = f"state/{name}"
            (archive / key).write_bytes(audit.read_bytes())
            files.append(key)
            if name == "rejected_results.csv":
                destination = source.parent / "state/audit/jc_rejected_results.csv"
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(audit, destination)
            else:
                with audit.open(encoding="utf-8", newline="") as stream:
                    reader = csv.DictReader(stream)
                    records = list(reader)
                    for provider in ("jc", "fd", "fdorg", "apif"):
                        rows = [row for row in records if row.get("source") == provider]
                        if not rows:
                            continue
                        destination = source.parent / f"state/audit/{provider}_unmatched_teams.csv"
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        with destination.open("w", encoding="utf-8", newline="") as out:
                            writer = csv.DictWriter(out, fieldnames=reader.fieldnames)
                            writer.writeheader()
                            writer.writerows(rows)
    from zucai.publication_history import HISTORY_FILES, encode_history, read_history

    # A scoreboard/digest may have saved proof after this working DB was restored.
    # Preserve archive entries first; a stale exporter may only add unseen paths.
    for key in HISTORY_FILES:
        current, working = read_history(archive, key), read_history(source.parent, key)
        merged = {**working, **current}
        if merged or (archive / key).exists() or (source.parent / key).exists():
            target = archive / key
            target.parent.mkdir(parents=True, exist_ok=True)
            raw = encode_history(merged)
            if not target.exists() or target.read_bytes() != raw:
                from zucai.sources.base import _atomic_write

                _atomic_write(target, raw)
            files.append(key)
    state = source.parent / "state"
    for path in sorted(state.rglob("*")) if state.exists() else []:
        key = "state/" + path.relative_to(state).as_posix()
        if (
            path.is_file()
            and key not in (ROWS_MANIFEST, *HISTORY_FILES)
            and re.fullmatch(STATE_FILE, key)
            and not _technical_state_key(key)
        ):
            if path.is_symlink():
                raise ValueError("持久状态不允许符号链接")
            (archive / key).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, archive / key)
            files.append(key)
    for key, path in technical.items():
        if technical_hashes[key] != known.get(key):
            target = archive / key
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        files.append(key)
    # Only remove obsolete files owned and checked by the previous archive.
    for key in previous.difference(files):
        target = (archive / key).resolve()
        if not target.is_relative_to(archive.resolve()):
            raise ValueError("旧档路径超出归档目录")
        target.unlink()
    _remove_empty_technical_folders(archive)
    manifest = {
        "version": 2,
        "columns": {name: list(cols) for name, cols in TABLES.items()},
        "through_beijing": through.isoformat(),
        "run": run_id,
        "event_name": os.environ.get("GITHUB_EVENT_NAME") or "local",
        "operation": os.environ.get("ZUCAI_OPERATION") or None,
        "created_utc": datetime.now(UTC).isoformat(),
        "counts": totals,
        TEAM_ID_HIGH: team_high,
        "technical_data": technical_data,
        "sources": sources,
        "collection": collection or {},
        "collection_status": "partial"
        if pending
        or any(
            item.get("status") == "partial"
            for item in (
                (collection if status_collection is None else status_collection) or {}
            ).values()
        )
        else "complete",
        "pending_result_count": len(pending),
        "pending_result_dates": sorted({row["date"] for row in pending}),
        "files": {
            key: technical_hashes[key] if key in technical_hashes else digest(archive / key)
            for key in sorted(files)
        },
    }
    if fd_links is not None:
        manifest["fd_stats_links"] = fd_links
    if rounds is not None:
        manifest["match_rounds"] = rounds
    if shootouts is not None:
        manifest["match_shootouts"] = shootouts
    if moves is not None:
        manifest["match_kickoff_moves"] = moves
    if result_links is not None:
        manifest["result_source_links"] = result_links
    if result_identities is not None:
        manifest["result_source_identities"] = result_identities
    (archive / MANIFEST).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def archive_info(archive: Path) -> dict:
    meta = json.loads((archive / MANIFEST).read_text(encoding="utf-8"))
    if meta["version"] not in (1, 2):
        raise ValueError("不支持的云端归档版本")
    _candidate_review_files(archive)
    _catalogue_files(archive)
    for key, want in meta["files"].items():
        if (
            key
            not in STATS_FILES
            | {
                FD_LINK_FILE,
                ROUND_FILE,
                SHOOTOUT_FILE,
                RESULT_LINK_FILE,
                MOVE_FILE,
                RESULT_IDENTITY_FILE,
            }
            and not _technical_state_key(key)
            and not re.fullmatch(
                rf"state/(?:teams|matches|results|closing_odds)\.jsonl|state/(?:unmatched_teams|rejected_results)\.csv|state/odds/{MONTH}\.jsonl|matches/{MONTH}\.csv|state/sfc/[0-9]{{5}}\.json|{STATE_FILE}",
                key,
            )
        ):
            raise ValueError(f"未知归档文件 {key}")
        target = archive / key
        if (
            not target.resolve().is_relative_to(archive.resolve())
            or target.is_symlink()
            or not target.is_file()
            or digest(target) != want
        ):
            raise ValueError(f"云端数据校验失败 {key}")
    if _technical_state_files(archive).keys() != {
        key for key in meta["files"] if _technical_state_key(key)
    }:
        raise ValueError("技术审计或游标文件与归档清单不一致")
    for key in ("state/teams.jsonl", "state/matches.jsonl", "state/results.jsonl"):
        if key not in meta["files"]:
            raise ValueError(f"云端数据校验失败：缺少 {key}")
    if meta["version"] == 2 and "state/closing_odds.jsonl" not in meta["files"]:
        raise ValueError("云端数据校验失败：缺少 closing_odds")
    validate_stats_manifest(meta)
    if PEOPLE_MANIFEST in meta["files"]:
        read_people_manifest(archive)
    validate_fd_links_manifest(meta)
    if RECEIPT_FILE in meta["files"]:
        read_receipts(archive / RECEIPT_FILE)
    validate_round_manifest(meta)
    validate_round_manifest(meta, SHOOTOUTS)
    validate_moves_manifest(meta)
    validate_result_links_manifest(meta)
    validate_result_identities_manifest(meta)
    if "state/jc_fixture_backup.json" in meta["files"]:
        from zucai.jc_fixture_backup import read_state

        read_state(archive)

    if FD_COLLECTION_FILE in meta["files"]:
        read_fd_success(archive / FD_COLLECTION_FILE, latest=meta.get("created_utc"))
    if MISSED_DATES_FILE in meta["files"]:
        read_missed_dates(archive)
    return meta


def _archive_team_country_probe(archive, target, run_id):
    from zucai.cloud_team_country_probe import collect_team_country_probe, write_summary
    from zucai.sources.base import _atomic_write

    if not re.fullmatch(CATALOGUE_RUN_ID, run_id):
        raise ValueError("球队国家探测的运行编号无效")
    meta = archive_info(archive)
    prefix = f"state/catalogue/{run_id}/apif-team-countries"
    destination = archive / prefix
    if destination.exists():
        raise ValueError("球队国家探测档案已存在，须使用新运行编号")
    quota_key = "state/api_football_quota.json"
    previous_quota = None
    if quota_key in meta["files"]:
        previous_quota = (archive / quota_key).read_bytes()
        quota = target.parent / quota_key
        quota.parent.mkdir(parents=True, exist_ok=True)
        quota.write_bytes(previous_quota)

    report = collect_team_country_probe(target, run_id)
    evidence = {}
    for path in _catalogue_files(target.parent):
        key = path.relative_to(target.parent).as_posix()
        if key.startswith(prefix + "/") and re.fullmatch(CATALOGUE_FILE, key):
            evidence[key] = path.read_bytes()
    if (
        report["evidence_index"] != f"{prefix}/index.json"
        or report["evidence_index"] not in evidence
    ):
        raise ValueError("球队国家探测缺少归档索引")
    quota = target.parent / quota_key
    new_quota = quota.read_bytes() if quota.exists() else None
    versioned_files = dict(meta["files"])
    quota_written = False
    destination.mkdir(parents=True)
    try:
        for key, raw in evidence.items():
            _atomic_write(archive / key, raw)
            versioned_files[key] = hashlib.sha256(raw).hexdigest()
        if new_quota is not None and new_quota != previous_quota:
            _atomic_write(archive / quota_key, new_quota)
            quota_written = True
            versioned_files[quota_key] = hashlib.sha256(new_quota).hexdigest()
        meta["files"] = dict(sorted(versioned_files.items()))
        _atomic_write(
            archive / MANIFEST,
            (json.dumps(meta, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )
    except (OSError, ValueError):
        shutil.rmtree(destination)
        if quota_written and previous_quota is None:
            (archive / quota_key).unlink()
        elif quota_written:
            _atomic_write(archive / quota_key, previous_quota)
        raise
    write_summary(report)


def restore_feeds(archive: Path, dest: Path) -> dict:
    meta = archive_info(archive)
    previous_reviews = _candidate_review_files(dest.parent)
    previous_catalogues = _catalogue_files(dest.parent)
    previous_technical = _previous_technical_state(dest.parent)
    technical = {key: sha for key, sha in meta["files"].items() if _technical_state_key(key)}
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as temporary:
        staged = Path(temporary)
        for key, expected in technical.items():
            target = staged / key
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(archive / key, target)
            if digest(target) != expected:
                raise ValueError(f"还原技术状态校验失败 {key}")
        dbfile = staged / "feeds.db"
        engine = get_engine(dbfile)
        try:
            init_db(engine)
        finally:
            engine.dispose()
        with sqlite3.connect(dbfile) as db:
            db.execute("PRAGMA foreign_keys=ON")
            for table, cols in TABLES.items():
                if table == "closing_odds" and meta["version"] == 1 and table not in meta["counts"]:
                    continue
                legacy = tuple(c for c in cols if c != "counterpart_id")
                stored = tuple(meta.get("columns", {}).get(table, legacy))
                if stored not in (cols, legacy):
                    raise ValueError(f"{table} 字段清单校验失败")
                names = (
                    [k for k in sorted(meta["files"]) if k.startswith("state/odds/")]
                    if table == "odds"
                    else [f"state/{table}.jsonl"]
                )
                for key in names:
                    with (archive / key).open(encoding="utf-8") as f:
                        db.executemany(
                            f"INSERT INTO {table} ({','.join(stored)}) "
                            f"VALUES ({','.join('?' for _ in stored)})",
                            (json.loads(line) for line in f),
                        )
                count = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                if count != meta["counts"][table]:
                    raise ValueError(f"{table} 行数校验失败")
            _restore_team_id_high(db, meta)
            restore_sfc_state(db, archive, meta["files"])
            restore_rounds(db, archive, meta)
            restore_rounds(db, archive, meta, SHOOTOUTS)
            restore_moves(db, archive, meta)
            restore_result_links(db, archive, meta)
            restore_fd_links(db, archive, meta)
            restore_result_identities(db, archive, meta)
            restore_stats(db, archive, meta)
            check_db(db)
            if meta["version"] == 2 and source_inventory(db) != meta.get("sources"):
                raise ValueError("各来源行数或哈希校验失败")
        db.close()
        os.replace(dbfile, dest)
        block = meta.get("technical_data")
        if block and block.get("version") in (2, 3):
            write_rows_manifest(dest, block)
        else:
            (dest.parent / ROWS_MANIFEST).unlink(missing_ok=True)
        # Catalog evidence, technical receipts, cursor and coverage belong to this snapshot.
        # A reused destination must not retain evidence from a later run.
        for key in (
            ROUND_FILE,
            SHOOTOUT_FILE,
            "state/audit/apif_shootout_changes.csv",
            "state/audit/fdorg_shootout_changes.csv",
            "state/audit/apif_shootout_sources.csv",
            SHOOTOUT_PACKAGES,
            SHOOTOUT_PENDING,
            SHOOTOUT_SCAN,
            "state/audit/apif_round_changes.csv",
            "state/audit/fdorg_round_changes.csv",
            "state/audit/apif_round_sources.csv",
            RESULT_LINK_FILE,
            MOVE_FILE,
            RESULT_IDENTITY_FILE,
            RECEIPT_FILE,
            "state/audit/apif_results_crosscheck.csv",
            "state/audit/apif_score_doubts.csv",
            "state/audit/apif_unattached_scores.csv",
            "state/audit/fdorg_unattached_scores.csv",
            *(f"state/audit/{name}" for name in REFEREE_FILES),
            REFEREE_SOURCES,
            "state/audit/jc_new_teams.csv",
            "state/audit/apif_identity_guard.csv",
            "state/audit/apif_scoped_identity_merges.csv",
            "state/audit/fdorg_identity_guard.csv",
            "state/audit/jc_catalog.csv",
            "state/audit/jc_skipped.csv",
            "state/alias_candidates/jc.json",
            JC_OTHER_NAME_USES,
            FULL_NAMES,
            "state/jc_fixture_backup.json",
            "state/audit/apif_identity_review.csv",
            "state/audit/apif_daily_teams.csv",
            "state/audit/apif_auto_teams.csv",
            "state/audit/apif_identity_crosscheck.csv",
            "state/audit/apif_identity_matches.csv",
            "state/audit/fd_identity_review.csv",
            "state/audit/jc_identity_merges.csv",
            "state/audit/fdorg_relink.csv",
            "state/audit/archive_originals_repairs.csv",
            "state/audit/injuries_ingest_audit.csv",
            "state/audit/injuries_relink_audit.csv",
            "state/audit/stats_link_audit.csv",
            "state/audit/apif_people_probes.csv",
            "state/audit/apif_people_probe_assets.csv",
            "state/audit/apif_season_pages_assets.csv",
            "state/audit/standings_probe.json",
            PEOPLE_MANIFEST,
            "state/stats_coverage.json",
            "state/nations_league.json",
            FD_COLLECTION_FILE,
            MISSED_DATES_FILE,
            "state/publication/forecast_history.json",
            "state/publication/sfc_history.json",
        ):
            if key not in meta["files"]:
                (dest.parent / key).unlink(missing_ok=True)
        halves = dest.parent / "state/half_statistics"
        if halves.is_symlink() or not halves.resolve().is_relative_to(dest.parent.resolve()):
            raise ValueError("半场统计路径超出恢复目录")
        for path in halves.glob("*"):
            key = path.relative_to(dest.parent).as_posix()
            if re.fullmatch(STATE_FILE, key):
                if path.is_symlink():
                    raise ValueError("半场统计不允许符号链接")
                if key not in meta["files"]:
                    path.unlink()
        for name in ("jc_catalog", "jc_skipped"):
            folder = dest.parent / "state/audit" / name
            for path in folder.glob("*.csv"):
                if not path.is_file() or not re.fullmatch(rf"{MONTH}\.csv", path.name):
                    continue
                if not path.resolve().is_relative_to(dest.parent.resolve()):
                    raise ValueError("竞彩审计分片路径超出恢复目录")
                if path.relative_to(dest.parent).as_posix() not in meta["files"]:
                    path.unlink()
        for path in (*previous_reviews, *previous_catalogues):
            if path.relative_to(dest.parent).as_posix() not in meta["files"]:
                path.unlink()
        for name in ("unmatched_teams.csv", "rejected_results.csv"):
            if f"state/{name}" in meta["files"]:
                (dest.parent / name).write_bytes((archive / f"state/{name}").read_bytes())
        for key in meta["files"]:
            if key != ROWS_MANIFEST and key not in technical and re.fullmatch(STATE_FILE, key):
                target = dest.parent / key
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(archive / key, target)
        for key, path in previous_technical.items():
            if key not in technical:
                path.unlink()
        for key in technical:
            target = dest.parent / key
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(staged / key, target)
        _remove_empty_technical_folders(dest.parent)
    return meta


def date_windows(database: Path, previous: date, today: date, days: int) -> list[tuple[date, date]]:
    if days < 1 or days > 366 or previous > today:
        raise ValueError("云端回看范围无效")
    start = min(today - timedelta(days=days - 1), previous - timedelta(days=1))
    pending_dates = {date.fromisoformat(row["date"]) for row in pending_results(database)}
    if any(day > today for day in pending_dates):
        raise ValueError("拒绝记录日期超过本次同步截止")
    with sqlite3.connect(database) as db:
        extra = {
            date.fromisoformat(row[0])
            for row in db.execute(
                "SELECT DISTINCT date(kickoff_utc,'+8 hours') FROM matches "
                "WHERE source='jc' AND status='scheduled' "
                "AND date(kickoff_utc,'+8 hours') < ?",
                (start.isoformat(),),
            )
        }
    extra.update(day for day in pending_dates if day < start)
    return [(d, d) for d in sorted(extra)] + [(start, today)]


def collect_jc(
    database: Path, previous: dict, today: date, days: int, *, run_id=None
) -> tuple[dict, bool]:
    """Publish independent stages without turning a failed attempt into a success time."""
    prior = previous.get("collection", {}).get("jc", {})
    result = dict(
        status="complete",
        schedule_status="complete",
        results_status="complete",
        schedule_updated_utc=prior.get("schedule_updated_utc"),
        results_updated_utc=prior.get("results_updated_utc"),
        schedule_matches=0,
        odds_snapshots=0,
        result_windows=0,
        result_windows_completed=0,
        inserted=None,
        linked_existing=0,
        rejected_rows=0,
        requests=None,
        errors=[],
        failed_stages=[],
    )
    metadata = {}
    try:
        from zucai.jc_fixture_backup import read_state

        active_backups = read_state(database.parent)["active"]
        options = {"backup_fixtures": active_backups} if active_backups else {}
        result["schedule_matches"], result["odds_snapshots"] = fetch_schedule(
            metadata=metadata, run_id=run_id, **options
        )
        result["schedule_updated_utc"] = metadata["captured_utc"]
        if metadata.get("official_empty_roster"):
            result["official_empty_roster"] = True
        if metadata.get("schedule_rejected"):
            # The page itself was read. What it lost is named here, not counted as an error.
            result["schedule_rejected"] = metadata["schedule_rejected"]
        if metadata.get("backup_reconciliations"):
            result["_backup_reconciliations"] = metadata["backup_reconciliations"]
    except (RequestException, ValueError, KeyError, TypeError) as exc:
        result["schedule_status"] = "failed"
        result["failed_stages"].append("schedule")
        result["errors"].append(f"赛程更新失败：{type(exc).__name__}")
        LOG.warning("JC schedule collection failed (%s)", type(exc).__name__)

    windows_complete = True
    rows_rejected = False
    try:
        windows = date_windows(
            database, date.fromisoformat(previous["through_beijing"]), today, days
        )
        result["result_windows"] = len(windows)
        for i, (start, end) in enumerate(windows):
            if i:
                time.sleep(1)
            try:
                fetch_results(start, end, run_id=run_id)
            except ResultRowsRejected as exc:
                # All pages were read; per-row rejects keep their existing retry audit.
                rows_rejected = True
                LOG.warning("单场拒绝，继续处理其他窗口：%s", exc)
            result["result_windows_completed"] += 1
    except (RequestException, ValueError, KeyError, TypeError) as exc:
        windows_complete = False
        result["results_status"] = "failed"
        result["failed_stages"].append("results")
        result["errors"].append(f"赛果更新失败：{type(exc).__name__}")
        LOG.warning("JC results collection failed (%s)", type(exc).__name__)
    pending = pending_results(database)
    result["rejected_rows"] = len(pending)
    if pending or rows_rejected:
        if result["results_status"] != "failed":
            result["results_status"] = "partial"
        result["errors"].append(f"仍有 {len(pending)} 场竞彩赛果待补抓")
    if result["results_status"] == "complete":
        result["results_updated_utc"] = datetime.now(UTC).isoformat()
    if result["schedule_status"] != "complete" or result["results_status"] != "complete":
        result["status"] = "partial"
    # A failed date page is absent from the row-rejection audit. Keep the previous
    # date watermark so next sync retries every missing day, including unseen IDs.
    return result, windows_complete


def write_apif_quota(summary, result):
    plan = html.escape(str(result.get("plan") or "未知（待 probe）"))
    fallback = "（回退）" if result.get("quota_fallback") else ""
    summary.write(
        f"\nAPI-Football plan: {plan}；limit_day: {result.get('limit_day', '未知')}{fallback}；"
        f"本地日上限: {result.get('local_daily_cap', '未知')}；"
        f"另计 /status 请求: {result.get('status_requests', 0)}。\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=(
            "export",
            "sync",
            "apis",
            "verify",
            "backfill",
            "probe",
            "identity",
            "reconcile",
            "scoped-reconcile",
            "canonical-apply",
            "identity-evidence",
            "stored-pages",
            "market-sample",
        ),
    )
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--db", type=Path, default=Path("data/zucai.db"))
    parser.add_argument("--through", type=date.fromisoformat)
    parser.add_argument("--days", type=int, default=3)
    parser.add_argument("--slot", choices=("auto", "early", "late"), default="auto")
    parser.add_argument("--run-id", help="云端操作的运行编号（market-sample 不需要）")
    parser.add_argument("--match", dest="match_id", help="仅 market-sample：输出出处页的比赛编号")
    parser.add_argument(
        "--out", type=Path, help="仅 market-sample：出处页输出文件（默认打印到标准输出）"
    )
    parser.add_argument(
        "--cutoff", help="仅 identity-evidence：检查截止时刻（ISO UTC，默认当前时刻）"
    )
    parser.add_argument("--leagues", help="来源赛事代码；jc-kickoffs 仅接受欧罗巴 3 和欧协联 848")
    parser.add_argument(
        "--source", choices=("fd", "fdorg", "apif"), help="backfill 默认 fd；probe 仅 apif"
    )
    parser.add_argument("--seasons", help="probe 的年份；identity 默认 2025,2026")
    parser.add_argument(
        "--probe-kind",
        choices=(
            "seasons",
            "leagues",
            "stats",
            "catalogue",
            "jc-catalogue",
            "jc-kickoffs",
            "jc-supplement",
            "team-countries",
            "season-pages",
            "standings",
            "people",
            "fixture-batch",
            "odds",
        ),
        help="仅 probe：赛季权限、桥接元数据、球队资料、技术数据、积分榜或让球盘",
    )
    parser.add_argument("--per-scope", type=int, help="仅 stats probe：每联赛季最多抽样场数")
    parser.add_argument("--from", dest="first", help="仅 backfill：起始年或赛季，如 2021 / 2122")
    parser.add_argument("--to", dest="last", help="仅 backfill：终止年或赛季，如 2026 / 2627")
    parser.add_argument(
        "--catalogue", action="store_true", help="仅 backfill：按已核验目录赛季回填"
    )
    parser.add_argument(
        "--max-requests",
        type=int,
        help="本批请求上限（目录回填、jc-kickoffs、jc-supplement、season-pages、standings）",
    )
    parser.add_argument(
        "--resume",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="仅 catalogue backfill：继续已归档游标（默认开启）",
    )
    relink = parser.add_mutually_exclusive_group()
    relink.add_argument(
        "--relink-fdorg",
        action="store_true",
        help="仅 Actions 手动 backfill：只补存量 fd/fdorg 链接，不采集",
    )
    relink.add_argument(
        "--relink-jc",
        action="store_true",
        help="仅 Actions 手动 backfill：只补独立 API 与后到竞彩的链接，不采集",
    )
    args = parser.parse_args()
    if args.probe_kind == "odds":
        allowed = {"--archive", "--run-id", "--source", "--probe-kind"}
        if args.source not in (None, "apif") or any(
            arg.split("=", 1)[0] not in allowed for arg in sys.argv[1:] if arg.startswith("--")
        ):
            parser.error("odds probe 不接受其他参数")
    if args.run_id is None and args.command != "market-sample":
        parser.error("--run-id 必填（market-sample 除外）")
    if (args.match_id is not None or args.out is not None) and args.command != "market-sample":
        parser.error("--match / --out 仅供 market-sample 使用")
    if args.cutoff is not None and args.command != "identity-evidence":
        parser.error("--cutoff 仅供 identity-evidence 使用")
    if args.catalogue and (args.command != "backfill" or args.relink_jc or args.relink_fdorg):
        parser.error("--catalogue 仅供非 relink 的 backfill 使用")
    if (args.max_requests is not None or args.resume is not None) and not (
        (args.command == "backfill" and args.catalogue)
        or (
            args.command == "probe"
            and args.probe_kind in {"jc-kickoffs", "jc-supplement", "season-pages", "standings"}
            and args.resume is None
        )
    ):
        parser.error(
            "--max-requests 仅供目录回填、jc-kickoffs、jc-supplement、season-pages、standings；"
            "--resume 仅供 backfill"
        )
    if args.probe_kind == "standings" and args.max_requests is not None:
        if not 1 <= args.max_requests <= 200:
            parser.error("standings --max-requests 必须在 1–200 之间")
    elif args.probe_kind == "season-pages" and args.max_requests is not None:
        if not 1 <= args.max_requests <= 1000:
            parser.error("season-pages --max-requests 必须在 1–1000 之间")
    elif args.max_requests is not None and not 1 <= args.max_requests <= 7000:
        parser.error("--max-requests 必须在 1–7000 之间")
    if args.relink_fdorg or args.relink_jc:
        if args.command != "backfill" or any(
            v is not None
            for v in (
                args.source,
                args.leagues,
                args.first,
                args.last,
                args.seasons,
                args.probe_kind,
                args.per_scope,
            )
        ):
            flag = "--relink-jc" if args.relink_jc else "--relink-fdorg"
            parser.error(f"{flag} 仅供无来源/范围参数的 backfill 使用")
        if args.relink_jc:
            from zucai.sources.jc_counterpart import require_relink_actions
        else:
            from zucai.sources.fd_counterpart import require_relink_actions

        require_relink_actions()
    if args.command not in {
        "backfill",
        "probe",
        "identity",
        "scoped-reconcile",
        "identity-evidence",
        "stored-pages",
    } and any(v is not None for v in (args.leagues, args.source)):
        parser.error(
            "--source / --leagues 仅供 backfill / probe / identity / scoped-reconcile 使用"
        )
    if args.command == "stored-pages" and (args.source is not None or not args.leagues):
        parser.error("stored-pages 只用 --leagues 选补存范围")
    if args.command == "scoped-reconcile":
        if not args.leagues:
            parser.error("scoped-reconcile 需要 --leagues 指定赛事代码")
        if args.source is not None:
            parser.error("scoped-reconcile 不接受 --source")
    if args.command != "backfill" and any(v is not None for v in (args.first, args.last)):
        parser.error("--from / --to 仅供 backfill 使用")
    if args.command not in {"probe", "identity"} and args.seasons is not None:
        parser.error("--seasons 仅供 probe / identity 使用")
    if args.command != "probe" and args.probe_kind is not None:
        parser.error("--probe-kind 仅供 probe 使用")
    if args.per_scope is not None and (args.command != "probe" or args.probe_kind != "stats"):
        parser.error("--per-scope 仅供 probe --probe-kind stats 使用")
    if args.command in {"reconcile", "scoped-reconcile", "canonical-apply", "identity-evidence"}:
        from zucai.cloud_probe import require_probe_actions

        require_probe_actions()
    cup_codes = None
    if args.command == "probe" and args.probe_kind in {
        "catalogue",
        "jc-catalogue",
        "jc-kickoffs",
        "jc-supplement",
    }:
        if (args.leagues is not None and args.probe_kind != "jc-kickoffs") or any(
            value is not None for value in (args.seasons, args.per_scope)
        ):
            parser.error("目录 probe 不接受 --seasons / --per-scope；仅 jc-kickoffs 支持 --leagues")
        if args.leagues is not None:
            from zucai.jc_catalogue_kickoffs import LEGACY_CUP_ROUTES

            cup_codes = tuple(code.strip() for code in args.leagues.split(","))
            if (
                len(cup_codes) != len(set(cup_codes))
                or not set(cup_codes) <= LEGACY_CUP_ROUTES.keys()
            ):
                parser.error("jc-kickoffs 的 --leagues 只接受不重复的 3、848")
        if args.probe_kind in {"jc-catalogue", "jc-kickoffs", "jc-supplement"}:
            if args.source is not None:
                parser.error("JC 目录 probe 不接受 --source")
            from zucai.cloud_jc_catalogue import require_jc_catalogue_actions

            require_jc_catalogue_actions()
        else:
            if args.source not in (None, "apif"):
                parser.error("API 目录 probe 的 --source 仅支持 apif")
            if (
                os.environ.get("GITHUB_ACTIONS") != "true"
                or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
                or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
            ):
                raise ValueError("API catalogue 仅允许 github-hosted Actions workflow_dispatch")
    elif args.command == "probe" and args.probe_kind in {
        "team-countries",
        "season-pages",
        "standings",
        "people",
        "fixture-batch",
        "odds",
    }:
        from zucai.cloud_probe import require_probe_actions

        require_probe_actions()
        if (
            args.probe_kind == "team-countries"
            and os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
        ):
            raise ValueError("球队国家探测仅支持 GitHub 托管运行器")
        if (
            args.source not in (None, "apif")
            or args.leagues is not None
            or args.seasons is not None
        ):
            if args.probe_kind == "standings":
                parser.error("standings 只按积分表配置探测 APIF，不接受赛事或年份")
            if args.probe_kind == "season-pages":
                parser.error("season-pages 使用编号清单和 APIF 原件目录的当季，无需指定范围")
            if args.probe_kind == "people":
                parser.error("people probe 仅支持 APIF 的固定十二类球队，无需指定范围")
            if args.probe_kind == "fixture-batch":
                parser.error("fixture-batch probe 使用固定比赛样本，无需指定范围")
            parser.error("球队国家探测仅支持 APIF 的欧罗巴、欧协联当前赛季，无需指定范围")
    elif args.command in {"probe", "identity"}:
        from zucai.cloud_probe import probe_scopes, require_probe_actions

        if args.source not in (None, "apif"):
            parser.error("probe / identity 仅支持 --source apif")
        require_probe_actions()
        if args.command == "identity":
            from zucai.cloud_identity import identity_scopes

            identity_scopes(args.leagues, args.seasons)
        elif args.probe_kind == "stats":
            from zucai.cloud_stats_probe import DEFAULT_PER_SCOPE, stats_plan

            args.per_scope = DEFAULT_PER_SCOPE if args.per_scope is None else args.per_scope
            stats_plan(args.leagues, args.seasons, args.per_scope, datetime.now(UTC))
        elif args.probe_kind == "leagues":
            from zucai.cloud_identity_probe import identity_codes

            if args.seasons is not None:
                parser.error("联赛元数据 probe 不接受 --seasons")
            identity_codes(args.leagues)
        else:
            probe_scopes(args.leagues, args.seasons, datetime.now(UTC))
    if args.command == "apis" and not 0 <= args.days <= 14:
        parser.error("apis --days 必须在 0–14 之间")
    if not 0 <= args.days <= 366:
        parser.error("--days 必须在 0–366 之间")
    if args.command == "market-sample":
        if not args.match_id:
            parser.error("market-sample 需要 --match 指定比赛编号")
        from sqlalchemy.orm import Session

        from zucai.market_sample import page

        archive = Path(args.archive).resolve()
        with TemporaryDirectory(
            prefix="zucai-market-sample-", ignore_cleanup_errors=True
        ) as temporary:
            database = Path(temporary) / "data" / "feeds.db"
            database.parent.mkdir(parents=True)
            restore_feeds(archive, database)
            engine = get_engine(database)
            try:
                with Session(engine) as session:
                    text = page(session, archive, args.match_id)
            finally:
                engine.dispose()
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text, encoding="utf-8")
            LOG.info("市场参考出处页已写入 %s", args.out)
        else:
            sys.stdout.write(text)
        return
    logging.basicConfig(level=logging.INFO)
    target = args.db.resolve()
    archive = args.archive.resolve()
    if args.command == "probe" and args.probe_kind == "standings":
        from zucai.cloud_standings_probe import archive_standings_probe

        if target.exists() or target.parent != Path("data").resolve():
            parser.error("standings probe 须在全新隔离目录中运行")
        archive_standings_probe(archive, target, args.run_id, max_requests=args.max_requests or 200)
        return
    if args.command == "probe" and args.probe_kind == "season-pages":
        from zucai.cloud_season_pages_probe import archive_season_pages_probe

        if target.exists() or target.parent != Path("data").resolve():
            parser.error("season-pages probe 须在全新隔离目录中运行")
        archive_season_pages_probe(
            archive, target, args.run_id, max_requests=args.max_requests or 300
        )
        return
    if args.command == "probe" and args.probe_kind == "fixture-batch":
        from zucai.cloud_fixture_batch_probe import archive_fixture_batch_probe

        if target.exists() or target.parent != Path("data").resolve():
            parser.error("fixture-batch probe 须在全新隔离目录中运行")
        archive_fixture_batch_probe(archive, target, args.run_id)
        return
    if args.command == "probe" and args.probe_kind == "odds":
        from zucai.cloud_odds_probe import archive_odds_probe

        if target.exists() or target.parent != Path("data").resolve():
            parser.error("odds probe 须在全新隔离目录中运行")
        archive_odds_probe(archive, target, args.run_id)
        return
    if args.command == "probe" and args.probe_kind == "people":
        from zucai.cloud_people_probe import archive_people_probe

        if target.exists() or target.parent != Path("data").resolve():
            parser.error("people probe 须在全新隔离目录中运行")
        archive_people_probe(archive, target, args.run_id)
        return
    if args.command == "probe" and args.probe_kind == "team-countries":
        if target.exists() or target.parent != Path("data").resolve():
            parser.error("球队国家探测须在全新隔离目录中运行")
        _archive_team_country_probe(archive, target, args.run_id)
        return
    day = args.through or datetime.now(BEIJING).date()
    collection = None
    summary_collection = "apif"
    verified_files = {}  # A direct export has no previously verified manifest.
    if args.command in {
        "sync",
        "apis",
        "verify",
        "backfill",
        "probe",
        "identity",
        "reconcile",
        "scoped-reconcile",
        "canonical-apply",
        "identity-evidence",
        "stored-pages",
    }:
        if target.exists():
            raise ValueError("工作目录内已有数据库，请在全新的隔离目录运行云端同步")
        if target.parent != Path("data").resolve():
            parser.error("云端同步请在隔离的工作目录运行，数据库放在该目录的 data 下")
        meta = restore_feeds(archive, target)
        verified_files = meta["files"]
        if args.command in {"sync", "apis", "verify"}:
            from zucai.archive_originals import scan, write_summary

            write_summary(scan(archive), os.environ.get("GITHUB_STEP_SUMMARY"))
        if args.command == "verify":
            from zucai.apif_budget import normalize_quota
            from zucai.forecast_archive import verify_forecasts

            quota_file = target.parent / "state/api_football_quota.json"
            if quota_file.exists():
                normalize_quota(json.loads(quota_file.read_bytes()))
            forecasts = verify_forecasts(archive)
            LOG.info("私有云端归档已恢复并校验：%s", meta["counts"])
            if os.environ.get("GITHUB_STEP_SUMMARY"):
                with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
                    summary.write(
                        f"### Football feed archive: verified\n\n行数：{meta['counts']}\n"
                    )
                    summary.write(
                        f"\n预测归档已校验：{len(forecasts['runs']) if forecasts else 0} 次运行\n"
                    )
            return
        os.environ["ZUCAI_DB"] = str(target)
    if args.command == "stored-pages":
        from zucai.sources.stored_pages import import_stored_pages
        from zucai.stats_release import ReleaseStore

        result = import_stored_pages(target, args.leagues, ReleaseStore())
        # Leave the official watermark, collection logs and automatic backfills alone.
        previous = meta.get("collection", {})
        export_feeds(
            target,
            archive,
            date.fromisoformat(meta["through_beijing"]),
            args.run_id,
            collection=previous,
            status_collection=daily_collection(previous),
        )
        with TemporaryDirectory(prefix="stored-pages-verify-") as temp:
            restore_feeds(archive, Path(temp) / "data/zucai.db")
        LOG.info(
            "补存页 leagues=%s，体育接口请求 %d 次，结果 %s",
            args.leagues,
            result["requests"],
            result,
        )
        return
    if args.command in {"sync", "apis", "reconcile", "scoped-reconcile"}:
        from zucai.identity_review import before_first_collection

        known_groups = before_first_collection(target)
    if args.command == "apis":
        # Keep Unix-only API quota dependencies out of the Windows sporttery path.
        from zucai.cloud_apis import collect_apis

        collection = collect_apis(
            target, datetime.now(UTC), args.days, args.slot, run_id=args.run_id
        )
        # API collection must not advance the official results reconciliation watermark.
        day = date.fromisoformat(meta["through_beijing"])
    if args.command == "reconcile":
        from zucai.sources.apif_reconcile import reconcile
        from zucai.sources.apif_reconcile import write_summary as identity_summary
        from zucai.sources.jc_identity import reconcile as reconcile_jc

        collection = {
            "apif": reconcile(target, args.run_id),
            "jc_identity": reconcile_jc(target, args.run_id),
        }
        day = date.fromisoformat(meta["through_beijing"])
    if args.command == "scoped-reconcile":
        from zucai.sources.apif_scoped_reconcile import reconcile_scoped

        scoped_result = reconcile_scoped(target, args.leagues.split(","), args.run_id)
        collection = {
            "apif_scoped": {
                "operation": "scoped-reconcile",
                "status": scoped_result["status"],
                "run_id": args.run_id,
                "leagues": args.leagues.split(","),
                "rekeyed_matches": scoped_result["rekeyed_matches"],
                "linked": scoped_result["linked"],
                "pending_links": len(scoped_result["pending_links"]),
                "decisions": len(scoped_result["decisions"]),
            }
        }
        summary_collection = "apif_scoped"
        day = date.fromisoformat(meta["through_beijing"])
    if args.command == "canonical-apply":
        from zucai.identity_canonical import apply_approvals

        approvals = Path(CANONICAL_APPROVALS_PATH)
        document = json.loads(approvals.read_bytes())
        if document.get("version") != 1 or not isinstance(document.get("decisions"), list):
            raise ValueError("创建决定文件版本或 decisions 结构无效")
        link_decisions = document.get("link_decisions", [])
        if not isinstance(link_decisions, list):
            raise ValueError("创建决定文件 link_decisions 结构无效")
        from zucai.identity_provider_only import apply_provider_only, read_decisions

        provider_only = read_decisions(approvals)
        if not document["decisions"] and not link_decisions and not provider_only:
            canonical_result = dict(
                operation="canonical-apply",
                status="skipped",
                created=0,
                already_applied=0,
                records=[],
                reason="approved decisions list is empty",
            )
        else:
            canonical_result = dict(
                apply_approvals(target, archive, approvals)
                if document["decisions"] or link_decisions
                else dict(created=0, linked=0, already_applied=0, records=[]),
                status="complete",
            )
            if provider_only:
                # 竞彩从未开售的来源独有球队：只建规范球队行，不移动比赛、不写绑定。
                canonical_result["provider_only"] = apply_provider_only(target, archive, approvals)
        collection = {
            "canonical_apply": {
                "operation": "canonical-apply",
                "status": canonical_result["status"],
                "run_id": args.run_id,
                "created": canonical_result.get("created", 0),
                "linked": canonical_result.get("linked", 0),
                "already_applied": canonical_result.get("already_applied", 0),
                "decisions": len(document["decisions"]) + len(link_decisions),
                "provider_only_created": canonical_result.get("provider_only", {}).get(
                    "created", 0
                ),
                "provider_only_decisions": len(provider_only),
            }
        }
        summary_collection = "canonical_apply"
        day = date.fromisoformat(meta["through_beijing"])
    if args.command == "identity-evidence":
        from zucai.identity_daily_gate import build_register
        from zucai.identity_gate_evidence_gen import (
            HELD_HEADER,
            HELD_PATH,
            _sanitize_archive,
            digest,
            generate,
        )
        from zucai.league_registry import load_registry

        codes = sorted(set((args.leagues or "").split(","))) if args.leagues else []
        if not codes:
            parser.error("identity-evidence 需要 --leagues 提供已核准的接口赛事编号")
        registry = load_registry()
        import_codes = {
            c
            for c, e in registry["providers"]["apif"].items()
            if e["status"] == "verified" and e.get("mode") == "import"
        }
        if not set(codes) <= import_codes:
            raise ValueError("identity-evidence 仅接受已核准的导入赛事编号")
        if args.cutoff is not None:
            try:
                instant = datetime.fromisoformat(args.cutoff.replace("Z", "+00:00"))
                if instant.utcoffset() is None:
                    raise ValueError("naive cutoff")
            except (ValueError, AttributeError):
                parser.error("--cutoff 必须是带时区的 ISO 时间（如 2026-11-16T05:59:00+00:00）")
            cutoff = args.cutoff
        else:
            cutoff = datetime.now(UTC).isoformat()
        run_dir = archive / f"state/identity_gate_evidence/{args.run_id}"
        with TemporaryDirectory(
            prefix="zucai-evidence-entry-", ignore_cleanup_errors=True
        ) as temporary:
            work_root = Path(temporary)
            # One shared sanitized archive copy for every competition; the empty
            # held audit (when the archive carries none) is materialized in this
            # temporary copy only — the archive itself is never modified.
            restorable, _ = _sanitize_archive(archive, work_root)
            held_audit_source = (
                "archive"
                if (archive / HELD_PATH).is_file()
                else "generated_empty_archive_has_no_held_audit"
            )
            if held_audit_source != "archive":
                held_path = restorable / HELD_PATH
                held_path.parent.mkdir(parents=True, exist_ok=True)
                held_path.write_text(HELD_HEADER, encoding="utf-8")
                restorable_manifest_path = restorable / "feed_manifest.json"
                restorable_manifest = json.loads(restorable_manifest_path.read_bytes())
                restorable_manifest["files"][HELD_PATH] = digest(held_path)
                restorable_manifest_path.write_text(
                    json.dumps(restorable_manifest, ensure_ascii=False, indent=2) + "\n"
                )
            evidence_root = work_root / "evidence"
            evidence = {}
            generation_errors = {}
            for code in codes:
                try:
                    evidence[code] = generate(
                        archive,
                        code,
                        cutoff=cutoff,
                        run_id=args.run_id,
                        out_root=evidence_root,
                        restorable=restorable,
                        held_audit_source=held_audit_source,
                    )
                except Exception as exc:  # noqa: BLE001 - 如实记录，不中断其余赛事
                    generation_errors[code] = {"all": f"{type(exc).__name__}: {exc}"}
                else:
                    if evidence[code].get("generation_errors"):
                        generation_errors[code] = dict(evidence[code]["generation_errors"])
                for part, message in sorted(generation_errors.get(code, {}).items()):
                    LOG.warning("%s 开启证据未能生成（%s）：%s", code, part, message)
            # 每个请求的赛事都进入开启检查：没有证据的部分由检查程序如实列为缺项，
            # 阻断项照常给出；生成失败的原因另列，不替代检查结论。
            register = build_register(
                archive,
                cutoff,
                codes=codes,
                evidence=evidence,
                evidence_root=evidence_root,
            )
            summaries = {}
            for entry in register["leagues"]:
                code = entry["provider_code"]
                summaries[code] = dict(
                    status=entry["status"],
                    teams_bound=entry["teams"]["bound"],
                    matches_linked=entry["matches"]["linked"],
                    blockers=sorted(entry["blockers"]),
                    missing=sorted(entry["missing_evidence"]),
                    generation_errors=generation_errors.get(code, {}),
                )
            # Persist only the small artifacts; large state exports stay in the
            # temporary working directory (task item 10 volume limit).
            for code in codes:
                code_dir = run_dir / str(code)
                code_dir.mkdir(parents=True, exist_ok=True)
                produced = evidence.get(code, {})
                index = dict(
                    provider_code=code,
                    cutoff_utc=cutoff,
                    archive_sha256=produced.get("archive_sha256"),
                    sanitized_manifest_exclusions=produced.get("sanitized_manifest_exclusions", []),
                    generation_errors=generation_errors.get(code, {}),
                    documents={},
                )
                for name in sorted((evidence_root / str(code)).glob("*.json")):
                    size = name.stat().st_size
                    # 体积限制：小文档原样留存；大的状态快照只登记哈希与字节数。
                    persisted = size <= EVIDENCE_DOCUMENT_LIMIT
                    if persisted:
                        (code_dir / name.name).write_bytes(name.read_bytes())
                    index["documents"][name.name] = {
                        "sha256": digest(name),
                        "bytes": size,
                        "persisted": persisted,
                    }
                current = produced.get("current_season_replay")
                if current:
                    index["current_season_replay"] = {
                        "before_manifest_sha256": current["before_manifest"]["sha256"],
                        "after_manifest_sha256": current["after_manifest"]["sha256"],
                        "held_audit_source": current.get("held_audit_source"),
                    }
                persisted = produced.get("persistence")
                if persisted:
                    index["persistence"] = {
                        key: persisted[f"{key}_manifest"]["sha256"]
                        for key in ("before_repeat", "after_repeat", "restored")
                    }
                recent = produced.get("recent_replay")
                if recent:
                    index["recent_replay"] = {
                        "mode": recent.get("mode"),
                        "originals": recent.get("originals", []),
                        "official_originals": recent.get("official_originals", []),
                        "boundary_cases": recent.get("boundary_cases", {}),
                        "boundary_missing": recent.get("boundary_missing", []),
                        "before_manifest_sha256": recent["before_manifest"]["sha256"],
                        "after_manifest_sha256": recent["after_manifest"]["sha256"],
                    }
                from zucai.cloud_predict import _json as cloud_json

                cloud_json(code_dir / "index.json", index)
            # 检查结论紧凑写出；每个赛事（自己的目录加自己那份结论）不得超过体积上限。
            (run_dir / "register.json").write_text(
                json.dumps(register, ensure_ascii=False, separators=(",", ":")) + "\n",
                encoding="utf-8",
            )
            for entry in register["leagues"]:
                code = entry["provider_code"]
                size = sum(
                    p.stat().st_size for p in (run_dir / str(code)).rglob("*") if p.is_file()
                ) + len(json.dumps(entry, ensure_ascii=False, separators=(",", ":")).encode())
                summaries[code]["persisted_bytes"] = size
                if size > EVIDENCE_LEAGUE_LIMIT:
                    raise ValueError(f"{code} 留存证据 {size} 字节，超过单赛事单次上限")
        collection = {
            "identity_evidence": {
                "operation": "identity-evidence",
                "status": "complete",
                "run_id": args.run_id,
                "codes": codes,
                "leagues": summaries,
            }
        }
        summary_collection = "identity_evidence"
        through = meta.get("through_beijing")
        day = date.fromisoformat(through) if through else date.today()
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
                summary.write("### 开启证据生成与开启检查\n\n")
                for code, item in summaries.items():
                    summary.write(
                        f"- {code}：{item['status']}；绑定 {item['teams_bound']} 队；"
                        f"关联 {item['matches_linked']} 场；阻断 {item['blockers']}；"
                        f"缺项 {item['missing']}。\n"
                    )
                    for part, message in sorted(item["generation_errors"].items()):
                        summary.write(f"  - 未能生成（{part}）：{message}\n")
                    summary.write(f"  - 留存证据 {item['persisted_bytes']} 字节\n")
                summary.write(
                    f"\n证据索引与检查结论：state/identity_gate_evidence/{args.run_id}/"
                    "（register.json 与各赛事 index.json，体积受限）。\n\n"
                )
    if args.command in {"probe", "identity"}:
        if args.command == "identity":
            from zucai.cloud_identity import collect_identity as collector
            from zucai.cloud_identity import write_identity_summary as identity_summary
        elif args.probe_kind == "catalogue":
            from zucai.cloud_catalogue import collect_catalogue as collector
            from zucai.cloud_catalogue import write_summary as identity_summary
        elif args.probe_kind == "jc-catalogue":
            from zucai.cloud_jc_catalogue import collect_jc_catalogue as collector
            from zucai.cloud_jc_catalogue import write_summary as identity_summary
        elif args.probe_kind == "jc-kickoffs":
            from zucai.jc_catalogue_kickoffs import collect_kickoffs as collector
            from zucai.jc_catalogue_kickoffs import write_summary as identity_summary
        elif args.probe_kind == "jc-supplement":
            from zucai.cloud_jc_catalogue import collect_jc_supplements as collector
            from zucai.cloud_jc_catalogue import write_supplement_summary as identity_summary
        elif args.probe_kind == "stats":
            from zucai.cloud_stats_probe import collect_stats_probe as collector
            from zucai.cloud_stats_probe import write_stats_probe_summary as identity_summary
        elif args.probe_kind == "leagues":
            from zucai.cloud_identity_probe import collect_league_probe as collector
            from zucai.cloud_identity_probe import write_league_probe_summary as identity_summary
        else:
            from zucai.cloud_probe import collect_probe as collector
            from zucai.cloud_probe import write_probe_summary as identity_summary
        catalogue_probe = args.probe_kind in {
            "catalogue",
            "jc-catalogue",
            "jc-kickoffs",
            "jc-supplement",
        }
        options = {} if catalogue_probe else dict(codes=args.leagues)
        if args.probe_kind == "stats":
            options["per_scope"] = args.per_scope
        if not catalogue_probe and args.probe_kind != "leagues":
            options["seasons"] = args.seasons
        if args.probe_kind == "jc-kickoffs":
            options["max_requests"] = args.max_requests if args.max_requests is not None else 5
            options["archive"] = archive
            if cup_codes is not None:
                options["cup_codes"] = cup_codes
        if args.probe_kind == "jc-supplement":
            options["max_requests"] = args.max_requests if args.max_requests is not None else 5
        result = collector(target, args.run_id, **options)
        summary_collection = result.get("collection", "apif")
        if args.probe_kind == "jc-kickoffs":
            from zucai.jc_catalogue_kickoffs import collection_summary

            result = collection_summary(result, target.parent)
        collection = {summary_collection: result}
        day = date.fromisoformat(meta["through_beijing"])
    if args.command == "backfill":
        provider = "jc" if args.relink_jc else args.source or "fd"
        options = dict(codes=args.leagues, first=args.first, last=args.last)
        if args.relink_jc:
            from zucai.sources.jc_counterpart import relink_jc

            result = relink_jc(target)
        elif args.relink_fdorg:
            from zucai.sources.fd_counterpart import relink_fdorg

            result = relink_fdorg(target)
        elif args.catalogue:
            from zucai.cloud_catalogue_backfill import collect_catalogue_backfill

            result = collect_catalogue_backfill(
                target,
                args.run_id,
                provider=provider,
                **options,
                max_requests=args.max_requests if args.max_requests is not None else 500,
                resume=args.resume if args.resume is not None else True,
            )
        elif provider == "fd":
            from zucai.cloud_backfill import collect_backfill

            result = collect_backfill(target, args.run_id, **options)
        else:
            from zucai.cloud_api_backfill import collect_api_backfill

            result = collect_api_backfill(target, args.run_id, provider=provider, **options)
        summary_collection = (
            provider if args.relink_jc or args.relink_fdorg else BACKFILL_COLLECTIONS[provider]
        )
        collection = {summary_collection: result}
        day = date.fromisoformat(meta["through_beijing"])
    if args.command == "sync":
        from zucai.jc_fixture_backup import collect_backup
        from zucai.sources.c500 import C500JcRoot
        from zucai.sources.sfc import collect_current_sfc

        jc, windows_complete = collect_jc(target, meta, day, args.days, run_id=args.run_id)
        jc_root = C500JcRoot()
        previous_sfc = meta.get("collection", {}).get("sfc", {})
        collection = {
            "jc": jc,
            "sfc": collect_current_sfc(
                target,
                previous_schedule=previous_sfc.get("official_schedule"),
                previous_pending=previous_sfc.get("pending_amendments", ()),
                jc_root=jc_root,
            ),
        }
        if backup := collect_backup(target, jc, jc_root, at=datetime.now(UTC)):
            collection["jc_backup"] = backup
        try:
            from zucai import sfc_draws

            sfc_draws.collect(archive, jc)
        except Exception:
            LOG.exception("胜负游戏往期开奖采集失败，继续同步名单")
        if not windows_complete:
            day = date.fromisoformat(meta["through_beijing"])
    published_collection = collection
    status_collection = None
    if args.command in {"sync", "apis"}:
        from zucai.jc_candidate_queue import resolve_pending
        from zucai.national_match_links import link_late_national_sales
        from zucai.source_result_reconcile import reconcile_source_results
        from zucai.source_results_audit import audit_source_results

        if args.command == "sync":
            from zucai.sources.apif_reconcile import merge_daily

            if notice := merge_daily(target, args.run_id):
                collection["jc"]["merge_notice"] = notice
        checked_at = datetime.now(UTC)
        links = reconcile_source_results(target, checked_at)
        from zucai.cross_day_decisions import apply_decisions

        apply_decisions(target)
        national_matches = link_late_national_sales(target, checked_at)
        resolved = resolve_pending(target, args.run_id, recorded=datetime.now(UTC))
        if resolved:
            LOG.info("本次按既有获批证据自动出队 %d 条竞彩待核队名", resolved)
        from zucai.predict.goal_pricing.new_teams import write_list

        write_list(target, args.run_id)
        audit = audit_source_results(
            target, target.parent / "state/audit/apif_results_crosscheck.csv"
        )
        owner = "apif" if args.command == "apis" else "jc"
        if owner in collection:
            collection[owner]["result_source_links"] = links
            collection[owner]["source_results_audit"] = audit
            if national_matches is not None:
                collection[owner]["national_matches"] = national_matches
        for result in collection.values():
            result.update(run_id=args.run_id, observed_utc=datetime.now(UTC).isoformat())
        previous = {
            name: result
            for name, result in separate_backfill_collection(meta.get("collection", {})).items()
            if name != "jc-kickoffs" and not (args.command == "sync" and name == "jc_backup")
        }
        published_collection = {**previous, **collection}
        status_collection = daily_collection(published_collection)
    elif args.command == "backfill" and not (args.relink_jc or args.relink_fdorg):
        previous = separate_backfill_collection(meta.get("collection", {}))
        published_collection = {**previous, **collection}
        status_collection = {**daily_collection(previous), **collection}
    elif args.command == "probe" and args.probe_kind in {"jc-kickoffs", "jc-supplement"}:
        drop = "jc-kickoffs" if args.probe_kind == "jc-kickoffs" else "jc_supplement"
        previous = {
            name: result for name, result in meta.get("collection", {}).items() if name != drop
        }
        published_collection = {**previous, **collection}
    elif args.command == "scoped-reconcile":
        previous = separate_backfill_collection(meta.get("collection", {}))
        published_collection = {**previous, **collection}
        status_collection = daily_collection(previous)
    elif args.command == "canonical-apply":
        previous = separate_backfill_collection(meta.get("collection", {}))
        published_collection = {**previous, **collection}
        status_collection = daily_collection(previous)
    elif args.command == "identity-evidence":
        previous = separate_backfill_collection(meta.get("collection", {}))
        published_collection = {**previous, **collection}
        status_collection = daily_collection(previous)
    processed_at = datetime.now(UTC)
    backfill_rounds(target, known=verified_files, processed_at=processed_at)
    # Only the APIs job downloads packages. The following sync job sees
    # the same audit, including any observations that can now be linked.
    store = None
    if (
        args.command == "apis"
        and os.getenv("GITHUB_ACTIONS") == "true"
        and os.getenv("GITHUB_JOB") == "apis"
        and os.getenv("GITHUB_REPOSITORY")
    ):
        from zucai.artifact_github import OriginalsStore

        store = OriginalsStore(token="")
    shootouts = backfill_shootouts(
        target, known=verified_files, processed_at=processed_at, store=store
    )
    backfill_referees(target, known=verified_files, processed_at=processed_at, store=store)
    if store is not None:
        LOG.info(
            "点球补旧读入新包 %d 个，合计补入 %d 行", shootouts["packages"], shootouts["inserted"]
        )
    if args.command in {"reconcile", "scoped-reconcile", "canonical-apply"}:
        from zucai.identity_trial import verify_merge_restore

        verify_merge_restore(target, meta.get("technical_data"), args.run_id)
    if args.command in {"sync", "apis", "reconcile", "scoped-reconcile"}:
        from zucai.identity_review import write_review

        write_review(target, datetime.now(BEIJING).date(), previously_known=known_groups)
    manifest = export_feeds(
        target,
        archive,
        day,
        args.run_id,
        collection=published_collection,
        status_collection=status_collection,
    )
    if args.command == "backfill":
        from zucai.forecast_archive import verify_forecasts

        if args.relink_jc:
            from zucai.sources.jc_counterpart import write_summary
        elif args.relink_fdorg:
            from zucai.sources.fd_counterpart import write_summary
        elif args.catalogue:
            from zucai.cloud_catalogue_backfill import write_summary
        elif provider == "fd":
            from zucai.cloud_backfill import write_summary
        else:
            from zucai.cloud_api_backfill import write_summary

        with TemporaryDirectory(prefix="backfill-verify-") as temporary:
            restore_feeds(archive, Path(temporary) / "data/zucai.db")
        verify_forecasts(archive)
        LOG.info("%s 历史回填归档恢复校验通过", provider)
        write_summary(collection[summary_collection])
    if args.command in {
        "probe",
        "identity",
        "reconcile",
        "scoped-reconcile",
        "canonical-apply",
        "identity-evidence",
    }:
        from zucai.forecast_archive import verify_forecasts

        with TemporaryDirectory(prefix="apif-probe-verify-") as temporary:
            restore_feeds(archive, Path(temporary) / "data/zucai.db")
        verify_forecasts(archive)
        if args.command == "scoped-reconcile":
            result = scoped_result
            from zucai.league_registry import load_registry

            apif_registry = load_registry()["providers"]["apif"]
            labels = "、".join(
                f"{code} {apif_registry.get(code, {}).get('config', {}).get('league', '?')}"
                for code in args.leagues.split(",")
            )
            if os.environ.get("GITHUB_STEP_SUMMARY"):
                with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
                    summary.write(
                        f"### APIF 范围身份合并：{result['status']}\n\n"
                        f"赛事：{labels}。\n\n"
                        f"重定向比赛 {result['rekeyed_matches']} 场；"
                        f"竞彩关联 {result['linked']} 场；"
                        f"待人工 {len(result['pending_links'])} 项；"
                        f"审计决定 {len(result['decisions'])} 条；"
                        f"身份防线跳过 {result['skipped_identity_guard']} 条。\n\n"
                        "审计：state/audit/apif_scoped_identity_merges.csv、"
                        "apif_identity_guard.csv、jc_relink.csv。\n\n"
                    )
        elif args.command == "canonical-apply":
            result = canonical_result
            if os.environ.get("GITHUB_STEP_SUMMARY"):
                with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
                    summary.write(
                        f"### 规范身份创建：{result['status']}\n\n"
                        f"决定 {len(document['decisions']) + len(link_decisions)} 条；"
                        f"创建 {result.get('created', 0)} 队；"
                        f"关联既有球队 {result.get('linked', 0)} 队；"
                        f"已存在 {result.get('already_applied', 0)} 队。\n\n"
                    )
                    for receipt in result.get("records", []):
                        summary.write(f"- {receipt['official_team_id']} {receipt['canonical']}\n")
                    summary.write("\n审计：state/audit/jc_canonical_identities.csv。\n\n")
                    extra = result.get("provider_only")
                    if extra:
                        summary.write(
                            f"来源独有球队（竞彩未开售）：创建 {extra['created']} 队；"
                            f"已存在 {extra['already_applied']} 队。\n\n"
                        )
                        for receipt in extra["records"]:
                            summary.write(
                                f"- {receipt['competition_id']}/{receipt['provider_team_id']} "
                                f"{receipt['canonical']}\n"
                            )
                        summary.write("\n审计：state/audit/apif_provider_only_identities.csv。\n\n")
        elif args.command == "identity-evidence":
            pass  # 逐赛事摘要已在生成步骤写入
        else:
            identity_summary(collection[summary_collection])
            if args.command == "reconcile":
                from zucai.sources.jc_identity import write_summary as jc_identity_summary

                jc_identity_summary(collection["jc_identity"])
    if manifest["pending_result_count"]:
        LOG.warning(
            "部分归档 partial：待补抓 %d 场，拒绝清单已持久保存", manifest["pending_result_count"]
        )
    if args.command in {"sync", "apis"} and os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
            summary.write(
                f"### Football feed archive: {manifest['collection_status']}\n\n"
                f"已归档比分 {manifest['counts']['results']} 场；"
                f"待补抓 {manifest['pending_result_count']} 场。\n\n"
                "拒绝清单：数据分支 state/rejected_results.csv。"
                "待补抓日期会在下次同步重试；历史拒绝记录保留。\n"
            )
            if collection:
                summary.write(
                    "\n| 来源 | 状态 | 入库 | 链接 | 拒绝 | 疑似重复 | 未绑定暂缓 | "
                    "请求/文件 | 剩余配额 |\n"
                    "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |\n"
                )
                for provider, result in collection.items():
                    if provider == "jc_backup":
                        continue
                    calls = (
                        result.get("downloaded_files", 0)
                        if provider == "fd"
                        else result.get("requests")
                    )
                    linked = sum(
                        result.get(k, 0)
                        for k in ("linked_existing", "linked_late_jc", "linked_fd", "linked_fdorg")
                    )
                    summary.write(
                        f"| {provider} | {result['status']} | "
                        f"{result['inserted'] if result['inserted'] is not None else '未统计'} | "
                        f"{linked} | {result['rejected_rows']} | "
                        f"{result.get('suspected_duplicates', 0)} | "
                        f"{result.get('held_unbound', 0)} | "
                        f"{calls if calls is not None else '未统计'} | "
                        f"{result.get('remaining_quota', '—')} |\n"
                    )
                    if provider == "apif":
                        write_apif_quota(summary, result)
                    for error in result["errors"]:
                        safe_error = html.escape(error) if provider == "apif" else error
                        summary.write(f"\n- {provider}: {safe_error}\n")
                summary.write("\n次数口径：fd 为成功下载文件数；API 为请求数（含失败请求）。\n")
                summary.write(
                    "\n| 来源 | 欧战赛事 | 本次新增比赛 | 本次新增赛果 | 库内比赛 | 库内赛果 |\n"
                    "| --- | --- | ---: | ---: | ---: | ---: |\n"
                )
                for provider, result in collection.items():
                    for league, counts in result.get("cups", {}).items():
                        summary.write(
                            f"| {provider} | {league} | {counts['matches_added']} | "
                            f"{counts['results_added']} | {counts['matches_after']} | "
                            f"{counts['results_after']} |\n"
                        )
                summary.write(
                    "\n欧战表仅计各来源入库行；链接竞彩计入上表链接数，不覆盖竞彩赛果。\n"
                )
                if backup := collection.get("jc_backup"):
                    summary.write(
                        "\n### 竞彩备用赛程\n\n"
                        f"补入 {backup['inserted']} 场；"
                        f"仍使用备用 {backup['active']} 场；"
                        f"待核 {len(backup['gaps'])} 场；"
                        f"收到官方记录 {len(backup['reconciled'])} 场。\n"
                    )
                    if reason := backup.get("reason"):
                        summary.write(f"\n{html.escape(reason)}。\n")


if __name__ == "__main__":
    main()
