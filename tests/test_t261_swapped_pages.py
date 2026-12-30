"""Synthetic, offline: pages stored under the wrong club, and pages that stopped halfway."""

import sqlite3
from contextlib import closing

import pytest

import test_t142_history
from test_injuries_storage import injury_database as injury_database
from test_t142_history import _event, _stat
from test_t164_players import _HOME, _lineup, _player, _store, _write_labels
from test_t226_awarded_results import learned, view
from test_t226_awarded_results import listed as listed
from test_t226_awarded_results import world as world
from test_t261_provider_mistakes import misbooked
from zucai.predict.base import utc
from zucai.predict.goal_pricing import awarded_results, history
from zucai.predict.goal_pricing.t164_players import PlayerHistory

KICKOFF, CUTOFF = utc("2024-08-20T12:00:00Z"), utc("2024-09-10T11:00:00Z")
PAGE, LATER = "2024-08-20T15:00:00Z", "2024-08-21T15:00:00Z"
# The past match of the synthetic archive: club 1 at home against club 3.
FIXTURE, MATCH, GUESTS = "103", "fd:older", range(31, 42)
SIDES = ("home", "away")


def event(team, player, kind="Goal", detail="Normal Goal"):
    return dict(
        time=dict(elapsed=20, extra=None),
        team=dict(id=team),
        player=dict(id=player),
        assist=dict(id=None),
        type=kind,
        detail=detail,
    )


def events(database, *items, captured=PAGE):
    _store(database, "events", FIXTURE, list(items), captured)


def players(database, home, away, *, minutes=90):
    def page(team, ids):
        return dict(team=dict(id=team), players=[_player(i, 1, minutes=minutes) for i in ids])

    _store(database, "players", FIXTURE, [page(1, home), page(3, away)], PAGE)


def lineups(database, home, away):
    _lineup(database, PAGE, fixture=FIXTURE, home=home, away=away, away_team=3)


def read(database, *, full_metrics=True):
    return PlayerHistory.read(database, full_metrics=full_metrics)


def squads(past, role):
    return [
        {row.player for row in past._records[MATCH, side] if row.role == role} for side in SIDES
    ]


@pytest.fixture
def archive(injury_database):
    _write_labels(injury_database)
    return injury_database


@pytest.mark.parametrize("role", ["start", "player_stats"])
def test_a_swapped_page_goes_back_to_its_clubs(archive, role):
    (lineups if role == "start" else players)(archive, GUESTS, _HOME)
    before = read(archive)
    assert squads(before, role) == [set(GUESTS), set(_HOME)] and before.swapped_pages == ()
    events(archive, event(1, _HOME[0]), event(3, GUESTS[4], "Card", "Yellow Card"))
    after = read(archive)
    assert squads(after, role) == [set(_HOME), set(GUESTS)]
    assert after.swapped_pages == ((MATCH, role),)


def test_the_stored_receipt_of_a_swapped_line_up_is_read_the_same_way(archive):
    lineups(archive, GUESTS, _HOME)
    events(archive, event(1, _HOME[0]))
    for past in (read(archive), read(archive).truncated(CUTOFF)):
        found = [past._lineup((MATCH,), side, CUTOFF) for side in SIDES]
        assert [set(item.players) for item in found] == [set(_HOME), set(GUESTS)]


def test_only_the_swapped_page_of_a_match_moves(archive):
    players(archive, GUESTS, _HOME)
    lineups(archive, _HOME, GUESTS)
    events(archive, event(1, _HOME[0]))
    past = read(archive)
    assert squads(past, "player_stats") == squads(past, "start") == [set(_HOME), set(GUESTS)]
    assert past.swapped_pages == ((MATCH, "player_stats"),)


@pytest.mark.parametrize(
    "items",
    [
        # One of them stands where the page puts him.
        [event(1, _HOME[0]), event(1, GUESTS[0])],
        # An own goal is stored under the side that it counts for, substitutions follow the page.
        [event(3, GUESTS[0], detail="Own Goal"), event(1, _HOME[1], "subst", "Substitution 1")],
        # Nobody on either list.
        [event(1, 999)],
    ],
)
def test_a_page_stays_without_clear_proof(archive, items):
    lineups(archive, GUESTS, _HOME)
    events(archive, *items)
    past = read(archive)
    assert squads(past, "start") == [set(GUESTS), set(_HOME)] and past.swapped_pages == ()


def test_goals_known_after_the_page_do_not_decide(archive):
    lineups(archive, GUESTS, _HOME)
    events(archive, event(1, _HOME[0]), captured=LATER)
    assert read(archive).swapped_pages == ()


