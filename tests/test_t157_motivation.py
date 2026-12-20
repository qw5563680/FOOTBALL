import json

import pandas as pd
import pytest

from zucai.predict.goal_pricing.known_schedule import (
    CupResultHistory,
    MotivationSchedule,
    conditional_schedule_audit,
)
from zucai.predict.goal_pricing.league_standings import LeagueTables, LeagueZone, read_league_zones

ZONE = {("测试联赛", "2627"): LeagueZone(4, 6, 1, 1, True, ("https://example.com/rules",))}


def match(key, day, league, home, away, round_name=None, *, hour=12):
    return dict(
        match_id=key,
        kickoff_utc=f"2026-09-{day:02}T{hour:02}:00Z",
        league=league,
        home_id=home,
        away_id=away,
        round_name=round_name,
    )


def result(row, home, away, *, hours=3):
    return dict(
        row,
        home_goals=home,
        away_goals=away,
        available_utc=pd.Timestamp(row["kickoff_utc"]) + pd.Timedelta(hours=hours),
    )


def test_next_regular_match_exact_eight_days_and_unknown_playoff():
    target = match("target", 1, "测试联赛", 1, 2)
    playoff = match("playoff", 2, "测试联赛", 1, 3, "Promotion Play-offs - Final")
    no_confirmed_type = match("unknown", 3, "测试联赛", 1, 3, "Unknown Stage")
    regular = match("regular", 9, "测试联赛", 1, 4, "Regular Season - 4")
    beyond = match("beyond", 10, "测试联赛", 1, 4, "Regular Season - 5")
    at = "2026-09-01T11:00Z"
    schedule = MotivationSchedule((target, playoff, no_confirmed_type, regular, beyond), ZONE)
    assert schedule.next_match(target, "home", at) == {
        "days": 8.0,
        "kind": "league",
        "match_id": "regular",
        "kickoff_utc": "2026-09-09T12:00:00+00:00",
        "league": "测试联赛",
        "proof": "regular_round",
    }
    assert (
        MotivationSchedule((target, playoff, beyond), ZONE).next_match(target, "home", at) is None
    )


def test_league_without_round_needs_fixed_regular_structure_and_available_count():
    target = match("target", 1, "测试联赛", 1, 2)
    games = [match(f"g{i}", i + 1, "测试联赛", 1, 3) for i in range(1, 8)]
    # Fill the fourth league place so the unlabelled schedule has a complete roster.
    games.append(match("other", 1, "测试联赛", 2, 4))
    at = "2026-09-01T11:00Z"
    fixed = MotivationSchedule([target, *games], ZONE)
    hit = fixed.next_match(target, "home", at)
    assert (hit["match_id"], hit["proof"]) == ("g1", "fixed_round_robin")
    at_end = dict(target, kickoff_utc="2026-09-06T12:00Z")
    assert fixed.next_match(at_end, "home", at_end["kickoff_utc"]) is None
    unknown = {("测试联赛", "2627"): LeagueZone(4, 6, 1, 1, False, ("https://example.com/rules",))}
    assert MotivationSchedule([target, *games], unknown).next_match(target, "home", at) is None


def test_next_cup_cannot_use_a_round_depending_on_either_side_and_crop_keeps_proof():
    target = match("target", 3, "测试联赛", 1, 2)
    current = match("current", 2, "德国杯", 1, 3, "Quarter-finals")
    conditional = match("conditional", 4, "德国杯", 1, 4, "Semi-finals")
    other_confirmed = match("confirmed", 5, "欧冠", 1, 5, "League Stage - 4")
    schedule = MotivationSchedule((target, current, conditional, other_confirmed), ZONE)
    before_current = "2026-09-01T08:00Z"
    after_current = "2026-09-03T08:00Z"
    for at, expected in ((before_current, "confirmed"), (after_current, "conditional")):
        actual = schedule.next_match(target, "home", at)
        assert actual["match_id"] == expected
        assert schedule.truncated(at).next_match(target, "home", at) == actual
    assert "conditional" not in schedule.truncated(before_current).rounds
    assert conditional_schedule_audit() is True


def test_cup_type_uses_own_league_and_rejects_conflicting_rounds():
    cup = match("target", 1, "欧冠", 1, 2, "League Stage - 1")
    domestic = match("domestic", 3, "测试联赛", 1, 3, "Regular Season - 3")
    contradicted = dict(domestic, match_id="duplicate", round_name="Promotion Play-offs")
    later = match("later", 4, "测试联赛", 1, 4, "Regular Season - 4")
    at = "2026-09-01T11:00Z"
    schedule = MotivationSchedule((cup, domestic, contradicted, later), ZONE)
    assert schedule.next_match(cup, "home", at)["kind"] == "other"
    assert schedule.next_match(cup, "home", at, domestic_league="测试联赛")["kind"] == "league"
    assert schedule.next_match(cup, "home", at)["match_id"] == "later"


