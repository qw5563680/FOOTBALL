"""Offline standings checks. The four-team examples are independent of the live archive."""

from dataclasses import replace

import pytest

from zucai.predict.base import utc
from zucai.predict.goal_pricing import league_standings as ls
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, _season_members
from zucai.predict.goal_pricing.league_standings import LeagueTables, LeagueZone

KEY = ("测试联赛", "2627")
SOURCE = "https://example.org/2627"
FIXED = LeagueZone(4, 3, 1, 1, True, (SOURCE,), format="fixed")
SPLIT = replace(
    FIXED,
    format="split",
    rounds=5,
    after=3,
    groups=(2, 2),
    group_rounds=(2, 1),
    tiebreak=("goals", "difference"),
)
EAST_WEST = replace(
    FIXED, format="conferences", members=(("A", "D"), ("B", "C")), relegation_slots=0, rounds=4
)


def match(i, h, a, *, label=None, score=(1, 0), known=None):
    return dict(
        match_id=f"m{i}",
        league=KEY[0],
        home_id=h,
        away_id=a,
        home=chr(64 + h),
        away=chr(64 + a),
        kickoff_utc=f"2026-09-{i:02d}T12:00Z",
        available_utc=f"2026-09-{known or i:02d}T15:00Z",
        home_goals=score[0],
        away_goals=score[1],
        round_name=label,
    )


GAMES = [
    match(i, h, a) for i, (h, a) in enumerate([(1, 4), (2, 3), (1, 3), (2, 4), (1, 2), (3, 4)], 1)
]


def controls(rows, h, a, zone=SPLIT, *, at="2026-09-24T12:00Z", label=None):
    return LeagueTables(rows, {KEY: zone}).context(match(25, h, a, label=label), "home", at)


def values(*args, **kwargs):
    row = controls(*args, **kwargs)
    return tuple(
        row[k]
        for k in (
            "season_progress",
            "leader_pressure",
            "europe_pressure",
            "relegation_pressure",
            "no_stakes",
        )
    )


def test_five_values_before_and_after_split_and_in_conferences():
    assert values(GAMES[:2], 3, 4) == pytest.approx((0.2, 0.05, -0.05, 0, 0))
    # The split locks 9 and 6 points into the top half, 3 and 0 into the bottom.
    assert values(GAMES, 2, 1) == pytest.approx((0.6, 0.3, -0.3, 0.6, 0))
    assert values(GAMES, 3, 4) == pytest.approx((0.75, 0.75, -0.75, 0.75, 0))
    assert values(GAMES, 3, 4, replace(SPLIT, relegation_slots=0)) == (
        0.75,
        0.75,
        -0.75,
        None,
        0.75,
    )
    assert values(GAMES, 3, 4, replace(SPLIT, europe_ceiling=3, relegation_slots=0))[-1] == 0
    assert values(GAMES, 2, 3, EAST_WEST) == (0.75, 0.75, 0.75, None, 0)
    assert values(GAMES, 2, 3, replace(EAST_WEST, leader="conference")) == (0.75, 0, 0.75, None, 0)
    assert controls(GAMES, 2, 3, EAST_WEST)["rank"] == 1
    assert controls([*GAMES, match(7, 4, 3)], 3, 4) is None
    assert controls([*GAMES, match(7, 2, 1)], 2, 1)["remaining"] == 1


def test_split_rank_stays_within_group_and_tiebreak_is_not_team_id():
    draws = [dict(r, home_goals=0) for r in GAMES]
    assert controls(draws, 1, 2) is None
    # B wins 1-0 and loses 0-1. C wins 4-3 and loses 0-3. Both have a draw.
    rows = [
        match(1, 1, 4),
        match(2, 2, 3, score=(0, 0)),
        match(3, 1, 3, score=(3, 0)),
        match(4, 2, 4),
        match(5, 1, 2),
        match(6, 3, 4, score=(4, 3)),
    ]
    assert controls(rows, 3, 1)["rank"] == 2
    assert controls(rows, 2, 1, replace(SPLIT, tiebreak=("difference", "goals")))["rank"] == 2
    assert controls([*rows, match(7, 2, 4)], 2, 1, replace(SPLIT, group_rounds=(2, 2)))["rank"] == 3


def test_invalid_matches_and_late_results_rebuild_the_prefix():
    assert controls([*GAMES, match(7, 1, 3)], 2, 1) is None
    assert controls([*GAMES[:2], match(3, 4, 1)], 2, 1) is None
    assert controls([dict(GAMES[0], home="other"), *GAMES[1:]], 2, 3, EAST_WEST) is None
    delayed = [*GAMES[:3], match(4, 2, 4, known=9), *GAMES[4:], match(7, 2, 1)]
    assert controls(delayed, 2, 1, at="2026-09-09T15:00Z") is None
    assert controls(delayed, 2, 1, at="2026-09-09T15:01Z") == controls(
        [*GAMES, match(7, 2, 1)], 2, 1
    )
    assert controls(delayed, 2, 1)["played"] == 4


