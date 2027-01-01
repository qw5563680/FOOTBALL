"""Stream immutable compressed row snapshots, then restore atomically with original IDs."""

import hashlib
import io
import json
import logging
import os
import re
import sqlite3
from collections import Counter
from contextlib import ExitStack, closing
from functools import wraps
from itertools import groupby, islice
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import zstandard

from zucai.injuries_archive import install_receipts, prepare_receipts, publish_receipts
from zucai.injuries_storage import injury_content_sha256, valid_followup_attachment
from zucai.stats_archive import (
    INDEX_FILE,
    ROW_TABLES,
    RowFailures,
    RowSnapshot,
    check_stats,
    read_rows_manifest,
    validate_stats_manifest,
    write_rows_manifest,
)
from zucai.stats_audit import iter_audit
from zucai.stats_direct import direct_row_season
from zucai.stats_failures import SCOPED_AUDIT, ScopedIdentityRedirectError
from zucai.stats_identity import approved_fd_merges, verify_fd_redirect
from zucai.stats_release import (
    fetch,
    keep_uploaded,
    sha256,
    upload_checksums,
    upload_verified,
    validate_name,
    validate_tag,
)
from zucai.stats_schema import STATS_COLUMNS
from zucai.stats_scoped_identity import ScopedRedirects

LOG = logging.getLogger(__name__)
_BATCH = 512
_COLUMNS = {k: list(STATS_COLUMNS[k]) for k in ROW_TABLES}
_PREFIXES = {
    table: json.dumps({"table": table, "columns": columns}, separators=(",", ":"))[:-1] + ',"row":'
    for table, columns in _COLUMNS.items()
}
_ROW_STARTS = tuple((table, prefix + "[") for table, prefix in _PREFIXES.items())
_DECODE = json.JSONDecoder().raw_decode


def _timed(function):
    @wraps(function)
    def measured(*args, **kwargs):
        started = perf_counter()
        LOG.info("%s 开始", function.__name__)
        result = "失败"
        try:
            value = function(*args, **kwargs)
            result = "成功"
            return value
        finally:
            LOG.info(
                "%s 结束（%s），用时 %.3f 秒", function.__name__, result, perf_counter() - started
            )

    return measured


def _manifest(database, archive):
    document, path = {}, None
    if archive is None:
        block = read_rows_manifest(database)
    else:
        path = Path(archive)
        if path.is_dir():
            path = path / "feed_manifest.json"
        document = json.loads(path.read_text(encoding="utf-8"))
        block = document.get("technical_data", document)
    if block is None:
        raise ValueError("缺少技术数据分片清单；请先恢复 feeds 归档")
    if block.get("version") not in (2, 3):
        raise ValueError("restore-rows 需要 technical_data version 2/3 外部分片清单")
    validate_stats_manifest({"technical_data": block, "files": {INDEX_FILE: ""}})
    return block, path, document.get("files")


def _fd_seasons(database):
    result = {}
    path = Path(database).parent / "state/audit/stats_ingest_audit.csv"
    for row in iter_audit(path):
        if row.get("endpoint") == "csv" and re.fullmatch(r"[0-9]{4}", row.get("season", "")):
            result[row["raw_sha256"]] = row["season"]
    return result


def _scope(db, table, values, fd_seasons, cache):
    if table == "match_injuries":
        # Unlinked injury rows still belong to their explicit provider scope.
        return values["league"], str(values["provider_season"])
    key = (
        values["match_id"],
        values["provider"],
        values["provider_fixture_id"],
        values["raw_sha256"],
    )
    if key not in cache:
        match = db.execute(
            "SELECT league,kickoff_utc FROM matches WHERE match_id=?", (values["match_id"],)
        ).fetchone()
        if match is None:
            raise ValueError("技术数据分片比赛身份不存在")
        if values["provider"] == "apif":
            direct_season = direct_row_season(values)
            if direct_season is not None:
                # check_stats verifies the retained match and provider-side IDs.
                season = str(direct_season)
            else:
                index = db.execute(
                    "SELECT season FROM apif_fixture_index "
                    "WHERE provider_fixture_id=? AND match_id=?",
                    (values["provider_fixture_id"], values["match_id"]),
                ).fetchone()
                if index is None:
                    raise ValueError("技术数据分片索引身份不存在")
                season = str(index[0])
        elif values["provider"] == "fd":
            season = fd_seasons.get(values["raw_sha256"])
            if season is None:
                # Legacy T31 rows predate receipts. The nine fd main leagues use July-year seasons.
                year = int(match[1][:4]) - (int(match[1][5:7]) < 7)
                season = f"{year % 100:02d}{(year + 1) % 100:02d}"
        else:
            raise ValueError("技术数据分片供应商身份无效")
        cache[key] = (match[0], season)
    return cache[key]