def test_standings_cutoff_points_spots_and_latest_inputs():
    league = "测试联赛"
    rows = [
        result(match("ab", 1, league, 1, 2), 2, 0),
        result(match("cd", 1, league, 3, 4), 1, 0),
        result(match("ac", 2, league, 1, 3), 0, 0),
        result(match("bd", 2, league, 2, 4), 1, 0),
        result(match("future", 3, league, 1, 4), 9, 9),
    ]
    target = match("target", 4, league, 2, 4)
    # This availability clock is exactly at the cutoff and must not enter either table.
    cutoff = "2026-09-02T16:00Z"
    tables = LeagueTables(rows, ZONE)
    context = tables.context(target, "home", cutoff)
    assert (context["played"], context["remaining"], context["points"], context["rank"]) == (
        2,
        4,
        3,
        3,
    )
    assert tuple(context[key] for key in ("gap_leader", "gap_europe", "gap_relegation")) == (
        1,
        -1,
        3,
    )
    assert context["season_progress"] == pytest.approx(1 / 3)
    assert context["leader_pressure"] == pytest.approx(1 / 36)
    assert context["europe_pressure"] == pytest.approx(-1 / 36)
    assert context["relegation_pressure"] == pytest.approx(1 / 12)
    assert context["no_stakes"] == 0.0
    assert tables.context(target, "away", cutoff)["gap_relegation"] == -3
    assert tables.context(target, "home", "2026-09-02T15:00Z")["points"] == 0
    assert LeagueTables(rows[:-1], ZONE).context(target, "home", cutoff) == context
    changed = [*rows[:-1], dict(rows[-1], home_goals=0, away_goals=5)]
    assert LeagueTables(changed, ZONE).context(target, "home", cutoff) == context
    assert tables.context(dict(target, league="无配置"), "home", cutoff) is None


def test_math_no_stakes_and_season_results_dont_include_playoff():
    league = "测试联赛"
    rows = [
        result(match(f"{home}{away}", day, league, home, away), int(home < away), int(away < home))
        for day, (home, away) in enumerate(
            ((h, a) for h in range(1, 5) for a in range(1, 5) if h != a),
            1,
        )
    ]
    # Keep one game for each target club so this is still a pre-round context.
    rows = [row for row in rows if row["match_id"] not in {"42", "43"}]
    rows.append(result(match("extra", 15, league, 2, 3, "Playoffs - Final"), 1, 0))
    target = match("target", 18, league, 2, 3)
    context = LeagueTables(rows, ZONE).context(target, "home", "2026-09-17T10:00Z")
    assert (context["played"], context["points"], context["gap_leader"]) == (5, 9, 9)
    assert context["mathematically_no_stakes"] is True
    assert context["no_stakes"] == pytest.approx(5 / 6)


def test_nonvisible_cup_progress_does_not_imply_exit_and_group_stage_still_active():
    league = "欧冠"
    group = result(match("group", 1, league, 1, 2, "Group A - 2"), 1, 1)
    other_group = result(match("othergroup", 2, league, 3, 4, "Group B - 3"), 2, 1)
    own = result(match("own", 4, "德国杯", 1, 5, "Quarter-finals"), 0, 1)
    later = result(match("later", 6, "德国杯", 5, 6, "Semi-finals"), 0, 0)
    target = match("target", 9, "测试联赛", 1, 2)
    schedule = MotivationSchedule((group, other_group, own, later, target), ZONE)
    results = CupResultHistory((group, other_group, own, later), schedule)
    before = results.context(target, "home", "2026-09-06T15:00Z")
    after = results.context(target, "home", "2026-09-06T15:01Z")
    assert before == {"europe": 1, "domestic_cup": None}
    assert after == {"europe": 1, "domestic_cup": 0}
    assert results.context(target, "away", "2026-09-01T14:00Z") == {
        "europe": None,
        "domestic_cup": None,
    }


def test_config_has_sources_per_season_and_rejects_missing_fields(tmp_path):
    zones = read_league_zones()
    for league in ("英超", "西甲", "意甲", "德甲", "法甲"):
        for season in ("2425", "2526", "2627"):
            zone = zones[league, season]
            assert zone.teams == (18 if league in {"德甲", "法甲"} else 20)
            assert zone.regular_only == (league in {"英超", "西甲"})
    assert all(zone.evidence for zone in zones.values())
    incomplete = tmp_path / "bad.json"
    incomplete.write_text(json.dumps({"schema_version": 1, "leagues": {"英超": {"2627": {}}}}))
    with pytest.raises(ValueError, match="字段缺失"):
        read_league_zones(incomplete)
