"""Season rules and strict pre-kickoff table eligibility (T193)."""

from pathlib import Path

import pandas as pd
import pytest

from zucai.predict import seasons
from zucai.predict.goal_pricing.history import _Schedule
from zucai.predict.goal_pricing.league_standings import (
    LeagueTables,
    LeagueZone,
    league_round,
    read_league_zones,
)


@pytest.mark.parametrize("league", ["韩职K2", "挪甲", "瑞典超甲", "日乙", "中超"])
def test_calendar_and_legacy_boundaries(league):
    stamp = "2025-03-01T00:00Z"
    assert seasons.season_for(stamp, league) == "2025"
    assert seasons.season_bounds("2025", league) == (
        pd.Timestamp("2025-01-01T00:00Z"),
        pd.Timestamp("2026-01-01T00:00Z"),
    )
    assert seasons.season_for(stamp, league, legacy=True) == "2425"
    assert seasons.season_bounds("2425", league, legacy=True) == (
        pd.Timestamp("2024-07-01T00:00Z"),
        pd.Timestamp("2025-07-01T00:00Z"),
    )


def test_unaffected_leagues_keep_their_rules():
    for league, label in (("英超", "2425"), ("瑞超", "2025"), ("日职", "2025")):
        stamp = "2025-03-01T00:00Z"
        assert seasons.season_for(stamp, league) == label
        assert seasons.season_for(stamp, league, legacy=True) == label
        assert seasons.season_bounds(label, league) == seasons.season_bounds(
            label, league, legacy=True
        )


def test_csl_delayed_finish_is_not_reused_in_2022():
    assert "中超" not in seasons.CALENDAR_LEAGUES
    assert seasons.season_for("2022-01-12T08:00Z", "中超") == "2021"
    assert seasons.season_for("2022-06-03T12:00Z", "中超") == "2022"
    boundaries = ["2020-01", "2021-01", "2022-02", "2023-01", "2024-01"]
    for year, (start, end) in enumerate(zip(boundaries[:-1], boundaries[1:], strict=True), 2020):
        low, high = seasons.season_bounds(str(year), "中超")
        assert low == pd.Timestamp(f"{start}-01T00:00Z")
        assert high == pd.Timestamp(f"{end}-01T00:00Z")
        assert seasons.season_for(low, "中超") == str(year)
        assert seasons.season_for(high - pd.Timedelta(seconds=1), "中超") == str(year)
        assert seasons.next_season(str(year), "中超") == str(year + 1)


def test_j2_transition_and_first_cross_year_season():
    for label in ("2026T", "2627"):
        assert seasons.season_bounds(label, "日乙") == seasons.season_bounds(label, "日职")
    assert seasons.season_for("2026-07-31T23:59Z", "日乙") == "2026T"
    assert not seasons.season_is_complete_eligible("2026T", "日乙")
    assert seasons.season_for("2026-08-01T00:00Z", "日乙") == "2627"
    assert seasons.latest_complete_seasons("2027-08-01T00:00Z", "日乙") == ["2025", "2627"]


def test_schedule_cache_separates_formal_and_full_on_the_same_day():
    rows = []
    for day in ("2024-06-01", "2024-11-01", "2025-02-22"):
        kickoff = pd.Timestamp(day, tz="UTC")
        rows.append(
            dict(
                home_id=1,
                away_id=2,
                kickoff_utc=kickoff,
                available_utc=kickoff + pd.Timedelta(hours=3),
            )
        )
    target = dict(league="中超", home_id=1, kickoff_utc=pd.Timestamp("2025-03-01T12:00Z"))
    for full, expected in ((False, 2), (True, 1), (False, 2)):
        schedule = _Schedule(rows, full_profile=full)
        schedule.advance(target["kickoff_utc"])
        assert schedule.context(target, "home")["season_games"] == expected