def _decode_row(line):
    # Our writer repeats an identical table and columns array on every line.
    # Match all its bytes before decoding the SQL values at their exact offset.
    for table, start in _ROW_STARTS:
        if line.startswith(start):
            row, end = _DECODE(line, len(start) - 1)
            if line[end:] in ("}\n", "}"):
                return table, row
            break
    # Older or externally produced shards may use different key order or spacing.
    entry = json.loads(line)
    table = entry.get("table")
    if table not in _COLUMNS or entry.get("columns") != _COLUMNS[table]:
        raise ValueError("技术数据分片表、字段或行格式无效")
    return table, entry.get("row")


def _read_shard(compressed, shard, diagnostics):
    """Yield SQL values once. The caller stages writes until all counts match."""
    counts = dict.fromkeys(shard["counts"], 0)
    failures = RowFailures(diagnostics)
    try:
        with (
            compressed.open("rb") as source,
            zstandard.ZstdDecompressor().stream_reader(source) as reader,
            io.TextIOWrapper(reader, encoding="utf-8") as stream,
        ):
            for line in stream:
                table, row = _decode_row(line)
                if (
                    table not in counts
                    or not isinstance(row, list)
                    or len(row) != len(_COLUMNS[table])
                ):
                    raise ValueError("技术数据分片表、字段或行格式无效")
                values = dict(zip(STATS_COLUMNS[table], row, strict=True))
                counts[table] += 1
                if (
                    type(values["id"]) is not int
                    or values["id"] < 1
                    or type(values["version"]) is not int
                    or values["version"] < 1
                ):
                    failures.record(
                        table,
                        values["match_id"],
                        values["id"],
                        ValueError("技术数据分片行 ID 或版本无效"),
                    )
                elif any(type(value) in (dict, list) for value in row):
                    failures.record(
                        table,
                        values["match_id"],
                        values["id"],
                        ValueError("技术数据分片必须保留 SQL 原值"),
                    )
                else:
                    yield table, row, values
    except (
        zstandard.ZstdError,
        UnicodeError,
        json.JSONDecodeError,
        AttributeError,
        TypeError,
    ) as exc:
        raise ValueError("技术数据分片解压或 JSON 校验失败") from exc
    failures.raise_if_failed()
    if counts != shard["counts"] or sum(counts.values()) != shard["rows"]:
        raise ValueError("技术数据分片行数校验失败")


def _download_shards(block, directory, release, tag=None, *, shard_cache=None, diagnostics=None):
    cache = Path(shard_cache) if shard_cache is not None else None
    if cache is not None:
        cache.mkdir(parents=True, exist_ok=True)
    shards, missing = [], {}
    for index, shard in enumerate(block["row_shards"]):
        if tag is not None and shard["tag"] != tag:
            continue
        # Equal digests must not send two writers to the same path. A cache keeps one copy,
        # while a temporary shard is deleted after each use and needs its own path.
        compressed = (
            cache / f"{shard['sha256']}.jsonl.zst"
            if cache is not None
            else directory / f"{index}.jsonl.zst"
        )
        shards.append((shard, compressed))
        if cache is None or not compressed.exists():
            missing.setdefault(
                compressed, (shard["tag"], shard["name"], compressed, shard["sha256"])
            )
    with closing(fetch(release, list(missing.values()))) as downloads:
        for shard, compressed in shards:
            if diagnostics is not None:
                diagnostics["asset"] = (shard["tag"], shard["name"])
            if compressed in missing:
                next(downloads)
                del missing[compressed]
            if compressed.stat().st_size != shard["size"] or sha256(compressed) != shard["sha256"]:
                raise ValueError("技术数据分片 SHA256 或大小校验失败")
            yield shard, _read_shard(compressed, shard, diagnostics)
            if cache is None:
                compressed.unlink()
    if tag is not None and not shards:
        raise ValueError(f"技术数据清单没有 Release {tag}")
    if diagnostics is not None:
        diagnostics.pop("asset", None)


