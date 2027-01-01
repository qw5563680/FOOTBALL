"""T197-2 step one. Real registration, local samples, no supplier traffic."""

import hashlib
import json
from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest
import responses

from test_apif_ingest import db as db
from test_apif_ingest import game, ingest
from test_stats_client import client
from zucai import identity_categories
from zucai.db import session_scope
from zucai.identity_categories import load_categories
from zucai.identity_clubs import ClubIndex
from zucai.league_registry import load_registry
from zucai.models import Match, Team
from zucai.predict.goal_pricing import known_schedule, same_level_form
from zucai.predict.seasons import next_season, season_bounds, season_for
from zucai.stats_direct import technical_competitions
from zucai.stats_people_queue import people_teams
from zucai.stats_schedule import plan
from zucai.stats_scope import (
    CATALOGUE_PATH,
    DETAILS,
    TECHNICAL_LEAGUES,
    crop_catalogue,
    unsupported_reason,
)


@pytest.fixture(scope="module")
def registered():
    return {
        code: entry
        for code, entry in load_registry()["providers"]["apif"].items()
        if entry.get("history_only") and entry["config"]["api_country"] != "World"
    }


def test_two_batches_are_history_only_with_approved_categories(registered):
    categories = load_categories(load_registry())
    assert len(registered) == 241
    # T197 补正二 §八, sorted numerically, comma-separated.
    ids = ",".join(map(str, sorted(map(int, registered))))
    assert (
        hashlib.sha256(ids.encode()).hexdigest()
        == "1b35d73de4a12ebdd51e83725dfe5b99b72dbd47e159875e625406c800b4bffc"
    )
    assert sum(e["config"]["api_type"] == "Cup" for e in registered.values()) == 142
    assert (
        sum(y >= 2023 for e in registered.values() for y in e["config"]["catalogue_seasons"]) == 908
    )
    assert registered["250"]["config"]["api_name"] == "Division Profesional"
    for code, entry in registered.items():
        assert entry["status"] == "verified" and entry["mode"] == "import"
        assert entry["backfill"] and not entry["daily"] and entry["groups"] == ["B"]
        assert entry["technical"] is False
        assert categories[code]["category"] == "club/men/senior/first"
        # The owner approved the categories with the second name list (2026-12-31).
        assert categories[code]["status"] == "approved"
        config = entry["config"]
        if code not in "42 144 179 128 265 262 147 181 185 130 267".split():
            assert config["league"] == f"{config['api_country']} {config['api_name']}"
        expected = config["api_type"].lower()
        assert known_schedule._verified_competitions()[0][config["league"]] == expected
        assert same_level_form.competition_kind(config["league"]) == expected


@pytest.mark.parametrize("field", ["history_only", "technical"])
@pytest.mark.parametrize("bad", [0, 1, "false", None])
def test_switches_must_be_booleans(tmp_path, field, bad):
    registry = load_registry()
    registry["providers"]["apif"]["42"][field] = bad
    file = tmp_path / "registry.json"
    file.write_text(json.dumps(registry))
    with pytest.raises(ValueError, match=field):
        load_registry(file)


def test_disabled_details_rejected_before_transport(tmp_path, monkeypatch, registered):
    ids = set(map(int, registered))
    assert ids.isdisjoint(TECHNICAL_LEAGUES)
    assert ids.isdisjoint(technical_competitions())
    with responses.RequestsMock() as http:
        source, _, _ = client(tmp_path, monkeypatch)
        with pytest.raises(ValueError, match="超出允许范围"):
            plan("42", "2026", "statistics", datetime(2026, 12, 26, tzinfo=UTC))
        for endpoint in (*DETAILS, "injuries"):
            assert unsupported_reason(42, 2026, endpoint) == "登记表写着先不问"
            with pytest.raises(ValueError, match="超出允许范围"):
                source.fetch(endpoint, league_id=42, season=2026, fixture_id=91001)
        assert not http.calls and source.request_count == 0


def test_pending_category_cannot_borrow_same_country_id(db, tmp_path, monkeypatch):
    # Every registered domestic category is approved by now, so make one pending again.
    document = json.loads(identity_categories.PATH.read_bytes())
    pending = document["competitions"]["42"]
    assert pending["league"] == "英乙" and pending["status"] == "approved"
    document["competitions"]["42"] = {
        key: pending[key] for key in ("league", "category", "evidence")
    } | {"status": "proposed"}
    table = tmp_path / "categories.json"
    table.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(identity_categories, "PATH", table)
    aliases = {"英甲": {"551": dict(status="auto_verified", canonical="北港")}}
    with session_scope(db) as session:
        conn = session.connection().connection.driver_connection
        index = ClubIndex(conn, "apif", aliases)
        decision = index.authority("英乙", "551", [])
        assert (
            decision["section"] == "rejected" and decision["reason"] == "目标赛事未唯一登记获批类别"
        )
        result = ingest(session, game(competition_code="42", league="英乙"), mapping=aliases)
        assert result["inserted"] == 1
        assert session.get(Match, "apif:91001").home_team_id != 1
        assert "apif:英乙:team:551" not in session.get(Team, 1).aliases


