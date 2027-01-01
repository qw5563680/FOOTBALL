"""T279 step two: the exam decides whether the added competitions are worth learning from."""

from dataclasses import asdict, replace
from datetime import timedelta
from types import SimpleNamespace

import pytest

from test_injuries_storage import ingest
from test_injuries_storage import injury_database as injury_database
from test_t110_absence_pages import _seal
from test_t142_history import KICKOFF, _fixture
from test_t142_history import db_session as db_session
from test_t148_absence_history import _finish
from test_t164_players import _past_players
from test_t268_level_and_home import _version
from zucai.db import get_engine, session_scope
from zucai.models import Match, Result
from zucai.predict.base import utc
from zucai.predict.goal_pricing import history, t164_context, t164_replay
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
from zucai.predict.goal_pricing.learned_competitions import (
    extra_competitions,
    learn_only,
    switched_off,
)
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LevelParameters, Parameters
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.selection import select_parameters
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.t164_selection import FULL_BASE_COORDINATES
from zucai.predict.goal_pricing.t182_selection_audit import comparison_plan, measure_arms
from zucai.predict.goal_pricing.version_parameters import validate_version_parameters

CLUBS, NATIONS, DOMESTIC = "南美杯", "泰王杯", "英乙"
BOTH = LevelParameters()
NO_CLUBS, NO_NATIONS = replace(BOTH, extra_clubs=False), replace(BOTH, extra_nations=False)
NEITHER = replace(BOTH, extra_clubs=False, extra_nations=False)
FULL = dict(extended_technical=True, metric_profile=FULL_METRIC_PROFILE)
MONDAY = utc("2024-09-16T12:00:01Z")


def _leagues(rows):
    return {row["league"] for row in rows}


def test_both_groups_are_read_unless_a_switch_says_no():
    extra = extra_competitions()
    assert {switch: len(leagues) for switch, leagues in extra.items()} == dict(
        extra_nations=20, extra_clubs=22
    )
    assert CLUBS in extra["extra_clubs"] and NATIONS in extra["extra_nations"]
    assert switched_off(BOTH) == switched_off(Parameters()) == frozenset()
    assert switched_off(NO_CLUBS) == extra["extra_clubs"]
    assert switched_off(NO_NATIONS) == extra["extra_nations"]
    # The 241 domestic ones have no switch: the full version always learns from them.
    assert switched_off(NEITHER) < learn_only()
    assert DOMESTIC in learn_only() - switched_off(NEITHER)
    assert len(learn_only() - switched_off(NEITHER)) == 241


@pytest.mark.parametrize("field", ["extra_nations", "extra_clubs"])
@pytest.mark.parametrize("wrong", [0, 1, 1.0, None, "no"])
def test_switches_are_true_or_false_and_belong_to_the_full_version(field, wrong):
    assert field not in asdict(Parameters())
    with pytest.raises(ValueError, match="参数无效"):
        LevelParameters(**{field: wrong})


def test_left_out_leagues_leave_only_the_full_version(db_session):
    _fixture(db_session, "apif:1", league="解放者杯")
    _fixture(db_session, "apif:2", KICKOFF + timedelta(days=7), league=CLUBS)
    _fixture(db_session, "apif:3", KICKOFF + timedelta(days=14), league=NATIONS)
    _fixture(db_session, "jc:4", KICKOFF + timedelta(days=21), league=CLUBS)
    _fixture(db_session, "apif:5", KICKOFF + timedelta(days=28), league=DOMESTIC)
    corpus, at = history.HistoryCorpus(db_session), KICKOFF + timedelta(days=60)

    def read(parameters, **options):
        left_out = switched_off(parameters)
        rows = [
            [row["match_id"] for row in source.view(at, left_out=left_out, **options)]
            for source in (corpus, corpus.truncated(at))
        ]
        assert rows[0] == rows[1]
        return rows[0]

    assert read(BOTH, **FULL) == ["apif:1", "apif:2", "apif:3", "jc:4", "apif:5"]
    assert read(NO_CLUBS, **FULL) == ["apif:1", "apif:3", "jc:4", "apif:5"]
    assert read(NO_NATIONS, **FULL) == ["apif:1", "apif:2", "jc:4", "apif:5"]
    assert read(NEITHER, **FULL) == ["apif:1", "jc:4", "apif:5"]
    # The older versions never read them, whatever is asked for.
    assert read(BOTH) == read(NEITHER) == ["apif:1", "jc:4"]


