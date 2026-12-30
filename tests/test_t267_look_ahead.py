"""T267: the daily schedule reaches past the forecast days, so a side's next match is known."""

import json
import sqlite3
from datetime import date, timedelta

import pandas as pd
import pytest
import responses

from test_cloud_apis import CLOCK, FIXTURES, mock_apis, run_apis
from test_cloud_apis import environment as environment
from zucai.api_missed_dates import read_missed_dates
from zucai.cloud_apis import COMPETITION_CODES, FDORG_AHEAD
from zucai.cloud_feeds import archive_info
from zucai.predict.goal_pricing import known_schedule
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.league_standings import read_league_zones
from zucai.sources.fdorg_command import _requests, fetch_fdorg

DAY = CLOCK.date()


def game(number, kickoff, matchday):
    """The same two clubs as the finished sample, still to be played."""
    [match] = json.loads((FIXTURES / "fdorg.json").read_bytes())["matches"]
    empty = {"home": None, "away": None}
    return match | {
        "id": number,
        "utcDate": kickoff,
        "status": "TIMED",
        "stage": "REGULAR_SEASON",
        "matchday": matchday,
        "score": {"duration": "REGULAR", "fullTime": empty, "halfTime": empty},
    }


@pytest.mark.parametrize(
    "days,ahead,expected",
    [
        (3, None, [(-3, 4)]),
        (3, 12, [(-3, 4), (4, 13)]),
        (3, 15, [(-3, 4), (4, 14), (14, 16)]),
        (7, 12, [(-7, 3), (3, 8), (8, 13)]),
    ],
)
def test_days_after_the_usual_window_are_asked_for_on_their_own(days, ahead, expected):
    scopes = _requests("PL", None, days, None, False, DAY, {"PL": {}}, ahead)
    shift = [
        tuple((date.fromisoformat(scope[key]) - DAY).days for key in ("date_from", "date_to"))
        for scope in scopes
    ]
    assert shift == expected


@pytest.mark.parametrize("ahead", [3, 2, "12", True, 12.0])
def test_look_ahead_has_to_reach_past_the_usual_window(ahead):
    with pytest.raises(ValueError, match="往后多看"):
        _requests("PL", None, 3, None, False, DAY, {"PL": {}}, ahead)


def test_season_queries_have_no_daily_window_to_extend():
    with pytest.raises(ValueError, match="往后多看"):
        _requests("PL", [2026], None, timedelta(hours=3), True, DAY, {"PL": {}}, ahead=12)


def test_the_reach_covers_the_last_forecast_day_and_the_next_match():
    assert known_schedule._EIGHT_DAYS == pd.Timedelta(days=8)
    assert FDORG_AHEAD >= 3 + known_schedule._EIGHT_DAYS.days


@pytest.mark.parametrize("known", [True, False])
def test_daily_run_knows_the_next_match_of_a_game_not_played_yet(
    environment, tmp_path, monkeypatch, known
):
    later = [game(990003, "2026-11-11T20:00:00Z", 12)] if known else []
    with responses.RequestsMock() as api:
        mock_apis(api, ahead=later)
        work = run_apis(tmp_path, monkeypatch, environment, "ahead")
    report = archive_info(environment)["collection"]["fdorg"]
    assert report["status"] == "complete" and report["requests"] == 2
    assert report["inserted"] == 1 + known
    database = work / "data/zucai.db"
    with sqlite3.connect(database) as con:
        stored = con.execute(
            "select match_id, status, substr(kickoff_utc, 1, 16) from matches "
            "where source='fdorg' order by match_id"
        ).fetchall()
        teams = con.execute(
            "select home_team_id, away_team_id from matches where match_id='fdorg:990001'"
        ).fetchone()
    assert stored == [("fdorg:990001", "finished", "2026-11-01T18:00")] + (
        [("fdorg:990003", "scheduled", "2026-11-11T20:00")] if known else []
    )
    corpus = load_corpus(database)
    schedule = known_schedule.MotivationSchedule(
        corpus._fixtures,
        read_league_zones(),
        {"fdorg:990003": "Regular Season - 12"},
        full_profile=True,
    )
    # A game two days out, as a forecast would ask about it.
    target = dict(
        match_id="target",
        league="英超",
        kickoff_utc=pd.Timestamp("2026-11-04T20:00:00Z"),
        home_id=teams[0],
        away_id=teams[1],
    )
    for side in ("home", "away"):
        upcoming = schedule.next_match(target, side, pd.Timestamp(CLOCK))
        if known:
            assert upcoming["match_id"] == "fdorg:990003" and upcoming["days"] == 7
        else:
            assert upcoming is None


def test_failed_look_ahead_leaves_the_usual_window_and_no_missed_date(
    environment, tmp_path, monkeypatch
):
    with responses.RequestsMock() as api:
        mock_apis(api, fail_ahead=True)
        work = run_apis(tmp_path, monkeypatch, environment, "ahead-down")
    report = archive_info(environment)["collection"]["fdorg"]
    assert report["status"] == "partial" and report["inserted"] == 1
    assert [error.split(":")[0] for error in report["errors"]] == ["2026-11-06"]
    assert read_missed_dates(work / "data") == {}
    assert archive_info(environment)["collection"]["apif"]["status"] == "complete"


def test_both_stored_pages_can_be_read_again(environment, tmp_path, monkeypatch):
    with responses.RequestsMock() as api:
        mock_apis(api, ahead=[game(990003, "2026-11-11T20:00:00Z", 12)])
        work = run_apis(tmp_path, monkeypatch, environment, "ahead-replay")
    pages = {
        json.loads(path.read_bytes())["url"].split("dateFrom=")[1][:10]: path
        for path in (work / "data/raw/football-data-org").rglob("*.meta.json")
    }
    assert sorted(pages) == ["2026-10-30", "2026-11-06"]
    assert "window_ahead" not in json.loads(pages["2026-10-30"].read_bytes())
    assert json.loads(pages["2026-11-06"].read_bytes())["window_ahead"] == 12

    def again(day, name="again", **change):
        path = pages[day]
        meta = json.loads(path.read_bytes()) | change
        path.write_text(json.dumps({key: value for key, value in meta.items() if value != "drop"}))
        return fetch_fdorg(
            competition=COMPETITION_CODES,
            days=3,
            raw_file=path.with_name(path.name.removesuffix(".meta.json")),
            db=tmp_path / name / "zucai.db",
            audit_dir=tmp_path / name,
        )

    assert again("2026-10-30")["inserted"] == again("2026-11-06")["inserted"] == 1
    # Pages stored before this change have no such field and keep reading as they did.
    assert again("2026-10-30", "older", window_ahead="drop")["inserted"] == 1
    with pytest.raises(ValueError, match="请求窗口"):
        again("2026-11-06", "older", window_ahead="drop")
    with pytest.raises(ValueError, match="往后多看"):
        again("2026-11-06", "bad", window_ahead=(DAY - timedelta(days=1)).isoformat())