def test_weekly_people_keep_only_teams_seen_elsewhere(db):
    now = datetime(2026, 11, 3, 12, tzinfo=UTC)
    with session_scope(db) as session:
        teams = [Team(name=f"apif:team:{pid}") for pid in (51, 52, 53)]
        session.add_all(teams)
        session.flush()
        for i, (name, days) in enumerate([("比甲", 1), ("欧冠", -2)]):
            session.add(
                Match(
                    match_id=f"apif:{420 + i}",
                    source="apif",
                    league=name,
                    home_team_id=teams[0].id,
                    away_team_id=teams[1 + i].id,
                    kickoff_utc=(now + timedelta(days=days)).isoformat(),
                    status="scheduled" if days > 0 else "finished",
                )
            )
        session.flush()
        scope, _ = people_teams(session, now, aliases={})
        assert {row.provider_id for row in scope} == {51, 53}
        assert not any(row.upcoming for row in scope)


def test_crop_keeps_only_earlier_duplicate_and_repairs_current_flags(caplog):
    def season(year, start, end, flag, *, current=False):
        return dict(
            year=year,
            start=start,
            end=end,
            current=current,
            coverage=dict(
                fixtures=dict(
                    statistics_fixtures=flag, statistics_players=flag, events=flag, lineups=flag
                ),
                injuries=flag,
            ),
        )

    seasons = [
        season(2025, "2025-05-01", "2025-06-01", False),
        season(2025, "2025-01-01", "2025-03-01", True),
        season(2026, "2026-01-01", "2026-09-20", False, current=True),
        season(2024, "2286-11-20", "1970-01-01", True),
    ]

    def crop():
        doc = dict(
            get="leagues",
            errors=[],
            results=2,
            paging=dict(current=1, total=1),
            response=[dict(league=dict(id=i), seasons=seasons) for i in (41, 42)],
        )
        return crop_catalogue(json.dumps(doc).encode(), {"42": {"history_only": True}, "41": {}})

    for _ in range(2):
        result = crop()
        flags = result["leagues"]["42"]
        assert all(flags["2024"].values()) and "2024" not in result["season_windows"]["42"]
        assert all(flags["2025"].values()) and all(flags["2026"].values())
        assert result["season_windows"]["42"]["2025"][0] == "2025-01-01"
        assert not any(result["leagues"]["41"]["2026"].values())
        assert "42/2025" in caplog.text
        seasons.reverse()
    seasons[0]["coverage"]["fixtures"]["events"] = 0
    with pytest.raises(ValueError, match="布尔值"):
        crop()


def test_every_archived_start_and_next_boundary_round_trip(registered):
    data = json.loads(CATALOGUE_PATH.read_bytes())
    for code, entry in registered.items():
        league = entry["config"]["league"]
        years = sorted(data["leagues"][code])
        assert list(map(int, years)) == entry["config"]["catalogue_seasons"]
        windows = data["season_windows"][code]
        for i, year in enumerate(years):
            if int(year) < 2023:
                continue
            low, high = season_bounds(year, league)
            if year in windows:
                assert low == pd.Timestamp(windows[year][0], tz="UTC")
            assert (
                season_for(low, league)
                == season_for(high - pd.Timedelta(nanoseconds=1), league)
                == year
            )
            if i < len(years) - 1:
                assert next_season(year, league) == years[i + 1]
            else:
                assert high == low + pd.DateOffset(years=1)
                assert season_for(high, league) == str(int(year) + 1)
                assert season_for(low + pd.DateOffset(years=3), league) == str(int(year) + 3)


def test_bad_and_repeated_windows_and_calendar_transition(registered):
    data = json.loads(CATALOGUE_PATH.read_bytes())
    for code in ("369", "393", "394", "1199"):
        league = registered[code]["config"]["league"]
        assert "2025" not in data["season_windows"][code] and "2025" in data["leagues"][code]
        assert season_for("2025-11-10T01:00Z", league) == "2025"
    for code, year, day in (("542", "2021", "2020-10-25"), ("379", "2020", "2020-02-29")):
        assert data["season_windows"][code][year][0] == day
        assert season_for(day + "T00:00Z", registered[code]["config"]["league"]) == year
    vietnam = registered["340"]["config"]["league"]
    assert season_for("2023-10-19T23:59Z", vietnam) == "2023"
    assert season_for("2023-10-20T00:00Z", vietnam) == "2024"
    assert season_for("2023-10-20T00:00Z", vietnam, legacy=True) == "2324"
    assert season_bounds("2324", vietnam, legacy=True)[0] == pd.Timestamp("2023-07-01T00:00Z")
