"""Synthetic, offline: what the provider stored wrongly is put right where it is read."""

import pandas as pd
import pytest

import test_t142_history
from test_injuries_storage import injury_database as injury_database
from test_t142_history import _coach, _event, _stat
from test_t164_players import _PAST, _lineup, _past_players
from test_t226_awarded_results import CUTOFF, START, contexts, entry, learned, view
from test_t226_awarded_results import listed as listed
from test_t226_awarded_results import world as world
from zucai.models import Match, Team
from zucai.predict.goal_pricing import awarded_results, history
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.result_source_links import record_result_link

RULED = "fd:ruled"
PAGE = dict(path="state/catalogue/1-1/backfill/45-2024.json", sha256="a" * 64)


def mistake(kind, score=(0, 3), **changes):
    ninety = dict(played_home_goals=0, played_away_goals=2) if kind == "extra_time" else {}
    return entry(RULED, kind, score, **{**ninety, "evidence": [PAGE], **changes})


def misbooked(key=RULED, sides=("away",), **changes):
    row = mistake("wrong_team", match_id=key, wrong_sides=list(sides), **changes)
    return {name: value for name, value in row.items() if name not in ("home_goals", "away_goals")}


def test_goals_of_extra_time_leave_the_score_that_is_learned(world, listed):
    plain = view(history.HistoryCorpus(world))
    listed(mistake("extra_time"))
    corpus = history.HistoryCorpus(world)
    rows = view(corpus)
    # Rest days, the half-time score and every other row stay as they were.
    assert rows == [dict(r, away_goals=2) if r["match_id"] == RULED else r for r in plain]
    assert learned(corpus.matches(START, CUTOFF)) == learned(rows)
    # The tables and the cup rounds keep the archived score, which names the winner.
    assert learned(corpus.official_results(CUTOFF, rows)) == learned(plain)


def test_a_right_score_of_another_source_stays_official(world, listed):
    """Only the provider's copy is wrong, and the other source's row is the one that counts."""
    copy = world.game("apif:copy", 4, 1, 2, (0, 5))
    record_result_link(world, copy, world.get(Match, RULED), pd.Timestamp("2026-09-05T00:00Z"))
    plain = view(history.HistoryCorpus(world))
    listed(mistake("extra_time", (0, 5), match_id="apif:copy", played_away_goals=3))
    corpus = history.HistoryCorpus(world)
    rows = view(corpus)
    assert [e.reason for e in corpus.awarded] == [None]
    assert learned(rows) == learned(plain) == learned(corpus.official_results(CUTOFF, rows))
    assert learned(rows)[RULED] == (0, 3) and "apif:copy" not in learned(rows)


def test_an_unknown_score_is_not_learned_but_the_day_counts(world, listed):
    plain = view(history.HistoryCorpus(world))
    listed(mistake("unknown_90"))
    corpus = history.HistoryCorpus(world)
    rows = view(corpus)
    assert rows == [row for row in plain if row["match_id"] != RULED] != plain
    assert RULED not in learned(corpus.matches(START, CUTOFF))
    assert learned(corpus.official_results(CUTOFF, rows)) == learned(plain)


@pytest.mark.parametrize("kind", ["extra_time", "unknown_90"])
def test_pages_of_two_hours_are_not_read_as_ninety_minutes(world, listed, kind, monkeypatch):
    monkeypatch.setattr(test_t142_history, "TEAMS", (1, 2))
    for key, day in (("apif:cup", 6), ("apif:league", 10)):
        game = world.game(key, day, 1, 2, (0, 3))
        for side in ("home", "away"):
            _stat(world, game, "shots", side, 3, 9)
            _coach(world, game, side, 3, 7)
        _event(world, game, 1, "home", 3, "Goal", "Normal Goal", 20)
    world.flush()
    before = history.HistoryCorpus(world)
    listed(mistake(kind, match_id="apif:cup"))
    corpus = history.HistoryCorpus(world)
    for archive in ("_statistics", "_full_statistics", "_events"):
        old, new = (getattr(item, archive) for item in (before, corpus))
        assert "apif:cup" in old and new == {k: v for k, v in old.items() if k != "apif:cup"}
    # Who the coach was does not depend on how long they played.
    assert corpus._coaches == before._coaches