def test_a_page_that_stopped_halfway_is_not_read(archive):
    players(archive, _HOME, GUESTS, minutes=31)
    for full, count in ((True, 0), (False, 11)):
        past = read(archive, full_metrics=full)
        assert [len(past._appearances((MATCH,), s, KICKOFF, CUTOFF)) for s in SIDES] == [count] * 2


def test_two_men_sent_off_leave_a_whole_page(archive):
    """Nine full matches stay. Eight do not, and the opponent's half of the page still counts."""
    players(archive, _HOME[:9], GUESTS[:8])
    past = read(archive)
    assert [len(past._appearances((MATCH,), s, KICKOFF, CUTOFF)) for s in SIDES] == [9, 0]


def swapped_entry(key):
    return {k: v for k, v in misbooked(key).items() if k != "wrong_sides"} | dict(
        kind="swapped_pages"
    )


def test_a_listed_match_keeps_its_score_and_loses_its_pages(world, listed, monkeypatch):
    monkeypatch.setattr(test_t142_history, "TEAMS", (1, 2))
    game = world.game("apif:cup", 6, 1, 2, (0, 3))
    for side in SIDES:
        _stat(world, game, "shots", side, 3, 9)
    _event(world, game, 1, "home", 3, "Card", "Red Card", 20)
    world.flush()
    plain = learned(view(history.HistoryCorpus(world)))
    listed(swapped_entry("apif:cup"))
    corpus = history.HistoryCorpus(world)
    assert [e.reason for e in corpus.awarded] == [None] and learned(view(corpus)) == plain
    assert not any("apif:cup" in a for a in (corpus._statistics, corpus._events))


def test_a_listed_match_shows_no_squad_at_all(archive, listed):
    """Nobody scored or was carded, so only the list can say that its pages are swapped."""
    lineups(archive, GUESTS, _HOME)
    players(archive, GUESTS, _HOME)
    assert squads(read(archive), "start") == [set(GUESTS), set(_HOME)]
    listed(swapped_entry(MATCH))
    past = read(archive)
    assert squads(past, "start") == squads(past, "player_stats") == [set(), set()]
    assert [past._lineup((MATCH,), side, CUTOFF) for side in SIDES] == [None, None]


@pytest.mark.parametrize("extra", [dict(wrong_sides=["home"]), dict(home_goals=0, away_goals=3)])
def test_such_an_entry_names_neither_a_side_nor_a_score(listed, extra):
    listed(swapped_entry("apif:cup") | extra)
    with pytest.raises(ValueError, match="字段"):
        awarded_results.read_awarded_results()


def test_wrong_team_suppresses_both_lineups_even_via_a_counterpart(archive, listed):
    lineups(archive, _HOME, GUESTS)
    players(archive, _HOME, GUESTS)
    listed(misbooked(MATCH, away="Synthetic Opponent A"))
    past = read(archive)
    for side in SIDES:
        assert past._lineup((MATCH,), side, CUTOFF) is None
        assert not past._appearances((MATCH,), side, KICKOFF, CUTOFF)


def test_missed_penalty_is_not_a_goal(archive):
    lineups(archive, GUESTS, _HOME)
    events(archive, event(1, _HOME[0], detail="Missed Penalty"))
    assert not read(archive).swapped_pages


@pytest.mark.parametrize("new_kickoff", [PAGE, "2024-08-21T12:00:00Z"])
def test_previous_editions_goal_cannot_turn_the_new_lineup(archive, new_kickoff):
    events(archive, event(1, _HOME[0]))
    _lineup(archive, LATER, fixture=FIXTURE, home=GUESTS, away=_HOME, away_team=3)
    # The provider kept the fixture number. Only the lineup belongs to the new kickoff.
    with closing(sqlite3.connect(archive)) as db:
        db.execute("UPDATE matches SET kickoff_utc=? WHERE match_id=?", (new_kickoff, MATCH))
        db.commit()
    past = read(archive)
    assert squads(past, "start") == [set(GUESTS), set(_HOME)]
    assert not past.swapped_pages


def test_later_revision_cannot_turn_the_first_lineup(archive):
    lineups(archive, GUESTS, _HOME)
    early = utc("2024-08-20T16:00:00Z")
    original = read(archive)._lineup((MATCH,), "home", early)
    assert original.players == tuple(GUESTS)
    # A replacement starter scores. Neither his presence nor the goal was known before.
    _lineup(archive, LATER, fixture=FIXTURE, home=GUESTS, away=[*_HOME[:-1], 250], away_team=3)
    events(archive, event(1, 250), captured=LATER)
    later = read(archive)
    assert later._lineup((MATCH,), "home", early) == original
    assert later.truncated(early)._lineup((MATCH,), "home", early) == original
    assert not later.swapped_pages