@pytest.mark.parametrize(
    ("labels", "expected"),
    [
        (
            ["Regular Season - 1", "Regular Stage 2", "League Stage 3", "Matchday 4", "Round 6"],
            True,
        ),
        (["Playoffs", "Play-off", "Play Offs", "Promotion", "Relegation Round"], False),
        (["Championship Round", "Finals", "Semi-final", "附加赛", "升降级", "决赛"], False),
        (["Round of 16", "ROUND OF 32 - 1", "Play-In Round", "play-in"], False),
        (["1st Place", "2nd Place", "3rd Place", "4TH PLACE", "21st Place"], False),
        (["Round 0", "Round 7"], False),
        ([None, "", "Round of", "Group A", "Unknown Stage", "Round 3 postponed"], None),
    ],
)
def test_round_classification(labels, expected):
    for label in labels:
        assert league_round(label, 6) is expected, label


def test_all_configured_seasons_have_valid_rules_and_sources():
    zones = read_league_zones()
    # 2027 年起的季由 T239 的出处表和它自己的测试管。
    before_2027 = [
        zone
        for (league, season), zone in zones.items()
        if seasons.season_bounds(season, league)[0].year < 2027
    ]
    assert len(before_2027) == 15 + 127 + 36 + 1
    assert sum(z.format is None for z in before_2027) == 15 + 127
    for (league, season), zone in zones.items():
        low, high = seasons.season_bounds(season, league)
        assert low < high and seasons.season_for(low, league) == season
        assert zone.teams >= 3
        if zone.format is None:
            assert zone.rounds == 2 * (zone.teams - 1)
        assert zone.evidence and all(url.startswith("https://") for url in zone.evidence)


def test_added_zones_match_the_approved_season_evidence():
    source = Path(__file__).resolve().parents[1] / "docs/tasks/T193-evidence.md"
    zones = read_league_zones()
    seen = set()
    league = None
    for line in source.read_text(encoding="utf-8").splitlines():
        if line.startswith("### "):
            league = line[4:].strip()
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.split("|")[1:]]
        if not cells[0].isdigit():
            continue
        key = league, cells[0]
        assert key not in seen
        seen.add(key)
        teams, rounds, slots, ceiling, relegation = map(int, cells[1:6])
        zone = zones[key]
        assert (zone.teams, zone.rounds) == (teams, rounds)
        assert (zone.europe_slots, zone.europe_ceiling) == (slots, ceiling)
        assert zone.relegation_slots == relegation
        assert cells[6] in zone.evidence
        assert zone.format is None
        approved = league in {"英冠", "法乙", "日职", "挪超", "瑞超", "巴甲"} or (
            league in {"英超", "西甲", "意甲", "德甲", "法甲", "荷甲", "葡超"}
            and cells[0] == "2122"
        )
        assert zone.regular_only is approved
    assert len(seen) == 127
    assert sum(zones[key].regular_only for key in seen) == 43


@pytest.mark.parametrize(("home", "away"), [(1, 2), (2, 1)])
def test_one_finished_or_unknown_team_blocks_both_sides(home, away):
    zone = LeagueZone(3, 4, 1, 1, False, ("https://example.org/2025",))
    results = [
        dict(
            match_id=str(day),
            league="中超",
            kickoff_utc=f"2025-03-0{day}T11:00Z",
            available_utc=f"2025-03-0{day}T14:00Z",
            home_id=h,
            away_id=a,
            home_goals=1,
            away_goals=0,
        )
        for day, (h, a) in enumerate([(1, 2), (3, 1), (2, 1), (1, 3)], 1)
    ]
    tables = LeagueTables(results, {("中超", "2025"): zone})
    target = dict(
        match_id="target",
        league="中超",
        home_id=home,
        away_id=away,
        kickoff_utc="2025-03-05T11:00Z",
    )
    at = results[-1]["available_utc"]
    for side in ("home", "away"):
        # The final result becomes usable strictly after the cutoff.
        visible = tables.context(target, side, at)
        assert visible["played"] == (3 if target[f"{side}_id"] == 1 else 2)
        assert tables.context(target, side, "2025-03-04T14:01Z") is None
        for other in ("home_id", "away_id"):
            assert tables.context({**target, other: 4}, side, at) is None