@pytest.mark.parametrize("kind", ["extra_time", "unknown_90"])
def test_players_of_two_hours_are_not_read_per_ninety_minutes(injury_database, listed, kind):
    _past_players(injury_database)
    _lineup(injury_database, _PAST, fixture="103", away=range(31, 42), away_team=3)
    before = PlayerHistory.read(injury_database)._records
    clubs = dict(match_id="fd:older", home="Synthetic Home", away="Synthetic Opponent A")
    ninety = dict(played_home_goals=0) if kind == "extra_time" else {}
    listed(mistake(kind, (1, 0), **clubs, **ninety, **({"played_away_goals": 0} if ninety else {})))
    after = PlayerHistory.read(injury_database)._records
    # The line-up stays. It does not count minutes.
    assert after == {k: [row for row in v if row.role != "player_stats"] for k, v in before.items()}
    assert after != before and all(after.values())


def test_half_a_page_is_not_read(world, listed, monkeypatch):
    """The stranger's red card must not turn into eleven men for the opponent."""
    monkeypatch.setattr(test_t142_history, "TEAMS", (1, 2))
    game = world.game("apif:cup", 6, 1, 2, (0, 3))
    for side in ("home", "away"):
        _stat(world, game, "shots", side, 3, 9)
    _event(world, game, 1, "away", 3, "Card", "Red Card", 20)
    world.flush()
    listed(misbooked("apif:cup"))
    corpus = history.HistoryCorpus(world)
    assert not any("apif:cup" in a for a in (corpus._statistics, corpus._events))
    (row,) = (r for r in view(corpus) if r["match_id"] == "apif:cup")
    assert row["home_stats"] == row["home_events"] == row["away_events"] == {}


def test_a_wrongly_booked_side_is_a_stranger_and_the_opponent_did_play(world, listed):
    before = history.HistoryCorpus(world)
    plain = view(before)
    # 乙 never played that match, whatever the archive says. 甲 did.
    listed(misbooked())
    corpus = history.HistoryCorpus(world)
    rows = view(corpus)
    assert [e.reason for e in corpus.awarded] == [None]
    (row,) = (r for r in rows if r["match_id"] == RULED)
    assert (row["home_id"], row["away_id"], row["away"]) == (1, -1, "乙（记错了队）")
    assert learned(rows) == learned(plain) == learned(corpus.official_results(CUTOFF, rows))
    old, new = contexts(plain), contexts(rows)
    changed = {key for key in new if new[key] != old[key]}
    # Only 乙 loses that day: its next game is fd:4. 甲 plays on in fd:3 as before.
    assert changed == {(RULED, "away"), ("fd:4", "home")}
    assert (old["fd:4", "home"]["rest_days"], new["fd:4", "home"]["rest_days"]) == (4, 7)
    for source, teams in ((before, {1, 2}), (corpus, {1, -1})):
        games = MotivationSchedule(source._fixtures, {})._fixtures
        assert {team for f in games if f.match_id == RULED for team in f.sides} == teams


def test_both_sides_can_be_wrong_and_strangers_never_meet(world, listed):
    listed(misbooked(sides=("home", "away")), misbooked("fd:3", away="丙", sides=("away",)))
    corpus = history.HistoryCorpus(world)
    ids = {
        key: (corpus._fixtures[key]["home_id"], corpus._fixtures[key]["away_id"])
        for key in (RULED, "fd:3")
    }
    assert ids == {RULED: (-1, -2), "fd:3": (1, -3)}