def test_eight_hundred_minutes_and_later_correction(archive):
    players(archive, _HOME[:10], GUESTS, minutes=80)
    home = [_player(i, 1, minutes=80 if i != _HOME[0] else 79) for i in _HOME[:10]]
    _store(archive, "players", FIXTURE, [dict(team=dict(id=1), players=home)], LATER)
    past = read(archive)
    assert len(past._appearances((MATCH,), "home", KICKOFF, utc(LATER))) == 10
    assert not past._appearances((MATCH,), "home", KICKOFF, CUTOFF)
    assert len(past._appearances((MATCH,), "away", KICKOFF, CUTOFF)) == 11


def test_health_check_reports_list_and_automatic_changes_separately(archive, listed, tmp_path):
    from test_t185_health_check import _run
    from test_t261_provider_mistakes import mistake
    from zucai.predict.goal_pricing.health_report import changes

    lineups(archive, GUESTS, _HOME)
    players(archive, GUESTS, _HOME)
    events(archive, event(3, GUESTS[0], "Card", "Red Card"))
    listed(
        mistake("extra_time", match_id="missing:1"),
        mistake("unknown_90", match_id="missing:2"),
        misbooked("missing:3"),
        swapped_entry("missing:4"),
    )
    doc = _run(archive, tmp_path)
    assert doc["swapped_pages"] == {"xi": 1, "players": 1}
    report = (tmp_path / "health.md").read_text(encoding="utf-8")
    assert "清单 4 条，生效 0 条。" in report
    assert "两队写反、读的时候调过来的：首发名单 1 页，球员数据 1 页。" in report
    old = dict(doc, awarded_results=awarded_results.summary(()))
    comparison = changes(old, doc)
    for kind in ("加时算进了比分", "九十分钟比分查不到", "记错了队", "两队写反的页"):
        assert f"按种类 / {kind} | 0 | 1 |" in comparison


@pytest.mark.parametrize("role", ["start", "player_stats"])
def test_a_goal_from_another_fixture_number_cannot_turn_this_page(archive, role):
    (lineups if role == "start" else players)(archive, GUESTS, _HOME)
    events(archive, event(1, _HOME[0]))
    with closing(sqlite3.connect(archive)) as db:
        db.execute("UPDATE match_events SET provider_fixture_id='999' WHERE match_id=?", (MATCH,))
        assert db.total_changes == 1
        db.commit()
    past = read(archive)
    assert past.swapped_pages == ()
    assert squads(past, role) == [set(GUESTS), set(_HOME)]


def test_an_inactive_wrong_team_entry_leaves_lineups_and_players_readable(archive, listed):
    lineups(archive, _HOME, GUESTS)
    players(archive, _HOME, GUESTS)
    listed(misbooked(MATCH, away="A former name"))
    past = read(archive)
    for side, ids in zip(SIDES, (_HOME, GUESTS), strict=True):
        assert past._lineup((MATCH,), side, CUTOFF).players == tuple(ids)
        assert [p.player for p in past._appearances((MATCH,), side, KICKOFF, CUTOFF)] == list(ids)


def test_an_inactive_wrong_team_entry_keeps_stats_and_events(world, listed, monkeypatch):
    monkeypatch.setattr(test_t142_history, "TEAMS", (1, 2))
    game = world.game("apif:cup", 6, 1, 2, (0, 3))
    for side in SIDES:
        _stat(world, game, "shots", side, 3, 9)
    _event(world, game, 1, "home", 3, "Card", "Red Card", 20)
    world.flush()
    before = history.HistoryCorpus(world)
    listed(misbooked("apif:cup", away="A former name"))
    after = history.HistoryCorpus(world)
    assert after.awarded[0].reason == "那一边已经不是清单里写的那支队"
    for name in ("_statistics", "_full_statistics", "_events"):
        saved = getattr(before, name)["apif:cup"]
        assert saved and getattr(after, name)["apif:cup"] == saved


def test_health_check_does_not_reverse_the_two_counts(archive, listed, tmp_path):
    from test_t185_health_check import _run

    lineups(archive, GUESTS, _HOME)
    players(archive, _HOME, GUESTS)
    events(archive, event(1, _HOME[0]))
    doc = _run(archive, tmp_path)
    assert doc["swapped_pages"] == {"xi": 1, "players": 0}
    report = (tmp_path / "health.md").read_text(encoding="utf-8")
    assert "两队写反、读的时候调过来的：首发名单 1 页，球员数据 0 页。" in report
