"""T237-4 daily mergers run on synthetic copies only."""

import csv
import json
import sqlite3
from datetime import date

import pytest
import responses

from test_cloud_feeds import run_cloud_sync
from test_t119_identity_guard import _pairs, _stock
from zucai.cloud_feeds import archive_info, export_feeds, restore_feeds
from zucai.sources import apif_reconcile as rec


def test_daily_merge_off_by_default(tmp_path, monkeypatch):
    db, _ = _stock(tmp_path, monkeypatch, "荷甲", "荷乙")
    before = db.read_bytes()
    assert not rec.DAILY_AUTO_MERGE
    assert not rec.merge_daily(db, "test")
    assert db.read_bytes() == before


@pytest.mark.parametrize("count", [10, 11])
def test_daily_limit_or_nothing(tmp_path, monkeypatch, count):
    db, path = _stock(tmp_path, monkeypatch, "荷甲", "荷乙")
    aliases = json.loads(path.read_bytes())
    with sqlite3.connect(db) as s:
        for i in range(2, count):
            key = str(9300 + i)
            aliases["荷甲"][key] = dict(status="auto_verified", canonical=f"合成{i}")
            s.executemany(
                "insert into teams values (?,?,'[]')",
                [(100 + i, f"合成{i}"), (200 + i, f"apif:team:{key}")],
            )
            s.execute(
                "insert into matches(match_id,source,league,home_team_id,away_team_id,"
                "kickoff_utc,status) values (?, 'apif', '荷乙', ?,4,?,'finished')",
                (f"apif:{key}", 200 + i, f"2024-{i:02d}-02T00:00:00Z"),
            )
    path.write_text(json.dumps(aliases))
    before = db.read_bytes()
    monkeypatch.setattr(rec, "DAILY_AUTO_MERGE", True)
    message = rec.merge_daily(db, "trial")
    if count > 10:
        assert "11 组" in message and "全量并队" in message
        assert db.read_bytes() == before
        return
    assert not message
    assert _pairs(db)[0][1:] == ("合成甲", "合成乙")
    rows = list(
        csv.DictReader(
            (db.parent / "state/audit/apif_identity_merges.csv").read_text().splitlines()
        )
    )
    assert len(rows) == 10
    assert all(r["alias_status"] == "automatic" and int(r["matches_rekeyed"]) for r in rows)
    assert all(json.loads(r["alias_source"])["daily_utc"] for r in rows)
    after = db.read_bytes()
    assert not rec.merge_daily(db, "again")
    assert db.read_bytes() == after


def test_daily_excludes_owner_approvals(tmp_path, monkeypatch):
    db, path = _stock(tmp_path, monkeypatch, "荷甲", "荷乙")
    from test_t119_identity_guard import FIXTURE

    aliases = json.loads(path.read_bytes())
    aliases["荷乙"]["9101"] = {**FIXTURE["approval"], "canonical": "合成甲"}
    path.write_text(json.dumps(aliases))
    monkeypatch.setattr(rec, "DAILY_AUTO_MERGE", True)
    assert not rec.merge_daily(db, "trial")
    assert _pairs(db)[0][1:] == ("apif:team:9101", "合成乙")


@responses.activate
@pytest.mark.parametrize("failure", [False, True])
def test_sync_runs_merge_before_publishing_prediction_inputs(tmp_path, monkeypatch, failure):
    db, _ = _stock(tmp_path, monkeypatch, "荷甲", "荷乙")
    archive = tmp_path / "archive"
    export_feeds(db, archive, date(2026, 11, 1), "trial")
    monkeypatch.setattr(rec, "DAILY_AUTO_MERGE", True)
    summary = tmp_path / "steps.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    def empty_collection(*args, **kwargs):
        return dict(status="complete", inserted=0, rejected_rows=0, errors=[], requests=0)

    monkeypatch.setattr("zucai.cloud_feeds.collect_jc", lambda *a, **k: (empty_collection(), True))
    monkeypatch.setattr("zucai.sources.sfc.collect_current_sfc", empty_collection)
    monkeypatch.setattr("zucai.jc_fixture_backup.collect_backup", lambda *a, **k: None)
    monkeypatch.setattr("zucai.sfc_draws.collect", lambda *a, **k: None)
    if failure:

        def fail(*a, **k):
            raise OSError("disk")

        monkeypatch.setattr(rec, "write_audit", fail)
    run_cloud_sync(monkeypatch, tmp_path / "work", archive, "2026-11-01")
    text = summary.read_text()
    assert "| jc | complete | 0 |" in text and "| sfc | complete | 0 |" in text
    fresh = tmp_path / "read" / "feeds.db"
    restore_feeds(archive, fresh)
    feed = archive_info(archive)
    if failure:
        assert _pairs(fresh) == _pairs(db)
        note = feed["collection"]["jc"]["merge_notice"]
        assert "荷乙" in note and "9101" in note and "9102" in note
        assert "预测照常" in note
        from datetime import UTC, datetime

        from zucai.digest_teams import team_lines

        assert note in team_lines(archive, feed, datetime.now(UTC))
    else:
        assert _pairs(fresh)[0][1:] == ("合成甲", "合成乙")
        assert "state/audit/apif_identity_merges.csv" in feed["files"]
    assert not responses.calls