def test_a_stranger_has_no_proven_identity(world, listed):
    """This league learns an API result only once both clubs are proven."""
    world.get(Team, 1).aliases = ["apif:美职:team:1"]
    world.game("apif:mls", 6, 1, 2, (0, 3), league="美职")
    listed(misbooked("apif:mls"))
    corpus = history.HistoryCorpus(world)
    assert corpus.fixture("apif:mls")["away_id"] == -1
    assert "apif:mls" not in learned(view(corpus))


def test_a_scheduled_match_has_no_score_to_compare(world, listed):
    world.game("apif:next", 25, 1, 2, None)
    listed(misbooked("apif:next"))
    corpus = history.HistoryCorpus(world)
    assert [e.reason for e in corpus.awarded] == [None]
    assert corpus.fixture("apif:next")["away_id"] == -1


def test_an_entry_stops_once_the_archive_names_another_club(world, listed):
    world.get(Team, 2).name = "乙二"
    world.flush()
    plain = view(history.HistoryCorpus(world))
    fourth = dict(match_id="fd:4", home="乙", away="丁", wrong_sides=["home"])
    listed(misbooked(), mistake("unknown_90", (2, 0), **fourth))
    corpus = history.HistoryCorpus(world)
    assert {e.reason for e in corpus.awarded} == {"那一边已经不是清单里写的那支队"}
    assert view(corpus) == plain


def test_an_unknown_score_can_belong_to_another_club_as_well(world, listed):
    listed(mistake("unknown_90", wrong_sides=["away"]))
    corpus = history.HistoryCorpus(world)
    rows = view(corpus)
    assert RULED not in learned(rows)
    assert contexts(rows)["fd:4", "home"]["rest_days"] == 7
    assert contexts(rows)["fd:3", "home"]["rest_days"] == 4


@pytest.mark.parametrize(
    ("row", "message"),
    [
        (mistake("extra_time", evidence=[]), "出处"),
        (mistake("extra_time", evidence=[dict(PAGE, sha256="a" * 63)]), "出处"),
        (mistake("extra_time", evidence=[dict(PAGE, path=" ")]), "出处"),
        (mistake("extra_time", evidence=[dict(path=PAGE["path"])]), "出处"),
        (mistake("extra_time", evidence=["not a link"]), "出处"),
        (mistake("extra_time", played_away_goals=3), "不能一样"),
        (mistake("unknown_90", played_home_goals=0, played_away_goals=0), "字段"),
        (mistake("wrong_team", wrong_sides=["away"]), "字段"),
        (entry(RULED, "abandoned", wrong_sides=["away"]), "字段"),
        (misbooked(sides=()), "哪一边"),
        (misbooked(sides=("away", "home")), "哪一边"),
        (misbooked(sides=("away", "away")), "哪一边"),
        (entry(RULED, "abandoned", evidence=[PAGE]), "出处"),
    ],
)
def test_a_malformed_entry_refuses_the_whole_list(listed, row, message):
    listed(row)
    with pytest.raises(ValueError, match=message):
        awarded_results.read_awarded_results()


def test_pages_and_links_both_prove_a_mistake(listed):
    listed(mistake("extra_time", evidence=[PAGE, "https://example.com/report"]), misbooked("fd:4"))
    assert [e.kind for e in awarded_results.read_awarded_results()] == ["extra_time", "wrong_team"]


def test_only_the_wrong_clubs_coach_is_lost(world, listed, monkeypatch):
    monkeypatch.setattr(test_t142_history, "TEAMS", (1, 2))
    game = world.game("apif:cup", 6, 1, 2, (0, 3))
    for side in ("home", "away"):
        _coach(world, game, side, 3, 7)
    world.flush()
    listed(misbooked("apif:cup"))
    corpus = history.HistoryCorpus(world)
    for coaches in (corpus._coaches, corpus._full_coaches):
        assert [record.side for record in coaches["apif:cup"]] == ["home"]
