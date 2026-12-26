"""Versioned, additive manifest extension for technical observations (not features)."""

import copy
import hashlib
import json
import math
import re
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

from sqlalchemy import JSON

from zucai.fd_stats_links import fd_link_authorizes, validate_fd_links
from zucai.injuries_archive import check_published
from zucai.injuries_identity import (
    INDEX_FIELDS,
    MATCH_FIELDS,
    binding_side,
    compatible_injury_bindings,
    direct_injury_binding,
    injury_kickoff,
    retained_injury_league_id,
)
from zucai.kickoff_moves import previous_kickoffs
from zucai.sources.base import _atomic_write
from zucai.stats_direct import DirectArchiveIdentity, direct_row_season
from zucai.stats_release import validate_name, validate_tag
from zucai.stats_schema import STATS_COLUMNS, STATS_MODELS
from zucai.stats_scoped_identity import validate_scoped_redirects

LEGACY_ROW_TABLES = ("match_stats", "match_events", "match_lineups")
ROW_TABLES = (*LEGACY_ROW_TABLES, "match_injuries")
INDEX_FILE = "state/apif_fixture_index.jsonl"
ROWS_MANIFEST = "state/stats_rows_manifest.json"
STATS_FILES = {f"state/{name}.jsonl" for name in STATS_COLUMNS}


def manifest_columns(block):
    """T31/T32 receipts stay valid byte-for-byte; T38 adds a versioned table."""
    return {
        k: v for k, v in STATS_COLUMNS.items() if block.get("version") == 3 or k != "match_injuries"
    }


_ID = {table: STATS_COLUMNS[table].index("id") for table in ROW_TABLES}


class RowSnapshot:
    """Hash the exact ordered SQL values, optionally reversing scoped team merges."""

    def __init__(self, tables=ROW_TABLES, *, original_teams=None, allow_nan=True):
        self.encode = json.JSONEncoder(
            ensure_ascii=False, separators=(",", ":"), allow_nan=allow_nan
        ).encode
        self.counts = dict.fromkeys(tables, 0)
        self.max_ids = dict.fromkeys(self.counts)
        self.hashes = {table: hashlib.sha256() for table in self.counts}
        self.original_teams = original_teams or {}

    def add(self, table, values):
        if not isinstance(values, (tuple, list)):
            values = tuple(values)  # Also support sqlite3.Row connections.
        row_id = values[_ID[table]]
        old = self.original_teams.get(table)
        if old and row_id in old:
            columns = STATS_COLUMNS[table]
            values = list(values)
            values[columns.index("team_id")] = old[row_id]
            if table == "match_injuries":
                from zucai.injuries_storage import injury_content_sha256

                values[columns.index("content_sha256")] = injury_content_sha256(
                    json.loads(values[columns.index("raw_value")]),
                    {key: values[columns.index(key)] for key in ("match_id", "team_id", "side")},
                )
        encoded = self.encode(values).encode()
        self.hashes[table].update(encoded)
        self.hashes[table].update(b"\n")
        self.counts[table] += 1
        self.max_ids[table] = row_id
        return encoded

    def result(self):
        return dict(
            counts=self.counts,
            max_ids=self.max_ids,
            sha256={t: h.hexdigest() for t, h in self.hashes.items()},
        )


def row_snapshot(db, tables=ROW_TABLES, *, original_teams=None):
    snapshot = RowSnapshot(tables, original_teams=original_teams)
    present = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table in snapshot.counts:
        if table in present:
            for values in db.execute(
                f"SELECT {','.join(STATS_COLUMNS[table])} FROM {table} ORDER BY id"
            ):
                snapshot.add(table, values)
    return snapshot.result()


