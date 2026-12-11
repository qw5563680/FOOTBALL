import json
from datetime import date, timedelta
from pathlib import Path

import pytest
import responses

from test_stats_batch import NOW
from test_stats_batch import batch as batch
from test_stats_client import client
from zucai.cloud_feeds import export_feeds
from zucai.db import get_engine, session_scope
from zucai.models import MatchInjury
from zucai.sources.api_football import API
from zucai.stats_audit import write_audit
from zucai.stats_batch import collect_batch
from zucai.stats_link_gaps import LINK_AUDIT, injury_index_units, link_gaps
from zucai.stats_progress import progress_line
from zucai.stats_rows import publish_rows
from zucai.stats_schedule import plan
from zucai.stats_tail import TailBudget

FIXTURE = Path(__file__).parents[1] / "data/fixtures/t38/archive.json"


def _injury(database, fixture, league, season):
    row = json.loads(FIXTURE.read_bytes())["injuries"][1]
    row.update(
        provider_fixture_id=fixture,
        league=league,
        provider_season=season,
        captured_utc=NOW.isoformat(),
        last_captured_utc=NOW.isoformat(),
    )
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            session.add(MatchInjury(**row))
    finally:
        engine.dispose()


def test_queue_and_gap_report_count_unique_fixtures(batch):
    database, *_ = batch
    _injury(database, "5001", "挪超", 2025)
    _injury(database, "5002", "挪超", 2025)
    _injury(database, "5003", "瑞超", 2026)
    _injury(database, "5004", "欧罗巴", 2025)
    write_audit(
        database.parent / LINK_AUDIT,
        [
            dict(
                provider_fixture_id="5003",
                endpoint="fixtures",
                outcome="rejected",
                reason="候选不全",
                captured_utc=NOW.isoformat(),
            ),
            dict(
                provider_fixture_id="5003",
                endpoint="fixtures",
                outcome="rejected",
                reason="同窗冲突",
                captured_utc=(NOW + timedelta(days=1)).isoformat(),
            ),
        ],
    )
    selection = plan("103,113,253,3", "2025,2026", "events", NOW)
    units = list(injury_index_units(database, selection, NOW))
    assert [(item["league_id"], item["season"]) for item in units] == [(103, 2025)]
    gaps = link_gaps(database, NOW)
    assert gaps == {
        "unlinked_fixtures": 1,
        "unlinked_fixtures_by_reason": {"候选不全": 1},
        "unlinked_injury_fixtures": 4,
    }
    season = dict(
        fixtures=0,
        pending=0,
        collected=dict.fromkeys(("statistics", "events", "lineups", "players"), 0),
    )
    summary = dict(current=season, history=season, observed_utc=NOW.isoformat(), link_gaps=gaps)
    line = progress_line(summary, None, NOW)
    assert "接口比赛未对上 1 场（候选不全 1）" in line
    assert "伤停未挂上 4 场" in line
    summary["observed_utc"] = (NOW + timedelta(seconds=1)).isoformat()
    assert progress_line(summary, None, NOW) is None


def test_approved_index_request_reuses_tail_budget_and_saved_cursor(batch):
    database, archive, release, make_client = batch
    _injury(database, "5001", "挪超", 2025)
    publish_rows(
        database,
        database.parent / "seed-assets",
        release=release,
        tag="stats-raw-202611",
        run_id="seed-injuries",
    )
    export_feeds(database, archive, date(2026, 11, 4), "seed-injuries")
    selection = plan("103", "2025", "events", NOW)

    def run(run_id):
        return collect_batch(
            database,
            archive,
            selection,
            release=release,
            run_id=run_id,
            now=NOW,
            daily=True,
            phase="tail",
            tail_budget=TailBudget(NOW, lambda: False),
            max_requests=1,
            client_factory=make_client,
        )

    with responses.RequestsMock() as http:
        http.get(
            API + "/fixtures?league=103&season=2025",
            json=dict(
                get="fixtures",
                parameters=dict(league="103", season="2025"),
                errors=[],
                paging=dict(current=1, total=1),
                results=0,
                response=[],
            ),
        )
        first = run("injury-index")
        assert not first.get("archive_failed"), first
        assert first["requests"] == first["injury_index_requests"] == 1
        assert first["coverage"]["link_gaps"]["unlinked_injury_fixtures"] == 1
        second = run("injury-index-repeat")
        assert not second.get("archive_failed"), second
        assert second["requests"] == 0
        assert len(http.calls) == 1


def test_injury_index_permission_stays_in_approved_tail_scope(tmp_path, monkeypatch):
    source, _, _ = client(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="日报后补采"):
        source.fetch("fixtures", league_id=3, season=2026, injury_index=True)
    source.batch_preflight = lambda _: None
    with pytest.raises(ValueError, match="批准范围"):
        source.fetch("fixtures", league_id=3, season=2025, injury_index=True)
    with pytest.raises(ValueError, match="批准范围"):
        source.fetch("injuries", league_id=3, season=2026, injury_index=True)
    assert source.request_count == 0
