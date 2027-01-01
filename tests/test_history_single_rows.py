"""What a reading prepares once gives each row what the long way gives, at every moment."""

import random
from copy import copy

import pandas as pd
import pytest
from sqlalchemy import select

from test_history_repeats import PROFILES
from test_t63_fd_identity_quarantine import CHECKED
from test_t63_fd_identity_quarantine import db as db
from test_t142_history import KICKOFF, _coach, _event, _fixture, _stat
from test_t142_history import db_session as db_session
from zucai import source_result_quarantine
from zucai.db import session_scope
from zucai.models import Match
from zucai.predict.availability import FD_REPLAY_RESTORED
from zucai.predict.goal_pricing import history
from zucai.result_source_links import record_result_link

HOUR, TICK = pd.Timedelta(hours=1), pd.Timedelta(nanoseconds=1)
END = KICKOFF + 2000 * HOUR


@pytest.fixture
def corpus(db_session):
    def game(key, hour, known=3, *, turned=False, **kwargs):
        kickoff = KICKOFF + hour * HOUR
        match = _fixture(db_session, key, kickoff, available=kickoff + known * HOUR, **kwargs)
        if turned:
            match.home_team_id, match.away_team_id = match.away_team_id, match.home_team_id
        return match

    # One match in three sources. The proof for the third arrives after twelve hours.
    fd = game("fd:E0:one", 0)
    jc = game("jc:one", 0, counterpart=fd.match_id)
    record_result_link(db_session, game("apif:1", 0), jc, KICKOFF + 12 * HOUR)
    _stat(db_session, fd, "shots", "home", 20, 8, provider="fd")
    _stat(db_session, db_session.get(Match, "apif:1"), "shots", "home", 30, 7)
    # Its score was read twenty days late. The football-data clock brings it back.
    game("jc:late", 100, 480, counterpart="fd:gone")
    # One match alone: a correction, an event page that loses a row, and a coach.
    alone = game("apif:2", 200)
    for hours, value, version in ((3, 9, 1), (150, 11, 2)):
        _stat(db_session, alone, "shots", "home", hours, value, version=version)
    _stat(db_session, alone, "offsides", "away", 4, None)
    _event(db_session, alone, 1, "home", 3, "Card", "Red Card", 60)
    _event(db_session, alone, 2, "away", 30, "Goal", "Penalty", 20)
    _coach(db_session, alone, "home", 5, 77)
    game("apif:3", 300)
    # Booked twice without a proof: the same score, and two different ones.
    game("fd:E0:two", 400)
    _coach(db_session, game("apif:4", 400, 9), "away", 48, 55)
    game("fd:E0:three", 800)
    game("apif:5", 800, goals=(0, 0))
    # Turned round within six hours, and one second later than that.
    game("apif:6", 500)
    game("apif:7", 506, turned=True)
    game("apif:8", 600)
    game("apif:9", 606 + 1 / 3600, turned=True)
    # A score known before the match is none.
    game("apif:10", 700, -1)
    game("apif:11", 710, 0)
    db_session.flush()
    corpus = history.HistoryCorpus(db_session)
    first, second = (KICKOFF + hour * HOUR for hour in (203, 260))
    corpus.__dict__["_event_pages"] = {
        "2": [(first, frozenset({"event:1", "event:2"})), (second, frozenset({"event:2"}))]
    }
    return corpus


def _long_way(corpus):
    """Every row chosen anew and every page read anew, as if nothing had been prepared."""
    twin = copy(corpus)
    twin.__dict__["_split_results"] = [], corpus._results, corpus._results.attrs

    def technical(members, cutoff, policy, **options):
        row = {"member_ids": members}
        corpus._add_technical(row, cutoff, policy, **options)
        return row

    twin._technical = technical
    return twin


def _moments(corpus):
    """Each clock of the archive, and the instant at which it counts."""
    pages = (corpus._statistics, corpus._full_statistics, corpus._events, corpus._full_coaches)
    records = [item for page in pages for items in page.values() for item in items]
    clocks = {getattr(item, policy) for item in records for policy in history.POLICIES}
    clocks |= {stamp for page in corpus._event_pages.values() for stamp, _ in page}
    clocks |= {
        clock for name in ("kickoff_utc", "available_utc") for clock in corpus._results[name]
    }
    clocks |= {known for *_, known in corpus._links} | {END}
    return sorted(at for clock in clocks if clock is not None for at in (clock, clock + TICK))


def _text(rows):
    # Only other modules read this mark, and only from frames of their own.
    return [repr({k: v for k, v in row.items() if k != FD_REPLAY_RESTORED}) for row in rows]


@pytest.mark.parametrize("options", PROFILES)
@pytest.mark.parametrize("policy", history.POLICIES)
def test_every_moment_in_any_order_reads_like_the_long_way(corpus, options, policy):
    long_way, moments = _long_way(corpus), _moments(corpus)
    expected = {at: _text(long_way.view(at, policy=policy, **options)) for at in moments}
    shuffled = random.Random(1).sample(moments, len(moments))
    for at in (*moments, *reversed(moments), *shuffled):
        assert _text(corpus.view(at, policy=policy, **options)) == expected[at], at


def test_no_reading_borrows_a_page_from_another_kind_of_reading(corpus):
    long_way = _long_way(corpus)
    for at in (KICKOFF + 260 * HOUR, END):
        for policy in history.POLICIES:
            for options in PROFILES:
                rows = corpus.view(at, policy=policy, **options)
                assert _text(rows) == _text(long_way.view(at, policy=policy, **options))


