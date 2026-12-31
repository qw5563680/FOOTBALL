"""2027 年起的新赛季（T239）：配置和出处表逐行相同，开踢以后建得出积分表。"""

from itertools import pairwise
from pathlib import Path

import pandas as pd
import pytest

from zucai.predict.goal_pricing.league_standings import LeagueTables, read_league_zones
from zucai.predict.seasons import season_bounds

SHEET = Path(__file__).resolve().parents[1] / "docs/tasks/T239-evidence.md"
FORMATS = {"双循环": None, "固定场数": "fixed", "分段": "split", "分区": "conferences"}


def _sheet():
    lines = SHEET.read_text(encoding="utf-8").splitlines()
    rows = [[cell.strip() for cell in line.split("|")[1:-1]] for line in lines]
    return [row for row in rows if len(row) == 11 and row[1].isdigit()]


def test_new_seasons_equal_the_evidence_sheet():
    zones = read_league_zones()
    rows = _sheet()
    assert sorted((row[0], row[1]) for row in rows) == sorted(
        (league, season)
        for league, season in zones
        if season_bounds(season, league)[0].year >= 2027
    )
    for league, season, *numbers, regular_only, evidence, _ in rows:
        zone = zones[league, season]
        teams, rounds, layout, slots, ceiling, relegation = numbers
        assert (zone.teams, zone.rounds) == (int(teams), int(rounds))
        assert zone.format == FORMATS[layout]
        assert (zone.europe_slots, zone.europe_ceiling) == (int(slots), int(ceiling))
        assert zone.relegation_slots == int(relegation)
        assert zone.regular_only is {"是": True, "否": False}[regular_only]
        assert zone.evidence == tuple(url.strip() for url in evidence.split("；"))


def test_short_american_season_keeps_the_two_conferences():
    zones = read_league_zones()
    assert zones["美职", "2027"].members == zones["美职", "2026"].members
    assert zones["美职", "2027"].leader == "league"


@pytest.mark.parametrize("row", _sheet(), ids=lambda row: "-".join(row[:2]))
def test_table_forms_as_soon_as_every_team_has_played(row):
    league, season = row[:2]
    zone = read_league_zones()[league, season]
    start, end = season_bounds(season, league)
    groups = zone.members or (tuple(f"合成{i}队" for i in range(1, zone.teams + 1)),)
    ids = {name: i for i, name in enumerate((n for group in groups for n in group), 1)}
    games = []
    for group in groups:
        for day, (home, away) in enumerate(pairwise(group), 60):
            kickoff = start + pd.Timedelta(days=day)
            games.append(
                dict(
                    match_id=f"apif:{ids[home]}",
                    league=league,
                    kickoff_utc=kickoff,
                    available_utc=kickoff + pd.Timedelta(hours=3),
                    round_name=f"Regular Season - {day - 59}",
                    home=home,
                    away=away,
                    home_id=ids[home],
                    away_id=ids[away],
                    home_goals=1,
                    away_goals=0,
                )
            )
    first, third = groups[0][0], groups[0][2]
    kickoff = start + pd.Timedelta(days=120)
    assert kickoff < end
    target = dict(
        match_id="apif:9999",
        league=league,
        kickoff_utc=kickoff,
        round_name="Regular Season - 5",
        home_id=ids[first],
        away_id=ids[third],
    )
    tables = LeagueTables(games, {(league, season): zone})
    for side, played in (("home", 1), ("away", 2)):
        value = tables.context(target, side, kickoff)
        assert (value["played"], value["remaining"]) == (played, zone.rounds - played)
        assert value["season_progress"] == played / zone.rounds
        assert (value["relegation_pressure"] is None) is (zone.relegation_slots == 0)
    # 差一队没踢过就还没有表。
    tables = LeagueTables(games[:-1], {(league, season): zone})
    assert tables.context(target, "home", kickoff) is None
