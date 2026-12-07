"""Held response errors stay visible without inflating actionable progress."""

import copy
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from zucai.db import get_engine, init_db, session_scope
from zucai.models import ApifFixtureIndex, Match, Team
from zucai.stats_progress import progress, progress_line
from zucai.stats_schedule import due, empty_cursor, is_error_review, match_units, plan
from zucai.stats_scope import DETAILS

NOW = datetime.fromisoformat("2026-12-07T12:00:00+00:00")
FIXTURE = Path(__file__).parents[1] / "data/fixtures/t31/fixture.json"


@pytest.fixture
def progress_inputs(tmp_path):
    database = tmp_path / "feeds.db"
    engine = get_engine(database)
    init_db(engine)
    with session_scope(engine) as session:
        session.add_all([Team(id=1, name="样本主队"), Team(id=2, name="样本客队")])
        session.flush()
        for fid, season, kickoff in (
            (601, 2026, "2026-11-01T12:00:00+00:00"),
            (501, 2025, "2025-11-01T12:00:00+00:00"),
        ):
            fixture = copy.deepcopy(json.loads(FIXTURE.read_bytes()))
            fixture["fixture"].update(id=fid, date=kickoff, status={"short": "FT"})
            fixture["fixture"].pop("timestamp", None)
            fixture["league"].update(id=39, season=season)
            session.add(
                Match(
                    match_id=f"apif:{fid}",
                    source="apif",
                    league="英超",
                    home_team_id=1,
                    away_team_id=2,
                    kickoff_utc=kickoff,
                    status="finished",
                )
            )
            session.flush()
            session.add(
                ApifFixtureIndex(
                    provider_fixture_id=str(fid),
                    match_id=f"apif:{fid}",
                    league="英超",
                    provider_league_id=39,
                    season=season,
                    kickoff_utc=kickoff,
                    home_provider_id=fixture["teams"]["home"]["id"],
                    away_provider_id=fixture["teams"]["away"]["id"],
                    home_team_id=1,
                    away_team_id=2,
                    captured_utc=NOW - timedelta(days=10),
                    raw_sha256="a" * 64,
                    raw_location="fixture://t167/finished",
                    parser_version="t31.1",
                    evidence={"fixture": fixture},
                )
            )
    engine.dispose()
    selection = plan("39", "2025,2026", ",".join(DETAILS), NOW)
    units = {
        (row["fixture_id"], row["endpoint"]): row
        for row, _ in match_units(database, selection, NOW, daily=True)
        if row["phase"] == "history"
    }
    assert len(units) == 8
    return database, selection, units


def hold(cursor, item, *, count=3, days=1):
    cursor["records"][item["key"]] = dict(
        unit=item.copy(),
        outcome="error",
        attempts=count,
        response_errors=count,
        last_attempt_utc=(NOW - timedelta(days=days)).isoformat(),
        received=True,
        raw_sha256="a" * 64,
        raw_location="fixture://t167/retained-response",
    )


@pytest.mark.parametrize("days", [1, 8])
def test_review_counts_endpoints_and_unique_fixtures_beside_other_missing_fields(
    progress_inputs, days
):
    database, selection, units = progress_inputs
    cursor = empty_cursor()
    for key in (("601", "lineups"), ("601", "players"), ("501", "statistics")):
        hold(cursor, units[key], days=days)
    summary = progress(database, selection, cursor, NOW, batch_order=True)
    assert summary["current"]["review_pending"] == 1
    assert summary["current"]["review_pending_by_endpoint"] == {
        "statistics": 0,
        "events": 0,
        "lineups": 1,
        "players": 1,
    }
    assert summary["history"]["review_pending"] == 1
    assert summary["history"]["review_pending_by_endpoint"]["statistics"] == 1
    # The same fixture still has ordinary missing endpoints, so it remains actionable.
    assert summary["current"]["pending"] == summary["history"]["pending"] == 1
    assert summary["current"]["pending_by_endpoint"] == {
        "statistics": 1,
        "events": 1,
        "lineups": 0,
        "players": 0,
    }
    for key in (("601", "lineups"), ("601", "players")):
        assert is_error_review(units[key], cursor)
        assert due(units[key], cursor, NOW, daily=True, review_errors=True) == (days >= 7)


def test_only_review_remaining_moves_display_to_history_and_does_not_change_estimate_denominator(
    progress_inputs,
):
    database, selection, units = progress_inputs
    cursor = empty_cursor()
    for endpoint in DETAILS:
        hold(cursor, units["601", endpoint], days=8)
    summary = progress(database, selection, cursor, NOW, batch_order=True)
    assert summary["current"]["pending"] == 0
    assert summary["history"]["pending"] == 1
    tail = {
        "observed_utc": NOW.isoformat(),
        "fixtures_by_beijing_day": {"2026-12-06": 1},
        "requests_by_beijing_day": {"2026-12-06": 99},
    }
    line = progress_line(summary, tail, NOW)
    assert "本赛季可请求项已采完；更早历史" in line
    assert "本赛季还差 0 场，往年还差 1 场；出错待核：本赛季 1 场、往年 0 场" in line
    assert "按昨日补完 1 场估算，约 1 天" in line


def test_nonbatch_progress_excludes_review_units_and_empty_review_is_not_rendered(progress_inputs):
    database, selection, units = progress_inputs
    cursor = empty_cursor()
    before = progress(database, selection, cursor, NOW)
    assert before["current"]["pending"] == 4
    assert "review_pending" not in before["current"]
    assert "出错待核" not in progress_line(before, {}, NOW)
    hold(cursor, units["601", "lineups"], days=8)
    held = progress(database, selection, cursor, NOW)
    assert held["current"]["pending"] == 3
    assert held["current"]["review_pending"] == 1
    assert "出错待核：本赛季 1 场、往年 0 场" in progress_line(held, {}, NOW)
