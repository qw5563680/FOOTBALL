"""One game stored in several rows is one game in the calendar the new model reads."""

from dataclasses import replace

import pandas as pd
import pytest

from test_t142_history import KICKOFF, _fixture, db_session  # noqa: F401
from zucai.predict.goal_pricing.history import HistoryCorpus
from zucai.predict.goal_pricing.known_schedule import CupResultHistory, MotivationSchedule
from zucai.predict.goal_pricing.league_standings import LeagueZone
from zucai.predict.goal_pricing.t164_context import DailySchedule

KEY = ("测试联赛", "2627")
ONCE = LeagueZone(4, 6, 1, 1, True, ("https://example.org/2627",))
UNNAMED = 99
EARLY = "2026-08-31T12:00Z"


def game(key, day, home, away, label=None, *, hour=12, source="apif", league=KEY[0], status=None):
    return dict(
        match_id=key,
        source=source,
        league=league,
        home_id=home,
        away_id=away,
        kickoff_utc=f"2026-09-{day:02}T{hour:02}:00Z",
        round_name=label and f"Regular Season - {label}",
        status=status or "scheduled",
    )


def upcoming(rows, row, side="home", zone=ONCE, at=EARLY):
    found = MotivationSchedule(rows, {KEY: zone}, full_profile=True).next_match(row, side, at)
    return found and found["match_id"]