def _identity_redirects(db, previous):
    """Check each redirect against its formal fd authority and stored team identity."""
    redirects = previous.get("identity_redirects", [])
    if not isinstance(redirects, list):
        raise ValueError("球队身份 redirect 批准清单无效")
    result = {}
    seen = set()
    approved = approved_fd_merges() if redirects else {}
    for item in redirects:
        if (
            not isinstance(item, dict)
            or type(item.get("old_team_id")) is not int
            or type(item.get("new_team_id")) is not int
            or item["old_team_id"] < 1
            or item["new_team_id"] < 1
            or item["old_team_id"] == item["new_team_id"]
            or item["old_team_id"] in seen
        ):
            raise ValueError("球队身份 redirect 缺少有效的批准记录")
        old_id = item["old_team_id"]
        seen.add(old_id)
        # Existing T32 snapshots stored this one approved pair without name/scope fields.
        legacy = set(item) == {"old_team_id", "new_team_id", "approval_url"}
        source = "Den Haag" if legacy else item.get("source_name")
        old = db.execute("SELECT name FROM teams WHERE id=?", (old_id,)).fetchone()
        if old is not None and isinstance(source, str) and source and old != (source,):
            # SQLite reused the ID. Leave any old shard rows unchanged for the ID check.
            LOG.info("旧球队编号 %s 已发给 %s，去掉旧的换号记录", old_id, old[0])
            continue
        if item.get("kind") == "automatic_fd_name":
            verify_fd_redirect(db, item)
            result[old_id] = item["new_team_id"]
            continue
        league = "荷甲" if legacy else item.get("league")
        canonical = "海牙" if legacy else item.get("canonical")
        entry = approved.get((league, source))
        if (
            entry is None
            or canonical != entry["canonical"]
            or item.get("approval_url") != entry["approval_pr"]
        ):
            raise ValueError("球队身份 redirect 不在正式 fd 名称批准清单")
        new = db.execute("SELECT name FROM teams WHERE id=?", (item["new_team_id"],)).fetchone()
        if new != (canonical,):
            raise ValueError("球队身份 redirect 与已批准的 fd 名称对不一致")
        result[old_id] = item["new_team_id"]
    return result


def _redirect(table, row, values, shard, scoped, redirects, diagnostics):
    columns = STATS_COLUMNS[table]
    old = values["team_id"]
    if old in redirects:
        row[columns.index("team_id")] = redirects[old]
        return
    revised = scoped.team_for(table, values)
    if revised is None:
        return
    if diagnostics is not None:
        key = (shard["league"], str(values["provider_team_id"]), str(old))
        diagnostics.setdefault("merged_technical", {}).setdefault(
            key, dict.fromkeys(ROW_TABLES, 0)
        )[table] += 1
    if table == "match_injuries":
        raw = json.loads(values["raw_value"])
        identity = {key: values[key] for key in ("match_id", "team_id", "side")}
        if values["content_sha256"] != injury_content_sha256(raw, identity):
            raise ValueError("并队前伤停内容校验失败")
        row[columns.index("content_sha256")] = injury_content_sha256(
            raw, dict(identity, team_id=revised)
        )
    row[columns.index("team_id")] = revised


def _verify_existing(table, expected, existing, verify_only, period_relabel):
    if verify_only and table == "match_injuries":
        columns = STATS_COLUMNS[table]
        last = columns.index("last_captured_utc")
        if existing[last] >= expected[last]:
            expected[last] = existing[last]
        if list(existing) != expected and valid_followup_attachment(
            dict(zip(columns, expected, strict=True)), dict(zip(columns, existing, strict=True))
        ):
            # check_stats authenticates the updated attachment before publication.
            return
    if list(existing) != expected and not (
        verify_only
        and period_relabel is not None
        and period_relabel.authorizes(table, expected, existing)
    ):
        raise ValueError("技术数据行 ID 冲突；先在仅恢复索引的数据库恢复全部历史 snapshot")