@pytest.fixture
def archive(injury_database):
    """One club side and one national side turn up in the added competitions."""
    _past_players(injury_database)
    ingest(injury_database, daily=False, captured="2026-12-04T08:00:00Z")
    _finish(injury_database)
    engine = get_engine(injury_database)
    try:
        with session_scope(engine) as session:
            for key, league, teams, goals in (
                ("apif:900001", CLUBS, (1, 3), (7, 0)),
                ("apif:900002", NATIONS, (2, 3), (0, 6)),
            ):
                kickoff = utc("2024-08-28T18:00:00Z")
                session.add(
                    Match(
                        match_id=key,
                        source="apif",
                        league=league,
                        home_team_id=teams[0],
                        away_team_id=teams[1],
                        kickoff_utc=kickoff,
                        status="finished",
                    )
                )
                session.flush()
                session.add(
                    Result(
                        match_id=key,
                        home_goals=goals[0],
                        away_goals=goals[1],
                        available_utc=kickoff + timedelta(hours=3),
                        available_source="captured",
                    )
                )
    finally:
        engine.dispose()
    _seal(injury_database)
    return injury_database


@pytest.fixture
def worker(archive):
    corpus = history.load_corpus(archive, with_absences=True)
    schedule = MotivationSchedule(corpus._fixtures, {}, {}, full_profile=True)
    return t164_replay.Replay(
        corpus,
        archive,
        schedule,
        {},
        None,
        metric_profile=FULL_METRIC_PROFILE,
        neutral_venues=NeutralVenues(),
    )


def test_every_fold_learns_what_its_parameters_say(worker, monkeypatch):
    read = {}
    fit_pair = t164_replay.fit_pair

    def watch(inputs, cutoff, parameters, **options):
        read[parameters] = set(inputs.league_index)
        return fit_pair(inputs, cutoff, parameters, **options)

    monkeypatch.setattr(t164_replay, "fit_pair", watch)
    target = worker.corpus.fixture("fd:target") | dict(home_goals=2, away_goals=1)
    asked = [NO_CLUBS, BOTH, NEITHER, NO_NATIONS, replace(BOTH, shrink=0.5)]
    scores = worker._base_week((MONDAY, [target]), asked)
    expected = [{NATIONS}, {CLUBS, NATIONS}, set(), {CLUBS}, {CLUBS, NATIONS}]
    assert [read[each] & {CLUBS, NATIONS} for each in asked] == expected
    # One by one gives the same numbers, in the order asked for.
    assert scores == [worker._base_week((MONDAY, [target]), [each])[0] for each in asked]
    assert len(set(scores)) == len(scores)
    for each, leagues in zip(asked[:4], expected, strict=False):
        assert _leagues(worker._new_fold(MONDAY, each).history) & {CLUBS, NATIONS} == leagues


def test_reusing_a_weeks_history_requires_the_same_switches(worker):
    kept = []

    def rows(parameters):
        return worker._new_fold(MONDAY, parameters, last_history=kept).history

    both = rows(BOTH)
    assert _leagues(both) & {NATIONS, CLUBS} == {NATIONS, CLUBS}
    assert rows(replace(BOTH, shrink=0.5)) is both
    assert _leagues(rows(NO_CLUBS)) & {NATIONS, CLUBS} == {NATIONS}
    assert _leagues(rows(NO_NATIONS)) & {NATIONS, CLUBS} == {CLUBS}
    assert not _leagues(rows(NEITHER)) & {NATIONS, CLUBS}
    assert _leagues(rows(BOTH)) & {NATIONS, CLUBS} == {NATIONS, CLUBS}


