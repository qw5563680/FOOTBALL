"""Run the three restore callers with a cropped, originally published APIF shard."""

import hashlib
import json
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pytest
import responses

from sfc_publication_support import git, prepare_remote
from test_stats_rows import LocalRelease, publish
from zucai.cloud_feeds import archive_info, export_feeds
from zucai.cloud_predict import _goal_pricing_technical_source
from zucai.daily_digest import generate
from zucai.db import get_engine, init_db
from zucai.predict.goal_pricing.technical import (
    TechnicalRestoreError,
    read_technical_inputs,
    restore_technical_database,
)
from zucai.stats_archive import ROWS_MANIFEST
from zucai.stats_batch import collect_batch
from zucai.stats_failures import (
    SCOPED_AUDIT,
    SCOPED_IDENTITY_REDIRECT_REQUIRED,
    ScopedIdentityRedirectError,
    reason_code,
)
from zucai.stats_schedule import plan
from zucai.stats_tail import TailBudget

FIXTURE = Path(__file__).parents[1] / "data/fixtures/t153"
NOW = datetime.fromisoformat("2026-12-05T09:00:00+00:00")
OLD_TEAM = 2677
NEW_TEAM = 7079


def _insert(db, table, columns, rows):
    db.executemany(
        f"INSERT INTO {table} ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
        rows,
    )


@pytest.fixture
def scoped_archive(tmp_path):
    identity = json.loads((FIXTURE / "identity.json").read_bytes())
    matches = identity["matches"]
    fixture = next(row for row in matches["rows"] if row[0] == "apif:1630372")
    teams = identity["teams"]
    pair = [row for row in teams["rows"] if row[0] in (fixture[3], fixture[4])]
    technical_rows = [
        json.loads(line) for line in (FIXTURE / "afc2.jsonl").read_bytes().splitlines()
    ]
    before = tmp_path / "before" / "feeds.db"
    after = tmp_path / "after" / "feeds.db"
    for path in (before, after):
        path.parent.mkdir()
        engine = get_engine(path)
        try:
            init_db(engine)
        finally:
            engine.dispose()
        with closing(sqlite3.connect(path)) as db, db:
            _insert(db, "teams", teams["columns"], pair)
            old = path == before
            if old:
                db.execute("INSERT INTO teams VALUES (?, 'apif:team:2769', '[]')", (OLD_TEAM,))
            match = fixture.copy()
            if old:
                match[matches["columns"].index("home_team_id")] = OLD_TEAM
            _insert(db, "matches", matches["columns"], [match])
            db.execute(
                "INSERT INTO results "
                "(match_id,home_goals,away_goals,ht_home_goals,ht_away_goals,available_utc,"
                "available_source) VALUES (?,1,2,1,1,'2026-10-15T15:15:00.000000Z','assumed')",
                (match[0],),
            )
            if old:
                for entry in technical_rows:
                    _insert(db, entry["table"], entry["columns"], [entry["row"]])

    release = LocalRelease(tmp_path / "release")
    publish(before, tmp_path / "published", release)
    for key, source in (
        (ROWS_MANIFEST, before.parent / ROWS_MANIFEST),
        (SCOPED_AUDIT, FIXTURE / Path(SCOPED_AUDIT).name),
    ):
        dest = after.parent / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
    archive = tmp_path / "archive"
    export_feeds(after, archive, NOW.date(), "t153-before-collection")
    return after, archive, release


def _collect(database, archive, release, phase, run_id):
    # No matches fall in this deliberate test scope, so any publish came from the restore.
    return collect_batch(
        database,
        archive,
        plan("39", "2026", "statistics", NOW),
        release=release,
        run_id=run_id,
        now=NOW,
        daily=True,
        phase=phase,
        tail_budget=TailBudget(NOW, lambda: False) if phase == "tail" else None,
    )


def _teams_for_technical_rows(database):
    with closing(sqlite3.connect(database)) as db:
        return [
            db.execute(f"SELECT team_id FROM {table}").fetchall()
            for table in ("match_stats", "match_events", "match_lineups")
        ]


@pytest.mark.parametrize("phase", ["recent", "tail"])
def test_collection_and_tail_restore_then_publish_corrected_ids_without_requests(
    scoped_archive,
    phase,
    monkeypatch,
):
    database, archive, release = scoped_archive
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    before = archive_info(archive)["technical_data"]
    with responses.RequestsMock() as http:
        report = _collect(database, archive, release, phase, "t153-" + phase)
        assert not report.get("archive_failed"), report
        assert report["requests"] == len(http.calls) == 0
    published = archive_info(archive)["technical_data"]
    assert _teams_for_technical_rows(database) == [[(NEW_TEAM,)]] * 3
    assert published["counts"] == before["counts"]
    assert published["snapshot"]["max_ids"] == before["snapshot"]["max_ids"]
    assert published["row_shards"][0]["sha256"] != before["row_shards"][0]["sha256"]


