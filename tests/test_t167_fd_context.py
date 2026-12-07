"""Offline APIF batch followed by the workflow's FD-only technical archive path."""

import json
from datetime import datetime

import requests
import responses

from test_stats_batch import FIX, NOW, table
from test_stats_batch import batch as batch
from zucai import cloud_stats
from zucai.cloud_feeds import archive_info, export_feeds, restore_feeds
from zucai.db import get_engine, session_scope
from zucai.models import Match
from zucai.sources.api_football import API
from zucai.sources.base import RawStore
from zucai.stats_batch import collect_batch
from zucai.stats_rows import restore_rows
from zucai.stats_schedule import plan


def test_daily_fd_publishes_after_a_technical_fixture_batch(batch, tmp_path, monkeypatch):
    database, archive, release, client = batch
    engine = get_engine(database)
    with session_scope(engine) as session:
        fixture = json.loads((FIX / "t31/store.json").read_bytes())["matches"][0]
        session.add(Match(**fixture))
    engine.dispose()
    export_feeds(database, archive, NOW.date(), "before-daily-batches")
    raw_root = database.parent / "raw"
    csv = RawStore(raw_root).save(
        "football-data-co-uk",
        "E0-2425",
        (FIX / "t31/fd.csv").read_bytes(),
        "csv",
        captured_at=NOW,
        url="https://www.football-data.co.uk/mmz4281/2425/E0.csv",
        status_code=200,
    )
    body = (FIX / "t164-backfill/constructed-not-observed.json").read_bytes()
    with responses.RequestsMock() as http:
        http.get(API + "/fixtures?ids=103-102", body=body)
        apif = collect_batch(
            database,
            archive,
            plan("2", "2024", "statistics,events,lineups,players", NOW),
            release=release,
            run_id="t167-apif",
            now=NOW,
            daily=True,
            client_factory=client,
            fixture_batch_charge=1,
        )
        assert apif["status"] == "complete", apif
        assert apif["requests"] == len(http.calls) == 1
        assert apif["context_batch_pages_skipped"] == 0
    originals = [
        path
        for path in (raw_root / "api-football").rglob("stats-fixture-batch_*.json")
        if not path.name.endswith(".meta.json")
    ]
    assert len(originals) == 1 and originals[0].read_bytes() == body
    prior_stats = table(database, "match_stats")
    assert prior_stats

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    monkeypatch.setattr(cloud_stats, "datetime", Clock)
    release.session = requests.Session()
    monkeypatch.setattr(cloud_stats, "ReleaseStore", lambda: release)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    monkeypatch.delenv("API_FOOTBALL_KEY")
    summary = tmp_path / "fd-summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    with responses.RequestsMock() as http:
        assert (
            cloud_stats.main(
                [
                    "daily",
                    "--archive",
                    str(archive),
                    "--db",
                    str(database),
                    "--run-id",
                    "t167-fd",
                    "--endpoints",
                    "fd",
                    "--max-requests",
                    "1",
                    "--leagues",
                    "E0",
                    "--seasons",
                    "2024",
                ]
            )
            == 0
        )
        assert len(http.calls) == 0

    report = archive_info(archive)["collection"]["stats"]
    assert report["status"] == "complete", report
    assert report["context_batch_pages_skipped"] == 1
    assert report["requests"] == 0 and report["reused_files"] == 1 and report["inserted"] == 16
    assert "比赛信息刷新跳过 API-Football 批量原件 1 页" in summary.read_text()
    assert originals[0].read_bytes() == body
    assert csv.read_bytes() == (FIX / "t31/fd.csv").read_bytes()
    assert set(map(tuple, prior_stats)) <= set(map(tuple, table(database, "match_stats")))
    restored = tmp_path / "restored/feeds.db"
    restore_feeds(archive, restored)
    restore_rows(restored, archive, release=release)
    assert {tuple(row)[1:] for row in table(restored, "match_stats")} == {
        tuple(row)[1:] for row in table(database, "match_stats")
    }