def test_each_history_is_read_once_and_let_go_before_the_next(monkeypatch):
    alive, calls = [], []

    def full_history(corpus, cutoff, *, neutral_venues, left_out):
        assert not alive
        alive.append(left_out)
        calls.append(left_out)
        return SimpleNamespace(left_out=left_out)

    def base_scores(self, week, params, left_out):
        rows = t164_context.full_history(None, week[0], neutral_venues=None, left_out=left_out)
        assert all(switched_off(each) == rows.left_out for each in params)
        alive.pop()
        return [hash(each) for each in params]

    monkeypatch.setattr(t164_context, "full_history", full_history)
    monkeypatch.setattr(t164_replay.Replay, "_base_scores", base_scores)
    replay = object.__new__(t164_replay.Replay)
    slower = replace(NO_CLUBS, half_life_days=1460)
    asked = [BOTH, NO_CLUBS, NO_NATIONS, slower]
    assert replay._base_week((MONDAY, []), asked) == [hash(each) for each in asked]
    assert calls == [switched_off(each) for each in asked[:3]]
    # The old versions and every other coordinate still need a single reading.
    calls.clear()
    replay._base_week((MONDAY, []), [Parameters(), Parameters(half_life_days=365)])
    assert calls == [frozenset()]


def test_search_starts_with_both_and_drops_one_only_when_clearly_better_without():
    def chosen(margin):
        return select_parameters(
            lambda candidates: [margin * item.extra_clubs for item in candidates],
            coordinates=FULL_BASE_COORDINATES,
        )[0]

    assert chosen(0.0) == chosen(0.0004) == BOTH
    assert chosen(0.0006) == NO_CLUBS


def test_version_file_carries_eleven_and_checks_the_kind_of_each():
    eleven = asdict(NO_NATIONS)
    accepted = validate_version_parameters(_version(FULL_METRIC_PROFILE, eleven))
    assert accepted["parameters"] == eleven
    nine = {key: value for key, value in eleven.items() if not key.startswith("extra_")}
    for wrong in (
        nine,
        eleven | dict(extra_clubs=1),
        eleven | dict(extra_nations=None),
        eleven | dict(level_sd=True),
    ):
        with pytest.raises(ValueError, match="版本参数"):
            validate_version_parameters(_version(FULL_METRIC_PROFILE, wrong))


@pytest.mark.parametrize("chosen", [BOTH, NO_CLUBS])
def test_report_sets_each_group_against_doing_without_it(worker, chosen):
    trial = Trial("t164-b", 10, False, 0, "both", "weighted", 10)
    _, trials = select_parameters(
        lambda candidates: [0.0] * len(candidates), coordinates=FULL_BASE_COORDINATES
    )
    plan = comparison_plan(chosen, trial, trials, neutral_empty=True)
    rows = {key: plan[key] for key in ("extra_nations", "extra_clubs")}
    assert [row.label for row in rows.values()] == ["新补的国家队赛事", "新补的俱乐部国际赛事"]
    for key, row in rows.items():
        assert row.enabled is getattr(chosen, key)
        assert row.use.parameters == replace(chosen, **{key: True})
        assert row.without.parameters == replace(chosen, **{key: False})
        assert row.use.fit_key() != row.without.fit_key()
        assert row.use.trial == row.without.trial == trial

    def prepare(arm):
        return worker._new_fold(MONDAY, arm.parameters)

    targets = [
        dict(match_id=f"jc:{key}", league="英超", kickoff_utc=MONDAY + timedelta(days=1), **sides)
        for key, sides in (
            ("both", dict(home_id=1, away_id=2)),
            ("club", dict(home_id=1, away_id=4)),
            ("guest", dict(home_id=4, away_id=3)),
            ("nobody", dict(home_id=4, away_id=5)),
        )
    ]
    arm = rows["extra_clubs"].use
    [(_, evidence)] = measure_arms(prepare, targets, [arm], NeutralVenues())
    # Team 3 only ever played there as the visitor. That counts as well.
    assert [covered["extra_clubs"] for _, covered, _ in evidence] == [True, True, True, False]
    assert [covered["extra_nations"] for _, covered, _ in evidence] == [True, False, True, False]