@pytest.mark.parametrize("hours", [1, 24])
@pytest.mark.parametrize("side", ["home", "away"])
def test_the_other_copy_of_a_game_is_not_its_next_match(hours, side):
    first = game("fd:1", 1, 1, 2, source="fd")
    copy = game("apif:1", 1 + hours // 24, 1, 2, 1, hour=12 + hours % 24)
    then = [game("apif:2", 6, 1, 3, 2), game("apif:3", 6, 4, 2, 2)]
    expected = "apif:2" if side == "home" else "apif:3"
    for row in (first, copy):
        assert upcoming([first, copy, *then], row, side) == expected


@pytest.mark.parametrize(
    "change",
    [
        dict(source="apif"),
        dict(round_name="Regular Season - 2"),
        dict(kickoff_utc="2026-09-02T13:00Z"),
    ],
)
def test_two_rows_of_one_source_or_two_rounds_or_further_apart_stay_two_games(change):
    first = game("a", 1, 1, 2, 1)
    second = dict(game("b", 2, 1, 2, source="fd"), **change)
    second["round_name"] = second["round_name"] or "Regular Season - 1"
    assert upcoming([first, second], first) == "b"


def test_two_copies_of_the_next_game_do_not_hide_it():
    row = game("fd:1", 1, 1, 2, source="fd")
    copies = [game("apif:2", 5, 1, 3, 2), game("apif:3", 5, 1, UNNAMED, 2)]
    assert upcoming([row, *copies], row) == "apif:2"
    # A second competition at the same instant still leaves the next match unknown.
    cup = game("cup", 5, 1, 4, league="欧冠")
    assert upcoming([row, copies[0], cup], row) is None


def test_a_copy_with_an_unnamed_opponent_does_not_fill_the_season():
    sides = [(1, 2), (1, 3), (1, 4), (2, 1), (3, 1), (4, 1)]
    played = [game(f"fd:{i}", 3 * i, h, a, source="fd") for i, (h, a) in enumerate(sides, 1)]
    copies = [
        game(f"apif:{i}", 3 * i, *(UNNAMED if t != 1 else 1 for t in pair), label=i)
        for i, pair in enumerate(sides[:3], 1)
    ]
    others = [game("fd:x", 1, 2, 3, source="fd"), game("fd:y", 1, 3, 4, source="fd")]
    rows = [*played, *copies, *others]
    assert upcoming(rows, played[4], "away") == "fd:6"


def test_a_copy_stored_earlier_does_not_let_the_cup_look_ahead():
    copy = game("apif:1", 1, 1, 2, league="德国杯", hour=11)
    row = game("fd:1", 1, 1, 2, league="德国杯", source="fd")
    later = game("apif:2", 4, 1, 3, league="德国杯")
    schedule = MotivationSchedule([copy, row, later], {}, full_profile=True)
    at = row["kickoff_utc"]
    assert schedule.next_match(row, "home", at) is None
    assert schedule.truncated(at).next_match(row, "home", at) is None
    assert CupResultHistory([], schedule).context(row, "home", at)["domestic_cup"] == 1
    assert schedule.clock(row, at).hour == 11
    assert schedule.clock(row, EARLY).day == 31


def season(sides=((1, 2), (3, 1), (1, 4), (2, 1), (1, 3), (4, 1))):
    return [game(f"g{i}", 3 * i, h, a, i) for i, (h, a) in enumerate(sides, 1)]


def test_a_cancelled_entry_is_ignored_once_the_season_is_full_without_it():
    rows = season()
    old = game("old", 7, UNNAMED, 1, 6, status="cancelled")
    assert upcoming([*rows, old], rows[1], "away") == "g3"
    # One game short of a season: nothing has replaced the cancelled one.
    assert upcoming([*rows[:-1], old], rows[1], "away") == "old"
    assert upcoming([*rows, dict(old, status="scheduled")], rows[1], "away") == "old"


def test_a_cancelled_entry_is_ignored_once_the_pairing_has_another_game():
    row, old = game("row", 1, 1, 2, 1), game("jc:1", 4, 1, 3, status="cancelled", source="jc")
    again = game("jc:2", 20, 1, 3, source="jc")
    roster = [game("r1", 2, 2, 4, 1), game("r2", 2, 4, 3, 1)]
    assert upcoming([row, old, *roster], row) == "jc:1"
    assert upcoming([row, old, again, *roster], row) is None
    # Where clubs meet more than once at home, the other game may be another round.
    twice = replace(ONCE, rounds=12)
    assert upcoming([row, old, again, *roster], row, zone=twice) == "jc:1"


def test_a_played_copy_keeps_the_game_when_the_other_row_is_cancelled():
    row = game("row", 1, 1, 2, 1)
    rows = [*season()[2:], game("jc:1", 4, 1, 3, status="cancelled", source="jc"), row]
    rows.append(game("apif:1", 4, 1, 3, 2))
    schedule = MotivationSchedule(rows, {KEY: ONCE}, full_profile=True)
    assert not schedule._row_fixture("jc:1").cancelled
    assert schedule.next_match(row, "home", EARLY)["kickoff_utc"].startswith("2026-09-04")


def test_only_the_calendar_sees_the_status(db_session):  # noqa: F811
    _fixture(db_session, "fd:1")
    _fixture(db_session, "fd:2", KICKOFF + pd.Timedelta(days=9)).status = "scheduled"
    db_session.flush()
    corpus = HistoryCorpus(db_session)
    assert {key: row["status"] for key, row in corpus._fixtures.items()} == {
        "fd:1": "finished",
        "fd:2": "scheduled",
    }
    assert "status" not in corpus._results
    assert "status" not in corpus.fixture("fd:1")


def test_two_copies_of_a_cup_draw_do_not_hide_it():
    row = game("fd:1", 1, 1, 2, source="fd")
    copies = [
        game("apif:2", 5, 1, 3, league="德国杯"),
        game("apif:3", 5, 1, UNNAMED, league="德国杯"),
    ]
    assert upcoming([row, *copies], row) == "apif:2"


def test_the_day_is_counted_from_the_earliest_copy():
    copies = [game(f"{s}:1", day, 1, 2, source=s) for day, s in enumerate(("fd", "apif", "jc"), 1)]
    copies = [dict(row, round_name="Regular Season - 1") for row in copies]
    assert upcoming(copies, copies[0]) == "jc:1"


def test_a_cancelled_entry_never_fills_the_season():
    rows = season()
    first = game("old1", 2, UNNAMED, 1, 6, status="cancelled")
    second = game("old2", 7, UNNAMED, 1, 6, status="cancelled")
    assert upcoming([*rows[:-1], first, second], rows[1], "away") == "old2"


def test_cup_results_after_the_earliest_copy_stay_unknown():
    row, copy = game("fd:1", 1, 1, 2, 1, source="fd"), game("apif:1", 2, 1, 2, 1)

    def known(key, day, sides, stage):
        cup = game(key, day, *sides, league="德国杯", hour=6)
        seen = f"2026-09-{day:02}T18:00Z"
        return dict(
            cup, round_name=stage, available_utc=seen, kickoff_utc=f"2026-09-{day:02}T06:00Z"
        )

    out = dict(known("cup:1", 1, (1, 5), "Round of 16"), kickoff_utc="2026-08-20T12:00Z")
    out["available_utc"] = "2026-08-20T20:00Z"
    later = known("cup:2", 1, (3, 4), "Quarter-finals")
    schedule = MotivationSchedule([row, copy, out, later], {KEY: ONCE}, full_profile=True)
    cups = CupResultHistory([out, later], schedule)
    assert cups.context(copy, "home", "2026-09-02T12:00Z")["domestic_cup"] is None
    alone = MotivationSchedule([copy, out, later], {KEY: ONCE}, full_profile=True)
    status = CupResultHistory([out, later], alone).context(copy, "home", "2026-09-02T12:00Z")
    assert status["domestic_cup"] == 0


def test_copies_at_one_instant_stay_together_beside_an_earlier_row():
    early = game("fd:1", 5, 1, 3, 2, source="fd")
    copies = [game("apif:1", 5, 1, 3, 2, hour=13), game("fd:2", 5, 1, 3, 2, hour=13, source="fd")]
    schedule = MotivationSchedule([early, *copies], {KEY: ONCE}, full_profile=True)
    assert schedule._row_fixture("apif:1") == schedule._row_fixture("fd:2")


@pytest.mark.parametrize("full", [False, True])
def test_the_daily_schedule_skips_a_replaced_entry(full):
    row = game("jc:1", 1, 1, 2, 1)
    old = game("jc:2", 3, 1, 3, 2, status="cancelled")
    again = game("jc:3", 18, 1, 3, 2)

    def following(*rows):
        schedule = DailySchedule(rows, {KEY: ONCE}, {}, cutoff=EARLY, full_profile=full)
        found = schedule.next_match(row, "home", EARLY)
        return found and found["match_id"]

    assert following(row, old, again) is None
    assert following(row, old) == "jc:2"