def test_the_world_above_holds_what_it_promises(corpus):
    alone, rest, _ = corpus._split_results
    assert set(rest.match_id) == {"fd:E0:one", "jc:one", "apif:1", "jc:late"}
    assert len(alone) == len(corpus._results) - len(rest) - 2
    rows = {row["match_id"]: row for row in corpus.view(END, **PROFILES[-1])}
    assert set(rows) == {"jc:one", "jc:late", "apif:2", "apif:3", "fd:E0:two", "apif:8", "apif:9"}
    assert rows["fd:E0:two"]["member_ids"] == ("apif:4", "fd:E0:two")
    assert rows["fd:E0:two"]["away_coach_id"] == 55
    assert rows["apif:2"]["home_stats"]["shots"] == 11
    assert rows["apif:2"]["home_events"]["red_minutes"] == ()


@pytest.mark.parametrize("hours, lost", [(0, True), (6, True), (6 + 1 / 3600, False)])
@pytest.mark.parametrize("turned", [False, True])
def test_only_matches_of_two_teams_within_six_hours_are_compared(
    corpus, monkeypatch, hours, lost, turned
):
    row = dict(home_id=1, away_id=2, kickoff_utc=KICKOFF, source="fd", available_utc=END)
    row.update(match_id="fd:a", member_ids=("fd:a",), home_goals=1, away_goals=0)
    other = dict(row, match_id="fd:b", member_ids=("fd:b",), kickoff_utc=KICKOFF + hours * HOUR)
    other["home_goals"] = 2
    if turned:
        other["home_id"], other["away_id"] = 2, 1
    strangers = [dict(row, match_id=f"fd:{n}", home_id=n) for n in (3, 4)]
    expected = {"fd:3", "fd:4"} | (set() if lost and (turned or not hours) else {"fd:a", "fd:b"})
    rows = [row, *strangers, other]
    quick = history._full_training_rows([dict(row) for row in rows])
    assert {row["match_id"] for row in quick} == expected
    monkeypatch.setattr(history, "_met_again", lambda rows: set(range(len(rows))))
    assert history._full_training_rows([dict(row) for row in rows]) == quick


def test_a_page_is_read_again_only_when_one_of_its_records_becomes_known(corpus, monkeypatch):
    read, add = [], history.HistoryCorpus._add_technical

    def counted(self, row, *args, **options):
        read.append(row["member_ids"])
        return add(self, row, *args, **options)

    monkeypatch.setattr(history.HistoryCorpus, "_add_technical", counted)
    full = PROFILES[-1]
    first = {row["match_id"]: row for row in corpus.view(END, **full)}
    # The first reading tries one blank row, and the three matches with a page.
    assert sorted(read) == [
        (),
        ("apif:1", "fd:E0:one", "jc:one"),
        ("apif:2",),
        ("apif:4", "fd:E0:two"),
    ]
    read.clear()
    second = {row["match_id"]: row for row in corpus.view(END + 9000 * HOUR, **full)}
    assert read == [()]
    for key in ("jc:one", "apif:2", "fd:E0:two"):
        assert first[key]["home_stats"] is second[key]["home_stats"]
    # Before the correction this is another page. The other matches had no page yet, or the same.
    corpus.view(KICKOFF + 300 * HOUR, **full)
    assert read == [(), (), ("apif:2",)]


def test_a_caller_that_writes_into_its_rows_cannot_reach_the_next_reading(corpus):
    options = dict(with_schedule=False, **PROFILES[-1])
    before = _text(corpus.view(END, **options))
    for row in corpus.view(END, **options):
        row.update(promotion_playoff=True, home_goals=99, member_ids=())
    assert _text(corpus.view(END, **options)) == before


@pytest.mark.parametrize("answer", [None, "different_match", "same_match"])
def test_open_identity_questions_are_answered_like_the_long_way(db, answer):
    with session_scope(db) as session:
        corpus = history.HistoryCorpus(session)
        notes, decided = corpus._results.attrs, CHECKED + HOUR
        sides = [
            (row["match_id"], row["fd_candidate_id"])
            for row in notes["pending_fd_identity_overlaps"]
        ]
        assert {key for pair in sides for key in pair} <= set(corpus._split_results[1].match_id)
        del corpus.__dict__["_split_results"]
        if answer is not None:
            decision = dict(decision=answer, decision_id="one", effective_utc=decided)
            notes["cross_day_decisions"] = [dict(decision, match_ids=sides[0])]
        long_way = _long_way(corpus)
        for at in (*_moments(corpus), decided, decided + TICK):
            assert _text(corpus.view(at)) == _text(long_way.view(at)), at
        both = set(sides[0]) <= {row["match_id"] for row in corpus.view(decided + TICK)}
        assert both is (answer == "different_match")


def test_the_search_for_overlaps_reads_each_kickoff_once(db, monkeypatch):
    read, instant = [], source_result_quarantine.instant

    def counted(value):
        read.append(value)
        return instant(value)

    with session_scope(db) as session:
        frame = history.HistoryCorpus(session)._results
        for n, old in enumerate(list(session.scalars(select(Match))) * 3):
            # The archive holds them in any order: these earlier games are stored last.
            fields = {column.name: getattr(old, column.name) for column in old.__table__.columns}
            kickoff = pd.Timestamp(old.kickoff_utc) - pd.Timedelta(days=20 + n)
            fields.update(match_id=f"fd:{n}", source="fd", kickoff_utc=kickoff.isoformat())
            session.add(Match(**fields))
        session.flush()
        matches = list(session.scalars(select(Match)))
        monkeypatch.setattr(source_result_quarantine, "instant", counted)
        pending = source_result_quarantine._legacy_fd_identity_overlaps(
            session, frame, dict.fromkeys(row.match_id for row in matches), []
        )
    assert {row["match_id"] for row in pending} == {"apif:1490585", "apif:1490596"}
    assert len(read) == len(matches)