def write_rows_manifest(database, block):
    path = Path(database).parent / ROWS_MANIFEST
    path.parent.mkdir(parents=True, exist_ok=True)
    content = (json.dumps(block, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    if not path.exists() or path.read_bytes() != content:
        _atomic_write(path, content)


def read_rows_manifest(database):
    path = Path(database).parent / ROWS_MANIFEST
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


class RowFailures:
    """Keep the first rejection. Only an isolated trial samples more bad rows."""

    def __init__(self, diagnostics):
        self.diagnostics = diagnostics
        self.first = None

    def record(self, table, match_id, row_id, error, *, finish_audit=False):
        if self.diagnostics is None:
            raise error
        if self.first is None:
            self.first = error
        rows = self.diagnostics.setdefault("failed_rows", [])
        if len(rows) < 20:
            rows.append((table, match_id, row_id))
        if len(rows) >= 20 and not finish_audit:
            raise self.first

    def raise_if_failed(self):
        if self.first is not None:
            raise self.first


_SHA256 = re.compile(r"[0-9a-f]{64}")
_TIME_COLUMNS = (
    "captured_utc",
    "available_utc",
    "kickoff_utc",
    "fixture_kickoff_utc",
    "last_captured_utc",
)


@lru_cache(maxsize=4096)
def _check_utc(value):
    try:
        stamp = datetime.fromisoformat(value)
    except (ValueError, TypeError) as exc:
        raise ValueError("技术数据时间无效") from exc
    if stamp.utcoffset() != timedelta(0):
        raise ValueError("技术数据时间必须为明确的 UTC")


def _check_values(table, row, timestamps, objects):
    for key in timestamps:
        if row[key] is not None:
            _check_utc(row[key])
    if not _SHA256.fullmatch(row["raw_sha256"]):
        raise ValueError("技术数据原件哈希无效")
    if not row["raw_location"] or not row["parser_version"]:
        raise ValueError("技术数据原件位置或解析版本缺失")
    for key in objects:
        try:
            # SQLite's NUMERIC affinity may return JSON numbers as int/float.
            raw = row[key]
            value = raw if type(raw) in (int, float) else json.loads(raw)
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError("JSON 数值非有限值")
        except (ValueError, TypeError) as exc:
            raise ValueError("技术数据 JSON 字段无效") from exc
    if table == "match_stats" and row["value"] is not None and not math.isfinite(row["value"]):
        raise ValueError("技术数据数值非有限值")


def _legacy_validator(db, fd_links):
    # Neighboring observations typically share their match and fixture. Keep
    # bounded projections rather than rejoining three full tables for each check.
    direct_identity = None

    @lru_cache(maxsize=4096)
    def match(key):
        return db.execute(
            "SELECT home_team_id,away_team_id,source,counterpart_id FROM matches WHERE match_id=?",
            (key,),
        ).fetchone()

    @lru_cache(maxsize=4096)
    def fixture(key):
        return db.execute(
            "SELECT home_provider_id,away_provider_id,match_id "
            "FROM apif_fixture_index WHERE provider_fixture_id=?",
            (key,),
        ).fetchone()

    @lru_cache(maxsize=4096)
    def known_team(key):
        return db.execute("SELECT 1 FROM teams WHERE id=?", (key,)).fetchone() is not None

    def validate(table, row):
        nonlocal direct_identity
        match_id, fixture_id = row["match_id"], row["provider_fixture_id"]
        game = match(match_id)
        if game is None or not known_team(row["team_id"]) or row["version"] < 1:
            raise ValueError(f"技术数据 {table} 身份、版本或外键校验失败")
        side = 0 if row["side"] == "home" else 1
        mismatch = game[side] != row["team_id"]
        if row["provider"] == "apif":
            index = fixture(fixture_id)
            mismatch = (
                mismatch
                or "+t139-direct:" in row["parser_version"].lower()
                or index is None
                or index[2] != match_id
                or index[side] != row["provider_team_id"]
            )
        if mismatch:
            if direct_row_season(row) is None:
                raise ValueError(f"技术数据 {table} 身份或主客校验失败")
            if direct_identity is None:
                direct_identity = DirectArchiveIdentity(db)
            direct_identity.validate(row)
        if row["provider"] == "fd":
            source, counterpart = game[2:]
            link = fd_links.get(fixture_id)
            legacy = (source == "fd" and fixture_id == match_id) or (
                source == "jc" and counterpart == fixture_id
            )
            if link is None and legacy:
                return
            if (
                source != "jc"
                or link is None
                or not fd_link_authorizes(
                    link,
                    match_id=match_id,
                    raw_sha256=row["raw_sha256"],
                    raw_location=row["raw_location"],
                    captured_utc=row["captured_utc"],
                )
            ):
                raise ValueError(f"技术数据 {table} fd 身份或原件证据校验失败")

    return validate


def check_stats(db, *, rows=True, diagnostics=None, visit=None):
    """Run every check before publication. Consumers share the ordered SQL scan."""
    failures = RowFailures(diagnostics)
    validate = _legacy_validator(db, validate_fd_links(db))
    # T204 reports malformed values before any identity rejection, even
    # when an earlier row has a bad binding. Defer at most one sample.
    identity_errors = []
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    present = tables & STATS_COLUMNS.keys()
    if not present:
        return False
    if present not in (STATS_COLUMNS.keys(), STATS_COLUMNS.keys() - {"match_injuries"}):
        raise ValueError("技术数据表不完整")
    for model in STATS_MODELS if rows else STATS_MODELS[:1]:
        table = model.__tablename__
        if table not in present:
            continue
        columns = STATS_COLUMNS[table]
        timestamps = tuple(key for key in _TIME_COLUMNS if key in columns)
        objects = tuple(c.name for c in model.__table__.columns if isinstance(c.type, JSON))
        order = " ORDER BY id" if table in ROW_TABLES else ""
        for values in db.execute(f"SELECT {','.join(columns)} FROM {table}{order}"):
            row = dict(zip(columns, values, strict=True))
            try:
                _check_values(table, row, timestamps, objects)
            except (ValueError, TypeError) as exc:
                failures.record(
                    table, row["match_id"], row.get("id", row.get("provider_fixture_id")), exc
                )
                continue
            if table in LEGACY_ROW_TABLES and len(identity_errors) < 20:
                try:
                    validate(table, row)
                except (ValueError, TypeError) as exc:
                    identity_errors.append((table, row["match_id"], row["id"], exc))
                    continue
            if visit is not None and table in ROW_TABLES and not identity_errors:
                visit(table, values, row)
    failures.raise_if_failed()
    for error in identity_errors:
        failures.record(*error)
    failures.raise_if_failed()
    if rows and "match_injuries" in present:
        check_injuries(db, diagnostics=diagnostics)
    for fixture_id, match_id in db.execute("""
        SELECT i.provider_fixture_id,i.match_id
        FROM apif_fixture_index i JOIN matches m USING(match_id)
        WHERE i.home_team_id<>m.home_team_id OR i.away_team_id<>m.away_team_id
        OR i.league<>m.league OR abs(julianday(i.kickoff_utc)-julianday(m.kickoff_utc))>0.125
        LIMIT 20"""):
        failures.record(
            "apif_fixture_index",
            match_id,
            fixture_id,
            ValueError("技术数据索引身份或开球时间校验失败"),
        )
    failures.raise_if_failed()
    return True


def check_injuries(db, *, diagnostics=None):
    """Unlinked injuries are retained; partial or inconsistent links are rejected."""
    failures = RowFailures(diagnostics)
    for row_id, match_id in db.execute("""SELECT r.id,r.match_id FROM match_injuries r
        LEFT JOIN matches m ON m.match_id=r.match_id
        WHERE r.version < 1 OR r.provider <> 'apif'
        OR r.captured_day <> substr(r.captured_utc,1,10)
        OR r.last_captured_utc < r.captured_utc
        OR length(r.content_sha256)<>64 OR r.record_key=''
        OR (r.match_id IS NULL) <> (r.team_id IS NULL)
        OR (r.match_id IS NOT NULL AND (m.match_id IS NULL OR r.provider_team_id IS NULL
            OR r.side IS NULL OR r.league<>m.league
            OR NOT ((r.side='home' AND r.team_id=m.home_team_id)
                OR (r.side='away' AND r.team_id=m.away_team_id))))
        OR r.captured_before_kickoff <> (julianday(r.captured_utc)<julianday(r.fixture_kickoff_utc))
        OR r.availability_basis NOT IN ('captured','backfilled')
        OR (r.availability_basis='backfilled' AND r.available_utc IS NOT NULL)
        OR (r.availability_basis='captured' AND (r.available_utc IS NULL
            OR r.available_utc<>r.captured_utc
            OR julianday(r.captured_utc)>=julianday(r.fixture_kickoff_utc)))
        LIMIT 20"""):
        failures.record(
            "match_injuries", match_id, row_id, ValueError("伤停身份、版本或可知时间校验失败")
        )
    failures.raise_if_failed()
    previous = previous_kickoffs(db)
    _check_direct_injuries(db, failures, previous)
    failures.raise_if_failed()


def _former_injury_binding(match, index, evidence):
    # Published injuries stay on the cancelled match. Once this archive is written
    # the old reader cannot restore it, so fix forward instead of reverting T210-2.
    if not index or index["match_id"] == match["match_id"]:
        return None
    proof = json.loads(evidence)
    moves = proof.get("repoints") if isinstance(proof, dict) else None
    if not isinstance(moves, list) or not any(
        isinstance(move, dict) and move.get("from_match_id") == match["match_id"] for move in moves
    ):
        return None
    if any(index[k] != match[k] for k in ("home_team_id", "away_team_id", "league")):
        raise ValueError("改指向以前的伤停赛事或主客不符")
    return dict(index, match_id=match["match_id"], kickoff_utc=match["kickoff_utc"])


def _check_direct_injuries(db, failures, previous):
    matches = ",".join(f"m.{key}" for key in MATCH_FIELDS)
    direct = db.execute(f"""
        SELECT {matches},r.id,r.provider_fixture_id,r.provider_season,r.fixture_kickoff_utc,
            r.provider_team_id,r.side,r.raw_value
        FROM match_injuries r JOIN matches m ON m.match_id=r.match_id
        LEFT JOIN apif_fixture_index i ON i.provider_fixture_id=r.provider_fixture_id
        WHERE i.provider_fixture_id IS NULL OR r.match_id<>i.match_id OR r.league<>i.league
        OR r.provider_season<>i.season
        OR abs(julianday(r.fixture_kickoff_utc)-julianday(i.kickoff_utc))>0.125
        OR abs(julianday(r.fixture_kickoff_utc)-julianday(m.kickoff_utc))>0.125
        OR NOT ((r.side='home' AND r.provider_team_id=i.home_provider_id
                AND r.team_id=i.home_team_id)
            OR (r.side='away' AND r.provider_team_id=i.away_provider_id
                AND r.team_id=i.away_team_id))
    """)
    identity, checked = None, {}
    for values in direct:
        match = dict(zip(MATCH_FIELDS, values[: len(MATCH_FIELDS)], strict=True))
        row_id, fixture, season, kickoff, team, side, raw = values[len(MATCH_FIELDS) :]
        match_id = match["match_id"]
        try:
            if identity is None:
                identity = DirectArchiveIdentity(db)
            recorded = identity.seasons.get(f"apif:{fixture}", identity.seasons.get(match_id))
            league_id = retained_injury_league_id(json.loads(raw), fixture, season, kickoff, team)
            if not injury_kickoff(
                match["kickoff_utc"],
                kickoff,
                previous.get(match_id, ()),
                league_id=league_id,
                season=season,
                recorded_season=recorded,
            ):
                raise ValueError("伤停身份、版本或可知时间校验失败")
            key = match_id, fixture
            if key not in checked:
                row = db.execute(
                    f"SELECT {','.join(INDEX_FIELDS)},evidence FROM apif_fixture_index "
                    "WHERE provider_fixture_id=?",
                    (fixture,),
                ).fetchone()
                index = dict(zip(INDEX_FIELDS, row[:-1], strict=True)) if row else None
                binding = _former_injury_binding(match, index, row[-1]) if row else None
                if index and index["match_id"] == match_id and match_id in previous:
                    # The index can follow a match without changing its raw injury pages.
                    # Verify both team bindings even on this historical path.
                    if any(
                        index[k] != match[k] for k in ("league", "home_team_id", "away_team_id")
                    ):
                        raise ValueError("改期伤停与比赛赛事或主客不符")
                    binding = index
                if binding is None:
                    binding = direct_injury_binding(match, identity.teams, recorded)
                    if binding is None or (
                        index is not None and not compatible_injury_bindings(binding, index)
                    ):
                        raise ValueError("直连伤停与比赛身份或索引校验失败")
                checked[key] = binding
            binding = checked[key]
            expected, _ = binding_side(
                binding,
                league=match["league"],
                league_id=league_id,
                season=season,
                recorded_season=recorded,
                kickoff=kickoff,
                team=team,
                previous=previous.get(match_id, ()),
            )
            if expected is None or side != expected or binding["provider_fixture_id"] != fixture:
                raise ValueError("直连伤停与比赛身份、主客或时段校验失败")
        except (ValueError, TypeError) as exc:
            failures.record("match_injuries", match_id, row_id, exc)


def export_stats(db, archive, source=None):
    present = check_stats(db, rows=False)
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if (
        "match_half_stats" in tables
        and db.execute("SELECT 1 FROM match_half_stats LIMIT 1").fetchone()
    ):
        # T75 step A stores half-time rows locally only; refuse to drop them silently.
        raise ValueError("半场统计行尚未纳入归档（T75 步骤 B），不能导出含半场行的数据库")
    block = read_rows_manifest(source) if source is not None else None
    counts = {
        table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        if present and table in tables
        else 0
        for table in STATS_COLUMNS
    }
    if any(counts[t] for t in ROW_TABLES):
        snapshot = block.get("snapshot") if block else None
        actual = RowSnapshot(snapshot["counts"] if snapshot else ())

        def visit(table, values, row):
            if table in actual.counts:
                actual.add(table, values)

        check_stats(db, visit=visit)
        if (
            snapshot is None
            or snapshot != actual.result()
            or (counts["match_injuries"] and "match_injuries" not in snapshot["counts"])
        ):
            raise ValueError(
                "技术数据行尚未发布；先 restore_rows 恢复全部历史行，"
                "再 publish_rows 发布 Release 分片"
            )
    if block is None:
        block = {
            "version": 3,
            "columns": {k: list(v) for k, v in STATS_COLUMNS.items()},
            "counts": counts,
            "row_shards": [],
            "raw_archives": [],
        }
    else:
        block = copy.deepcopy(block)
        validate_stats_manifest({"technical_data": block, "files": {INDEX_FILE: ""}})
        block["counts"]["apif_fixture_index"] = counts["apif_fixture_index"]
    if source is not None:
        check_published(Path(source).parent, block)
    target = archive / INDEX_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="\n") as stream:
        if present:
            columns = STATS_COLUMNS["apif_fixture_index"]
            for row in db.execute(f"SELECT {','.join(columns)} FROM apif_fixture_index ORDER BY 1"):
                stream.write(
                    json.dumps(list(row), ensure_ascii=False, separators=(",", ":")) + "\n"
                )
    # Keep a hash-listed descriptor copy alongside the feed, even for an empty DB.
    write_rows_manifest(archive / "placeholder.db", block)
    return block


def validate_asset(asset):
    if not isinstance(asset, dict):
        raise ValueError("技术数据 Release 描述无效")
    validate_tag(asset.get("tag"))
    validate_name(asset.get("name"))
    if (
        not isinstance(asset.get("sha256"), str)
        or not re.fullmatch(r"[0-9a-f]{64}", asset["sha256"])
        or type(asset.get("size")) is not int
        or asset["size"] < 0
    ):
        raise ValueError("技术数据 Release 哈希或大小无效")


def validate_stats_manifest(meta):
    block = meta.get("technical_data")
    present = STATS_FILES.intersection(meta["files"])
    if block is None and not present:
        return
    if (
        not isinstance(block, dict)
        or block.get("version") not in (1, 2, 3)
        or block.get("columns") != {k: list(v) for k, v in manifest_columns(block).items()}
        or set(block.get("counts", {})) != manifest_columns(block).keys()
        or any(type(v) is not int or v < 0 for v in block["counts"].values())
    ):
        raise ValueError("技术数据 manifest 字段、文件或行数清单不完整")
    if block["version"] == 1:
        if present != {f"state/{t}.jsonl" for t in manifest_columns(block)}:
            raise ValueError("技术数据 manifest 文件不完整")
        return
    if (
        present != {INDEX_FILE}
        or not isinstance(block.get("row_shards"), list)
        or not isinstance(block.get("raw_archives"), list)
    ):
        raise ValueError("技术数据外部分片文件清单不完整")
    row_tables = tuple(t for t in manifest_columns(block) if t != "apif_fixture_index")
    totals = dict.fromkeys(row_tables, 0)
    seen = set()
    for shard in block["row_shards"]:
        validate_asset(shard)
        key = (shard["tag"], shard["name"])
        if key in seen:
            raise ValueError("技术数据分片重复")
        seen.add(key)
        if (
            not isinstance(shard.get("league"), str)
            or not shard["league"]
            or not isinstance(shard.get("provider_season"), str)
            or not re.fullmatch(r"[0-9]{4}", shard["provider_season"])
            or set(shard.get("counts", {})) != set(row_tables)
            or any(type(n) is not int or n < 0 for n in shard["counts"].values())
            or type(shard.get("rows")) is not int
            or shard["rows"] != sum(shard["counts"].values())
        ):
            raise ValueError("技术数据分片范围或行数无效")
        for table in row_tables:
            totals[table] += shard["counts"][table]
    if any(totals[t] != block["counts"][t] for t in row_tables):
        raise ValueError("技术数据分片行数清单不符")
    receipts = block.get("injury_receipts", [])
    if not isinstance(receipts, list) or (block["version"] != 3 and receipts):
        raise ValueError("伤停回执资产清单无效")
    paths = set()
    for asset in receipts:
        validate_asset(asset)
        expected = f"state/injuries_captures/{asset['sha256']}.json.gz"
        if asset.get("relative_path") != expected or expected in paths or asset["size"] == 0:
            raise ValueError("伤停回执路径、大小或重复描述无效")
        paths.add(expected)
    validate_scoped_redirects(block.get("scoped_identity_redirects", []))
    for asset in block["raw_archives"]:
        validate_asset(asset)
        if "checksum_asset" in asset:
            validate_asset(asset["checksum_asset"])
    if "checksum_asset" in block and (block["checksum_asset"] is not None or block["row_shards"]):
        validate_asset(block["checksum_asset"])


def restore_stats(db, archive, meta):
    validate_stats_manifest(meta)
    if "technical_data" not in meta:
        return
    block = meta["technical_data"]
    if block["version"] in (2, 3):
        if (
            ROWS_MANIFEST not in meta["files"]
            or json.loads((archive / ROWS_MANIFEST).read_text(encoding="utf-8")) != block
        ):
            raise ValueError("技术数据外部分片持久清单与 manifest 不符")
    tables = manifest_columns(block) if block["version"] == 1 else ("apif_fixture_index",)
    for table in tables:
        columns = STATS_COLUMNS[table]
        with (archive / f"state/{table}.jsonl").open(encoding="utf-8") as stream:
            db.executemany(
                f"INSERT INTO {table} ({','.join(columns)}) "
                f"VALUES ({','.join('?' for _ in columns)})",
                (json.loads(line) for line in stream),
            )
        if db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] != block["counts"][table]:
            raise ValueError(f"技术数据 {table} 行数校验失败")
    check_stats(db, rows=block["version"] == 1)