@pytest.mark.parametrize("zone", [FIXED, SPLIT, EAST_WEST, replace(FIXED, format=None, rounds=6)])
def test_incremental_states_equal_full_kickoff_rebuild_for_every_known_set(zone):
    for days in (range(1, 9), [1, 4, 3, 6, 9, 7, 8, 8], [6, 6, 6, 6, 6, 6, 7, 8]):
        rows = [
            dict(r, available_utc=f"2026-09-{day:02}T18:00Z")
            for day, r in zip(days, [*GAMES, match(7, 2, 1), match(8, 4, 3)], strict=True)
        ]
        rows.append(dict(rows[0], match_id="other-source"))
        timeline = LeagueTables(rows, {KEY: zone})._checkpoints
        assert timeline == LeagueTables(reversed(rows), {KEY: zone})._checkpoints
        clocks, states = timeline[KEY]
        for (at, _), snapshot in zip(clocks, states, strict=True):
            known = {
                g.identity: g
                for r in rows
                if utc(r["available_utc"]) <= at
                for g in [ls._Game.from_row(r)]
            }
            assert snapshot == ls._Table(zone).extend(known.values())


def test_unlabelled_playoff_both_skip_rules_and_ambiguity():
    base = GAMES[:5]  # A and B are done. C and D each need one more game.
    assert controls(base, 3, 4, FIXED)["remaining"] == 1
    assert controls([*base, match(6, 1, 5)], 3, 4, FIXED) == controls(base, 3, 4, FIXED)
    assert controls([*base, match(6, 5, 6)], 3, 4, FIXED) is None
    assert controls([*base, match(6, 1, 3)], 3, 4, FIXED) is None
    table = LeagueTables([*GAMES, match(7, 5, 6)], {KEY: FIXED})
    assert table._checkpoints[KEY][1][-1] == table._checkpoints[KEY][1][-2] is not None
    assert controls(GAMES, 1, 2, FIXED) is None


@pytest.mark.parametrize(
    "label",
    [
        "Championship Round - 1",
        "Championship Group - 99",
        "Relegation Round - 8",
        "RELEGATION GROUP - 2",
    ],
)
def test_numbered_split_games_count_but_are_not_proven(label):
    game = match(7, 1, 2, label=label)
    assert controls(GAMES, 1, 2, label=label)["played"] == 3
    assert controls([*GAMES, game], 1, 2)["played"] == 4
    assert not MotivationSchedule([game], {KEY: SPLIT})._by_id["m7"].proof
    assert ls.league_round(label) is (None if label.startswith("Championship Group") else False)


@pytest.mark.parametrize(
    "label",
    [
        "Relegation Round",
        "Relegation",
        "Final",
        "Conference League Play-offs - Final",
        "mls cup - Round 2",
    ],
)
def test_other_postseason_is_excluded(label):
    assert controls(GAMES, 1, 2, label=label) is None
    assert controls([*GAMES, match(7, 1, 2, label=label)], 1, 2)["played"] == 3


@pytest.mark.parametrize("zone", [SPLIT, FIXED, EAST_WEST])
def test_matchday_with_byes_and_schedule_caps(zone):
    late = match(8, 1, 2, label="Regular Season - 99")
    assert controls(
        [dict(GAMES[0], round_name=late["round_name"]), GAMES[1]],
        1,
        2,
        zone,
        label=late["round_name"],
    )
    assert not controls(
        GAMES[:2], 1, 2, replace(FIXED, format=None, rounds=6), label=late["round_name"]
    )
    rows = [*GAMES, match(7, 1, 2), late]
    sched = MotivationSchedule(rows, {KEY: zone})
    assert sched._by_id["m8"].proof == "regular_round"
    assert sched._by_id["m6"].proof == "fixed_round_robin"
    assert sched._by_id["m7"].proof == ("fixed_round_robin" if zone == EAST_WEST else None)


def test_unlabelled_semis_do_not_reveal_the_winner_or_a_promotion_game():
    semi, final = match(7, 5, 6), match(10, 5, 7)
    # Include enough league games that every entrant outranks all visitors.
    fixtures = [*GAMES, semi, final, match(11, 2, 8)]
    zone = replace(FIXED, format=None, rounds=6)
    for rows in [GAMES, fixtures]:
        sched = MotivationSchedule(rows, {KEY: zone})
        assert _season_members(sched._fixtures, {KEY: zone})[KEY] == {1, 2, 3, 4}
        assert sched._by_id["m2"].proof == "fixed_round_robin"
    assert all(not sched._by_id[r["match_id"]].proof for r in fixtures[6:])
    for side in ("home", "away"):
        assert sched.next_match(semi, side, "2026-09-07T11:00Z") is None
    assert not MotivationSchedule(GAMES[:1], {KEY: zone})._by_id["m1"].proof


def test_schedule_counts_cancelled_games_and_breaks_ties_without_using_results():
    temporary = [dict(match(i, 5, 2), status="cancelled") for i in (1, 2)]
    rows = [*temporary, *[dict(r, match_id="regular" + r["match_id"]) for r in GAMES]]
    sched = MotivationSchedule(reversed(rows), {KEY: FIXED})
    assert _season_members(sched._fixtures, {KEY: FIXED})[KEY] == {1, 2, 3, 4}
    assert not sched._by_id["m1"].proof
    same = [match(1, 4, 3), dict(match(1, 2, 1), match_id="other"), match(2, 5, 6)]
    sched = MotivationSchedule(same, {KEY: FIXED})
    assert _season_members(sched._fixtures, {KEY: FIXED})[KEY] == {1, 2, 3, 4}
    three = replace(FIXED, teams=3)
    assert _season_members(sched._fixtures, {KEY: three})[KEY] == {1, 2, 3}