def _audit_team(shard, table, values, matches, scoped, diagnostics):
    teams = matches.get(values["match_id"])
    old = values["team_id"]
    if not teams or old is None or values["side"] not in {"home", "away"}:
        return
    current = teams[values["side"] == "away"]
    if old == current:
        return
    try:
        if scoped.team_for(table, values) == current:
            return
    except ScopedIdentityRedirectError:
        pass
    counts = diagnostics.setdefault("team_rows", Counter())
    counts[shard["tag"], shard["name"], old, current] += 1


def _mark_seen(pages, row_id):
    # IDs are usually dense. Sparse pages also handle a high, isolated ID
    # without allocating a vector up to its value.
    page, offset = divmod(row_id, 256)
    bits = pages.get(page, 0)
    mask = 1 << offset
    if bits & mask:
        raise ValueError("技术数据分片重复行 ID")
    pages[page] = bits | mask


def _apply(
    db,
    prepared,
    database,
    *,
    scoped,
    verify_only=False,
    redirects=None,
    diagnostics=None,
    period_relabel=None,
    team_corrections=None,
    fd_seasons=None,
):
    failures = RowFailures(diagnostics)
    inserted = dict.fromkeys(ROW_TABLES, 0)
    if fd_seasons is None:
        fd_seasons = _fd_seasons(database)
    seen = {table: {} for table in ROW_TABLES}
    redirects = redirects or {}
    occupied = {
        table
        for table in ROW_TABLES
        if verify_only or db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
    }
    if diagnostics is not None:
        matches = {
            m: (h, a)
            for m, h, a in db.execute("SELECT match_id,home_team_id,away_team_id FROM matches")
        }
    for shard, stream in prepared:
        cache = {}
        scope = (shard["league"], shard["provider_season"])
        for table, items in groupby(stream, key=lambda item: item[0]):
            columns = STATS_COLUMNS[table]
            names = ",".join(columns)
            insert = f"INSERT INTO {table} ({names}) VALUES ({','.join('?' for _ in columns)})"
            id_pos = columns.index("id")
            while batch := list(islice(items, _BATCH)):
                existing = {}
                if table in occupied:
                    ids = [row[id_pos] for _, row, _ in batch]
                    marks = ",".join("?" for _ in ids)
                    existing = {
                        item[id_pos]: item
                        for item in db.execute(
                            f"SELECT {names} FROM {table} WHERE id IN ({marks})", ids
                        )
                    }
                pending = []
                for _, row, values in batch:
                    row_id = values["id"]
                    if diagnostics is not None:
                        try:
                            _audit_team(shard, table, values, matches, scoped, diagnostics)
                        except Exception as exc:
                            diagnostics["audit_error"] = f"{type(exc).__name__}: {exc}"
                        if len(diagnostics.get("failed_rows", ())) >= 20:
                            continue  # Still count unmatched teams across *all* assets.
                    try:
                        _mark_seen(seen[table], row_id)
                        if _scope(db, table, values, fd_seasons, cache) != scope:
                            raise ValueError("技术数据分片联赛、供应商赛季或身份校验失败")
                        if team_corrections and (new := team_corrections.corrected(table, row)):
                            row[:] = new
                        else:
                            _redirect(table, row, values, shard, scoped, redirects, diagnostics)
                        if row_id in existing:
                            _verify_existing(
                                table, row, existing[row_id], verify_only, period_relabel
                            )
                        elif verify_only:
                            raise ValueError(
                                "技术数据历史 snapshot 不完整；必须先恢复全部历史分片后再发布"
                            )
                        elif diagnostics is not None:
                            # Keep SQLite rejections attributable to individual trial rows.
                            db.execute(insert, row)
                            inserted[table] += 1
                        else:
                            pending.append(row)
                    except (ValueError, TypeError, sqlite3.IntegrityError) as exc:
                        failures.record(table, values["match_id"], row_id, exc, finish_audit=True)
                if pending:
                    db.executemany(insert, pending)
                    inserted[table] += len(pending)
    failures.raise_if_failed()
    return inserted


