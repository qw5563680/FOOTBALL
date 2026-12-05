"""Reproduce both original failures and prove authorized, reversible shard normalization."""

import csv
import hashlib
import io
import json
import shutil
import sqlite3
from collections import Counter
from datetime import date
from pathlib import Path

import pytest
import zstandard

from test_stats_rows import LocalRelease
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.db import get_engine, init_db
from zucai.stats_archive import ROW_TABLES, ROWS_MANIFEST, check_stats, row_snapshot
from zucai.stats_failures import SCOPED_AUDIT, ScopedIdentityRedirectError
from zucai.stats_rows import publish_rows, restore_rows
from zucai.stats_schema import STATS_COLUMNS

SAMPLES = Path(__file__).parents[1] / "data/fixtures/t153"
IDENTITIES = {2677: 7079, 1285: 243, 1283: 1165, 1295: 346}
TAG = "stats-raw-202612"


@pytest.fixture
def archived_rows(tmp_path):
    database = tmp_path / "working/db.sqlite"
    database.parent.mkdir()
    engine = get_engine(database)
    init_db(engine)
    engine.dispose()
    seed = json.loads((SAMPLES / "identity.json").read_bytes())
    with sqlite3.connect(database) as db:
        for table, values in seed.items():
            names = ",".join(values["columns"])
            marks = ",".join("?" for _ in values["columns"])
            db.executemany(f"INSERT INTO {table}({names}) VALUES({marks})", values["rows"])
    audit = database.parent / SCOPED_AUDIT
    audit.parent.mkdir(parents=True)
    shutil.copyfile(SAMPLES / Path(SCOPED_AUDIT).name, audit)

    release = LocalRelease(tmp_path / "release")
    raw_path = tmp_path / "raw"
    raw_path.mkdir()
    block = dict(
        version=3,
        columns={k: list(v) for k, v in STATS_COLUMNS.items()},
        counts=dict.fromkeys(STATS_COLUMNS, 0),
        snapshot=dict(counts={}, max_ids={}, sha256={}),
        raw_archives=[],
        row_shards=[],
    )
    original = {table: {} for table in ROW_TABLES}
    for stem, scope, season in (
        ("afc2", "亚冠乙", "2026"),
        ("j2", "日乙", "2026"),
        ("emperor-cup", "日天皇杯", "2026"),
    ):
        lines = (SAMPLES / f"{stem}.jsonl").read_bytes()
        asset = raw_path / f"{stem}.jsonl.zst"
        asset.write_bytes(zstandard.ZstdCompressor().compress(lines))
        descriptor = release.upload(TAG, asset)
        counts = dict.fromkeys(ROW_TABLES, 0)
        for line in lines.splitlines():
            entry = json.loads(line)
            table = entry["table"]
            row_id = entry["row"][entry["columns"].index("id")]
            original[table][row_id] = entry["row"]
            counts[table] += 1
            block["counts"][table] += 1
        descriptor.update(
            league=scope, provider_season=season, counts=counts, rows=sum(counts.values())
        )
        block["row_shards"].append(descriptor)
    for table, rows in original.items():
        contents = b"".join(
            (json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
            for _, row in sorted(rows.items())
        )
        block["snapshot"]["counts"][table] = block["counts"][table]
        block["snapshot"]["max_ids"][table] = max(rows, default=None)
        block["snapshot"]["sha256"][table] = hashlib.sha256(contents).hexdigest()

    manifest = database.parent / ROWS_MANIFEST
    manifest.write_text(json.dumps(block), encoding="utf-8")
    return database, release, audit, block, original


def read_rows(db):
    with sqlite3.connect(db) as connection:
        return {
            table: {
                row[columns.index("id")]: list(row)
                for row in connection.execute(f"SELECT {','.join(columns)} FROM {table}")
            }
            for table in ROW_TABLES
            if (columns := STATS_COLUMNS[table])
        }


def test_real_shards_restore_publish_and_repeat_without_changing_other_values(
    archived_rows, tmp_path
):
    db, release, _, before, original = archived_rows
    scoped_snapshot = {}
    inserted = restore_rows(db, release=release, scoped_snapshot=scoped_snapshot)
    known = read_rows(db)
    changed = Counter()
    for table, rows in original.items():
        team_pos = STATS_COLUMNS[table].index("team_id")
        assert known[table].keys() == rows.keys()
        for row_id, row in rows.items():
            expected = row.copy()
            match_pos = STATS_COLUMNS[table].index("match_id")
            if row[team_pos] in IDENTITIES and row[match_pos] != "apif:1635580":
                changed[row[team_pos]] += 1
                expected[team_pos] = IDENTITIES[row[team_pos]]
            assert known[table][row_id] == expected
    assert changed == {2677: 3, 1283: 2, 1285: 2, 1295: 2}
    assert inserted == before["snapshot"]["counts"]
    assert scoped_snapshot != before["snapshot"]
    assert json.loads((db.parent / ROWS_MANIFEST).read_bytes()) == before
    binary = db.read_bytes()
    assert not any(restore_rows(db, release=release).values())
    assert db.read_bytes() == binary
    with sqlite3.connect(db) as connection:
        check_stats(connection)
        assert scoped_snapshot == row_snapshot(connection)

    current = publish_rows(db, tmp_path / "out", release=release, tag=TAG, run_id="t153-test")
    receipts = current["scoped_identity_redirects"]
    assert {r["old_team_id"]: r["new_team_id"] for r in receipts} == IDENTITIES
    assert {r["league"] for r in receipts} == {"亚冠乙", "日乙"}
    assert all(r["approval_pr"].endswith("/349") for r in receipts)
    assert all(r["audit_run_id"] == "47505276386-1" for r in receipts)
    assert current["snapshot"] == scoped_snapshot
    archive = tmp_path / "feed"
    export_feeds(db, archive, date(2026, 12, 5), "local")
    fresh = tmp_path / "second/db.sqlite"
    fresh.parent.mkdir()
    restore_feeds(archive, fresh)
    repeat_snapshot = {}
    restore_rows(fresh, archive, release=release, scoped_snapshot=repeat_snapshot)
    assert repeat_snapshot == {}  # The new shards already contain the current team IDs.
    assert read_rows(fresh) == known
    latest = publish_rows(fresh, tmp_path / "out-repeat", release=release, tag=TAG, run_id="repeat")
    assert latest["scoped_identity_redirects"] == receipts


def replace_audit(audit, transform):
    with audit.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        fields, rows = reader.fieldnames, list(reader)
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fields)
    writer.writeheader()
    writer.writerows(transform(rows))
    audit.write_text(output.getvalue(), encoding="utf-8")