def test_restore_rejection_keeps_legacy_database_and_reaches_daily_digest(
    scoped_archive, tmp_path, monkeypatch
):
    database, _, release = scoped_archive
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    previous = database.read_bytes()
    audit = database.parent / SCOPED_AUDIT
    stale = audit.read_bytes()
    audit.unlink()
    archive = tmp_path / "without-audit"
    export_feeds(database, archive, NOW.date(), "t153-missing-audit")
    audit.write_bytes(stale)
    with responses.RequestsMock() as http:
        result = _collect(database, archive, release, "recent", "t153-rejected")
        assert result["archive_failed"]
        assert result["reason_codes"] == [SCOPED_IDENTITY_REDIRECT_REQUIRED]
        assert result["requests"] == len(http.calls) == 0
    assert database.read_bytes() == previous
    report = generate(archive, tmp_path / "daily", now=NOW, run_id="t153-rejected").read_text()
    assert "统计：不完整（并队后技术数据存档未跟上），本班请求 0 次。" in report
    assert "RESTORE_ROWS_FAILED" not in report
    assert reason_code(ScopedIdentityRedirectError("private"), "restore_rows") == (
        SCOPED_IDENTITY_REDIRECT_REQUIRED
    )
    assert "private" not in report


def test_goal_pricing_checks_the_same_frozen_audit_and_restored_snapshot(scoped_archive, tmp_path):
    source, archive, release = scoped_archive
    prepare_remote(archive, NOW.isoformat())
    run = {
        "feed_snapshot": {"commit": git(archive, "rev-parse", "HEAD")},
        "feed_manifest_sha256": hashlib.sha256(
            (archive / "feed_manifest.json").read_bytes()
        ).hexdigest(),
    }
    frozen = tmp_path / "frozen"
    # A different current audit proves selection uses the pinned commit.
    (archive / SCOPED_AUDIT).write_bytes(b"working tree audit must not be read")
    manifest, digest = _goal_pricing_technical_source(archive, run, frozen, restore=True)
    pinned_audit = frozen / SCOPED_AUDIT
    assert pinned_audit.read_bytes() == (FIXTURE / Path(SCOPED_AUDIT).name).read_bytes()
    restored = frozen / "technical.db"
    original_sha = hashlib.sha256(source.read_bytes()).hexdigest()
    evidence = restore_technical_database(
        source,
        restored,
        manifest,
        expected_manifest_sha256=digest,
        expected_database_sha256=original_sha,
        release=release,
    )
    assert _teams_for_technical_rows(restored) == [[(NEW_TEAM,)]] * 3
    assert read_technical_inputs(restored) == evidence
    assert hashlib.sha256(source.read_bytes()).hexdigest() == original_sha
    with closing(sqlite3.connect(restored)) as db, db:
        db.execute("UPDATE match_stats SET value = value + 1")
    with pytest.raises(ValueError, match="快照不符"):
        read_technical_inputs(restored)

    pinned_audit.unlink()
    restored.unlink()
    # A stale audit beside the destination cannot authorize a pinned input missing its audit.
    stale = restored.parent / SCOPED_AUDIT
    alternate = tmp_path / "without-same-feed-audit" / ROWS_MANIFEST
    alternate.parent.mkdir(parents=True)
    shutil.copyfile(manifest, alternate)
    shutil.copyfile(FIXTURE / Path(SCOPED_AUDIT).name, stale)
    with pytest.raises(TechnicalRestoreError, match="并队"):
        restore_technical_database(
            source, restored, alternate, expected_manifest_sha256=digest, release=release
        )
    assert not restored.exists()


@responses.activate
def test_technical_restore_logs_the_release_failure_before_translation(
    scoped_archive, tmp_path, monkeypatch, caplog
):
    from zucai.stats_release import ReleaseHttpError, ReleaseStore

    source, archive, local = scoped_archive
    waits = []
    monkeypatch.setattr("zucai.stats_release.time.sleep", waits.append)
    root = "https://api.github.com/repos/owner/repo/releases"
    [tag] = local.root.iterdir()
    assets = [dict(name=path.name, id=i) for i, path in enumerate(tag.iterdir(), 1)]
    responses.get(f"{root}/tags/{tag.name}", json={"id": 1, "tag_name": tag.name})
    responses.get(f"{root}/1/assets", json=assets)
    for item in assets:
        responses.get(f"{root}/assets/{item['id']}", status=503, body="busy")
    dest = tmp_path / "technical.db"
    with pytest.raises(TechnicalRestoreError) as caught:
        restore_technical_database(
            source, dest, archive / ROWS_MANIFEST, release=ReleaseStore("owner/repo", "private")
        )
    assert caught.value.reason_code == "technical_restore_failed"
    assert isinstance(caught.value.__cause__, ReleaseHttpError)
    assert not dest.exists() and waits == [2, 5, 10, 30, 2, 5, 10, 60, 2, 5, 10, 120, 2, 5, 10]
    name = assets[int(responses.calls[-1].request.url.split("/")[-1]) - 1]["name"]
    assert str(caught.value) == f"无法取得清单所列的技术附件 {tag.name}/{name}"
    assert [r.message for r in caplog.records if r.message.startswith("长期库")] == [
        f"长期库取附件失败：{tag.name}/{name}，ReleaseHttpError，HTTP 503，共试 4 次"
    ] * 4