@_timed
def restore_rows(
    database,
    archive=None,
    *,
    release,
    tag=None,
    shard_cache=None,
    scoped_audit=None,
    scoped_snapshot=None,
    diagnostics=None,
):
    """Stream into a private database and replace only after all checks pass."""
    database = Path(database)
    if not database.is_file():
        raise ValueError("restore-rows 需要已有 feeds 数据库")
    if tag is not None:
        validate_tag(tag)
    block, feed_path, files = _manifest(database, archive)
    audit_sha = None
    if isinstance(files, dict) and feed_path is not None:
        if SCOPED_AUDIT in files:
            audit_sha = files[SCOPED_AUDIT]
            scoped_audit = feed_path.parent / SCOPED_AUDIT
        else:
            # A stale copied audit cannot authorize anything in a different feed edition.
            scoped_audit = False
    transformed = None
    with (
        TemporaryDirectory(prefix="stats-restore-", dir=database.parent) as temporary,
        # A row that fails its check leaves files on their way. End them before their folder goes.
        closing(
            _download_shards(
                block,
                Path(temporary),
                release,
                tag,
                shard_cache=shard_cache,
                diagnostics=diagnostics,
            )
        ) as prepared,
    ):
        directory = Path(temporary)
        receipts = prepare_receipts(database.parent, block, directory, release)
        staged = directory / "rows.db"
        with sqlite3.connect(database) as source, sqlite3.connect(staged) as db:
            source.backup(db)
        from zucai.db import get_engine
        from zucai.stats_schema import migrate_stats

        engine = get_engine(staged)
        try:
            migrate_stats(engine)
        finally:
            engine.dispose()
        with sqlite3.connect(staged) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA cache_size=-131072")
            db.execute("BEGIN IMMEDIATE")
            scoped = ScopedRedirects(
                db, database, scoped_audit=scoped_audit, audit_sha256=audit_sha
            )
            result = _apply(db, prepared, database, scoped=scoped, diagnostics=diagnostics)
            expected = block.get("snapshot") if tag is None else None
            tables = expected["counts"] if expected is not None else ROW_TABLES
            original = RowSnapshot(tables, original_teams=scoped.original_teams)
            current = (
                RowSnapshot(tables)
                if scoped_snapshot is not None and scoped.original_teams
                else None
            )
            counts = dict.fromkeys(ROW_TABLES, 0)

            def visit(table, values, row):
                counts[table] += 1
                if table in original.counts:
                    if expected is not None:
                        original.add(table, values)
                    if current is not None:
                        current.add(table, values)

            check_stats(db, diagnostics=diagnostics, visit=visit)
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("技术数据分片外键校验失败")
            if tag is None and any(counts[t] != block["counts"].get(t, 0) for t in ROW_TABLES):
                raise ValueError("技术数据恢复后总行数不符；请使用只含索引的 feeds 数据库")
            if expected is not None and original.result() != expected:
                raise ValueError("技术数据恢复 snapshot 哈希或版本校验失败")
            if current is not None:
                transformed = current.result()
            db.commit()
        install_receipts(receipts)
        write_rows_manifest(database, block)
        with sqlite3.connect(database) as source:
            migrated = not source.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='match_injuries'"
            ).fetchone()
        if any(result.values()) or migrated:
            os.replace(staged, database)
        if transformed is not None:
            scoped_snapshot.update(transformed)
    return result