@pytest.mark.parametrize(
    "fault",
    [
        "no_audit",
        "wrong_league",
        "unrecorded",
        "wrong_side",
        "proposed",
        "removed",
        "missing_scope",
        "wrong_date",
    ],
)
def test_unproven_identity_redirect_aborts_atomically(archived_rows, tmp_path, monkeypatch, fault):
    from zucai import stats_scoped_identity as scoped

    db, release, audit, _, _ = archived_rows
    if fault == "no_audit":
        audit.unlink()
    elif fault == "unrecorded":
        replace_audit(audit, lambda rows: [r for r in rows if r["team_id"] != "2769"])
    elif fault == "wrong_league":
        replace_audit(
            audit,
            lambda rows: [
                dict(r, league="亚冠精英") if r["team_id"] == "2769" else r for r in rows
            ],
        )
    elif fault == "wrong_side":
        with sqlite3.connect(db) as connection:
            connection.execute(
                "UPDATE matches SET home_team_id=away_team_id, away_team_id=home_team_id "
                "WHERE match_id='apif:1630372'"
            )
    else:
        aliases = json.loads(scoped.ALIASES.read_bytes())
        entry = aliases["亚冠乙"]["2769"]
        if fault == "proposed":
            entry["status"] = "proposed"
        elif fault == "removed":
            del aliases["亚冠乙"]["2769"]
        elif fault == "missing_scope":
            del entry["binding_scope"]
        elif fault == "wrong_date":
            entry["binding_scope"].update(
                start_utc="2000-01-01T00:00:00Z", end_utc="2001-01-01T00:00:00Z"
            )
        path = tmp_path / "aliases.json"
        path.write_text(json.dumps(aliases), encoding="utf-8")
        monkeypatch.setattr(scoped, "ALIASES", path)
    original = db.read_bytes()
    with pytest.raises(ScopedIdentityRedirectError):
        restore_rows(db, release=release)
    assert db.read_bytes() == original


def test_transformation_preserves_original_snapshot_hash_validation(archived_rows):
    db, release, _, manifest, _ = archived_rows
    manifest["snapshot"]["sha256"]["match_lineups"] = "0" * 64
    (db.parent / ROWS_MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    original = db.read_bytes()
    remapped = {}
    with pytest.raises(ValueError, match="snapshot 哈希"):
        restore_rows(db, release=release, scoped_snapshot=remapped)
    assert not remapped and db.read_bytes() == original


@pytest.mark.parametrize("listed", [True, False])
def test_explicit_feeds_restore_rejects_stale_or_unverified_audit(archived_rows, tmp_path, listed):
    database, release, _, block, _ = archived_rows
    feed = tmp_path / "from-feed"
    feed.mkdir()
    files = {SCOPED_AUDIT: "1" * 64} if listed else {}
    if listed:
        audit = feed / SCOPED_AUDIT
        audit.parent.mkdir(parents=True)
        shutil.copyfile(SAMPLES / Path(SCOPED_AUDIT).name, audit)
    (feed / "feed_manifest.json").write_text(
        json.dumps({"technical_data": block, "files": files}), encoding="utf-8"
    )
    binary = database.read_bytes()
    with pytest.raises(ScopedIdentityRedirectError):
        restore_rows(database, feed, release=release)
    assert database.read_bytes() == binary