@_timed
def publish_rows(
    database,
    out,
    *,
    release,
    tag,
    run_id,
    previous=None,
    raw_archives=(),
    shard_cache=None,
    period_relabel=None,
    team_corrections=None,
):
    """Publish a full-history snapshot; no prior row may disappear or change its ID."""
    database, out = Path(database), Path(out)
    if not database.is_file():
        raise ValueError("publish_rows 需要已有 feeds 数据库")
    validate_tag(tag)
    validate_name(run_id)
    previous = previous if previous is not None else read_rows_manifest(database)
    if previous is not None and "technical_data" in previous:
        previous = previous["technical_data"]
    if previous is not None:
        validate_stats_manifest({"technical_data": previous, "files": {INDEX_FILE: ""}})
    out.mkdir(parents=True, exist_ok=True)
    with (
        sqlite3.connect(database) as db,
        TemporaryDirectory(prefix="stats-publish-", dir=out) as temporary,
    ):
        db.execute("PRAGMA cache_size=-131072")
        db.execute("BEGIN")
        redirects = _identity_redirects(db, previous or {})
        scoped = ScopedRedirects(db, database)
        fd_seasons = _fd_seasons(database)
        cache, groups = {}, {}
        snapshot_rows = RowSnapshot(allow_nan=False)
        # Share the exact compact row encoding between JSONL and the ordered snapshot.
        prefixes = {table: prefix.encode() for table, prefix in _PREFIXES.items()}
        with ExitStack() as stack:

            def write_row(table, values, row):
                scope = _scope(db, table, row, fd_seasons, cache)
                if scope not in groups:
                    compressed = Path(temporary) / f"shard-{len(groups)}.zst"
                    target = stack.enter_context(compressed.open("wb"))
                    stream = stack.enter_context(
                        zstandard.ZstdCompressor(level=3).stream_writer(target)
                    )
                    groups[scope] = (compressed, stream, dict.fromkeys(ROW_TABLES, 0))
                _, stream, counts = groups[scope]
                counts[table] += 1
                stream.write(prefixes[table] + snapshot_rows.add(table, values) + b"}\n")

            check_stats(db, visit=write_row)
        snapshot = snapshot_rows.result()
        earlier = {}
        for shard in (previous or {}).get("row_shards", ()):
            earlier.setdefault((shard["league"], shard["provider_season"]), []).append(shard)
        built = []
        unchanged = set()
        for (league, season), (compressed, _stream, counts) in sorted(groups.items()):
            slug = re.sub(r"[^a-zA-Z0-9-]", "", league) or "league"
            slug += "-" + hashlib.sha256(league.encode()).hexdigest()[:8]
            digest = sha256(compressed)
            name = f"stats-rows-{slug}-{season}-{digest[:16]}.jsonl.zst"
            metadata = dict(
                league=league, provider_season=season, rows=sum(counts.values()), counts=counts
            )
            expected = dict(name=name, size=compressed.stat().st_size, sha256=digest, **metadata)
            asset = next(
                (
                    shard
                    for shard in earlier.get((league, season), ())
                    if all(shard[field] == value for field, value in expected.items())
                ),
                None,
            )
            built.append((asset, compressed, name, metadata))
            if asset is not None and team_corrections is None:
                # The manifest guarantees a unique (tag, name) for each published shard.
                unchanged.add((asset["tag"], asset["name"]))
        if earlier:
            with closing(
                _download_shards(previous, Path(temporary), release, shard_cache=shard_cache)
            ) as prepared:
                # Each file passes the size and hash checks before we skip its lazy row stream.
                to_verify = (
                    (shard, stream)
                    for shard, stream in prepared
                    if (shard["tag"], shard["name"]) not in unchanged
                )
                _apply(
                    db,
                    to_verify,
                    database,
                    scoped=scoped,
                    verify_only=True,
                    redirects=redirects,
                    period_relabel=period_relabel,
                    team_corrections=team_corrections,
                    fd_seasons=fd_seasons,
                )
        shards = []
        for asset, compressed, name, metadata in built:
            if asset is None:
                target = out / name
                os.replace(compressed, target)
                asset = upload_verified(release, tag, target)
                keep_uploaded(shard_cache, asset, target)
            shards.append(asset | metadata)
        receipts = publish_receipts(database.parent, previous, release, tag)
        block = {
            "version": 3,
            "columns": {k: list(v) for k, v in STATS_COLUMNS.items()},
            "counts": {
                "apif_fixture_index": db.execute(
                    "SELECT count(*) FROM apif_fixture_index"
                ).fetchone()[0],
                **snapshot["counts"],
            },
            "snapshot": snapshot,
            "row_shards": shards,
            "injury_receipts": receipts,
            "raw_archives": [*(previous or {}).get("raw_archives", []), *raw_archives],
        }
        if previous and previous.get("identity_redirects"):
            block["identity_redirects"] = [
                item for item in previous["identity_redirects"] if item["old_team_id"] in redirects
            ]
        scoped_receipts = {
            row["audit_row_sha256"]: row
            for row in (previous or {}).get("scoped_identity_redirects", [])
        }
        scoped_receipts.update(scoped.receipts)
        if scoped_receipts:
            block["scoped_identity_redirects"] = [
                scoped_receipts[key] for key in sorted(scoped_receipts)
            ]
        checksum = upload_checksums(release, tag, out, run_id, [*shards, *receipts])
        if checksum is not None:
            block["checksum_asset"] = checksum
        validate_stats_manifest({"technical_data": block, "files": {INDEX_FILE: ""}})
    write_rows_manifest(database, block)
    return block
