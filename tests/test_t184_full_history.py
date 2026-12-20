"""Exercise T184 through the shared daily and replay readers, on frozen SQLite inputs."""

from dataclasses import replace
from datetime import timedelta

import numpy as np
import pytest

from test_injuries_storage import CAPTURE, KICKOFF, document, ingest
from test_injuries_storage import injury_database as injury_database
from test_t110_absence_pages import _page, _seal
from test_t112_injury_features import change
from test_t142_history import KICKOFF as START
from test_t142_history import _fixture, _observation, _stat
from test_t142_history import db_session as db_session
from test_t148_absence_history import _finish
from test_t164_players import _past_players
from test_t164_report import _row, _write
from zucai.db import get_engine, session_scope
from zucai.models import ApifFixtureIndex, Match, MatchLineup, Team
from zucai.predict.base import utc
from zucai.predict.goal_pricing import formal, history, model, t164_model
from zucai.predict.goal_pricing.absence_replay import BASELINE
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.replay import _json
from zucai.predict.goal_pricing.same_level_form import FormHistory
from zucai.predict.goal_pricing.t164_context import full_history, full_targets, prepare_fold
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.predict.goal_pricing.t164_replay import _target_evidence_counts
from zucai.predict.goal_pricing.t164_report import render, summarize

FULL = model.FULL_METRIC_PROFILE
MONDAY = utc("2024-09-16T12:00:00Z")
DAILY = "2026-11-09T12:00:00Z"
TRIAL = Trial("t164-b", 10, False, 0, "both", "weighted", 10)


def _context(corpus, players, cutoff, **options):
    return prepare_fold(
        corpus,
        cutoff,
        parameters=BASELINE,
        schedule=MotivationSchedule(corpus._fixtures, {}, {}, full_profile=True),
        zones={},
        players=players,
        metric_profile=FULL,
        **options,
    )


def _jc_target(database):
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            session.add(
                Match(
                    match_id="jc:duplicate",
                    source="jc",
                    league="英超",
                    home_team_id=1,
                    away_team_id=2,
                    kickoff_utc=KICKOFF,
                    status="scheduled",
                )
            )
    finally:
        engine.dispose()


def test_full_exact_injury_identity_is_also_used_for_personnel_and_daily(injury_database):
    _past_players(injury_database)
    _jc_target(injury_database)
    ingest(injury_database)
    _seal(injury_database)
    corpus = history.load_corpus(injury_database, with_absences=True)
    players = PlayerHistory.read(injury_database, full_metrics=True)
    at = utc(CAPTURE) + timedelta(minutes=5)
    target = corpus.fixture("jc:duplicate")
    [old] = corpus.target_absences(at, [target], absence_mode="cutoff")
    assert old["home_absence"]["reason"] == "fixture_identity_missing"
    context = _context(corpus, players, at)
    [replay] = context.targets([target])
    assert replay["home_absence"]["missing_n"] == 2
    assert replay["home_absence"]["provider_fixture_id"] == "100"
    batch = dict(
        batch_id="test", as_of_utc=at.isoformat(), predictions=[{"match_id": "jc:duplicate"}]
    )
    [frozen] = formal._capture_absences(
        injury_database, [batch], "20260910", generated_utc=at.isoformat(), allow_at_cutoff=True
    ).values()
    [daily] = context.targets([target], frozen_absences=frozen["matches"])
    assert daily["home_absence"]["missing_n"] == 2
    first, second = (context.fold.predict(TRIAL, [row])[0] for row in [daily, replay])
    assert second["t164_inputs"]["personnel"]["home"]["absence_players_n"] == 2
    np.testing.assert_allclose(first["score_matrix"], second["score_matrix"], rtol=0, atol=1e-9)


def test_fallback_requires_unique_identity_and_keeps_known_members(injury_database):
    ingest(injury_database)
    _seal(injury_database)
    corpus = history.load_corpus(injury_database, with_absences=True)
    direct = corpus.fixture("fd:target")
    same = dict(direct, match_id="jc:duplicate")
    at = utc(CAPTURE)

    def read(row):
        return full_targets(corpus, at, [row], history=[], neutral_venues=NeutralVenues())[0][
            "home_absence"
        ]

    for offset in (timedelta(seconds=1), timedelta(hours=-3), timedelta(hours=3)):
        assert read(dict(same, kickoff_utc=utc(KICKOFF) + offset))["provider_fixture_id"] == "100"
    for changes in [
        dict(kickoff_utc=utc(KICKOFF) + timedelta(hours=3, seconds=1)),
        dict(home_id=9),
        dict(league="英甲"),
        dict(home_id=2, away_id=1),
    ]:
        assert read(dict(same, **changes))["reason"] == "fixture_identity_missing"
    original = corpus._absences.indices["fd:target"]
    original["captured_utc"] = KICKOFF
    shifted = dict(same, kickoff_utc=utc(KICKOFF) + timedelta(hours=2))
    assert corpus._absences.full.identity_receipt(shifted, at)["after_cutoff"]
    corpus._absences.indices["fd:other"] = dict(
        original, match_id="fd:other", provider_fixture_id="199"
    )
    # The archive is immutable after construction. Rebuild the derived index
    # after changing this test input.
    corpus._absences.__dict__.pop("full", None)
    assert read(same)["reason"] == "fixture_identity_ambiguous"
    assert read(direct)["provider_fixture_id"] == "100"
    other = corpus._absences.indices["fd:other"]
    other["kickoff_utc"] = other["match_kickoff"] = utc(KICKOFF) + timedelta(hours=2)
    corpus._absences.__dict__.pop("full", None)
    assert read(same)["provider_fixture_id"] == "100"
    between = dict(same, kickoff_utc=utc(KICKOFF) + timedelta(hours=1))
    assert read(between)["reason"] == "fixture_identity_ambiguous"


def test_after_kickoff_daily_roster_uses_training_clock_only(injury_database):
    _past_players(injury_database)
    ingest(injury_database, captured="2026-11-01T12:00:00Z")
    selected, _, _, away = document()["response"]
    ingest(injury_database, data=_page(selected, away), captured=DAILY)
    _finish(injury_database)
    _seal(injury_database)
    corpus = history.load_corpus(injury_database, with_absences=True)
    players = PlayerHistory.read(injury_database, full_metrics=True)

    def read(at, **opts):
        return next(
            row
            for row in full_history(corpus, at, neutral_venues=NeutralVenues(), **opts)
            if row["match_id"] == "fd:target"
        )

    late = MONDAY + timedelta(seconds=1)
    assert not read(MONDAY)["home_absence"]["listed"]
    row = read(late)
    cell = row["home_absence"]
    assert cell["source"] == "daily_backfilled"
    assert cell["captured_utc"] == utc(DAILY) and cell["available_utc"] == MONDAY
    assert cell["missing_n"] == 1
    assert not read(late, captured_training_only=True)["home_absence"]["listed"]
    assert not corpus.view(late)[-1]["home_absence"]["listed"]
    assert not players._absences.players(row, late)[1]["home_absence"]["listed"]
    assert players._absences.training_players(row, late)[0] == ((10,), (20,))
    assert t164_model._full_absence_counts(row, late, training=True)[0][0] == 1
    assert np.isnan(t164_model._full_absence_counts(row, late, training=False)).all()
    assert full_history(corpus.truncated(late), late, neutral_venues=NeutralVenues())[-1] == row


@pytest.mark.parametrize("pregame", [False, True])
def test_backfill_page_priority_over_daily_history(injury_database, pregame):
    if pregame:
        ingest(injury_database)
    ingest(injury_database, daily=False, captured="2025-12-02T00:00:00Z")
    ingest(injury_database, captured=DAILY)
    _finish(injury_database)
    _seal(injury_database)
    corpus = history.load_corpus(injury_database, with_absences=True)
    [row] = full_history(corpus, MONDAY + timedelta(days=1), neutral_venues=NeutralVenues())
    assert row["home_absence"]["source"] == ("captured" if pregame else "backfilled")


def _coach(session, game, identity, name, side="home"):
    fields = _observation(game, f"{side}:team", side, 4)
    value = {"coach": {"id": identity, "name": name}}
    session.add(
        MatchLineup(
            **fields,
            endpoint="lineups",
            role="team",
            captured_before_kickoff=False,
            value=value,
            raw_value=value,
        )
    )


@pytest.mark.parametrize(
    ("first", "second", "changed"),
    [
        ("Marco Rose", "M. Rose", False),
        ("José Mourinho", "J. Mourinho", False),
        ("Marco Rose", "Marco Silva", True),
        ("Marco Rose", None, True),
        (None, "Marco Rose", True),
    ],
)
def test_coach_history_and_training_weight_follow_adjacent_names(
    db_session, first, second, changed
):
    for i in range(4):
        game = _fixture(db_session, f"apif:{i + 1}", START + timedelta(days=i * 7))
        if i < 3:
            _coach(db_session, game, 2 if i == 1 else 1, second if i == 1 else first)
            _coach(db_session, game, 10, "M. Rose", "away")
    db_session.flush()
    corpus = history.HistoryCorpus(db_session)
    at = START + timedelta(days=40)
    old = corpus.view(at)
    rows = corpus.view(at, extended_technical=True, metric_profile=FULL)
    assert rows[-1]["home_context"]["new_coach_first_five"] is changed
    assert rows[-1]["away_context"]["new_coach_first_five"] is False
    assert old[-1]["home_context"]["new_coach_first_five"] is True
    assert (11 in model._known_coach_changes(rows, at)) == changed
    assert set(model._known_coach_changes(old, at)) == {11}
    assert all("home_coach_name_key" not in row for row in old)


def test_training_joins_scores_and_retains_other_source_technical_revisions(db_session):
    game = _fixture(db_session, "apif:141", league="国际友谊赛")
    _fixture(db_session, "jc:195", league="国际赛")
    _stat(db_session, game, "shots", "home", 5, 5)
    _stat(db_session, game, "shots", "away", 5, 7)
    _coach(db_session, game, 123, "M. Rose")
    db_session.flush()
    corpus = history.HistoryCorpus(db_session)
    at = START + timedelta(days=3)
    original = corpus.view(at)
    assert len(original) == 2
    [row] = corpus.view(at, extended_technical=True, metric_profile=FULL)
    assert row["match_id"] == "jc:195"
    assert row["member_ids"] == ("apif:141", "jc:195")
    assert row["home_stats"]["shots"] == 5 and row["away_stats"]["shots"] == 7
    assert row["home_coach_id"] == 123
    [(clock, version)] = corpus.technical_revisions(row, metric_profile=FULL)
    assert version["home_stats"]["shots"] == 5
    # The result at +3h must not make technical numbers available before +5h.
    assert clock == (START + timedelta(hours=5)).value
    windows = FormHistory([row]).features(dict(row, kickoff_utc=at), at)
    for side in ("home", "away"):
        assert windows[side]["windows"][10]["match_ids"] == ["jc:195"]
    assert corpus.view(at) == original
    assert len(corpus.matches(START, at)) == 2


@pytest.mark.parametrize(
    ("hours", "seconds", "reverse", "disagree", "count"),
    [
        (0, 1, False, False, 2),
        (0, 0, False, True, 0),
        (6, 0, True, False, 0),
        (6, 1, True, False, 2),
    ],
)
def test_training_dedup_exact_and_reverse_bounds(
    db_session, hours, seconds, reverse, disagree, count
):
    _fixture(db_session, "apif:10")
    game = _fixture(
        db_session,
        "apif:11",
        START + timedelta(hours=hours, seconds=seconds),
        goals=(0, 0) if disagree else (2, 1),
    )
    if reverse:
        game.home_team_id, game.away_team_id = 12, 11
    db_session.flush()
    corpus = history.HistoryCorpus(db_session)
    at = START + timedelta(days=1)
    assert len(corpus.view(at)) == 2
    assert len(corpus.view(at, extended_technical=True, metric_profile=FULL)) == count


def test_overlapping_games_with_different_opponents_are_retained(db_session):
    db_session.add(Team(id=14, name="丙"))
    _fixture(db_session, "apif:10")
    second = _fixture(db_session, "apif:11")
    second.away_team_id = 14
    db_session.flush()
    assert (
        len(
            history.HistoryCorpus(db_session).view(
                START + timedelta(days=2), extended_technical=True, metric_profile=FULL
            )
        )
        == 2
    )


@pytest.mark.parametrize("read_time", [False, True])
def test_holdout_report_counts_identity_and_schedule(tmp_path, injury_database, read_time):
    if read_time:
        change(injury_database, ApifFixtureIndex, "100")
    ingest(injury_database)
    _seal(injury_database)
    corpus = history.load_corpus(injury_database, with_absences=True)
    target = dict(corpus.fixture("fd:target"), match_id="jc:other")
    archive = corpus._absences.full
    if not read_time:
        archive.indices["fd:target"]["captured_utc"] = "2026-08-02T10:09:00Z"
    prediction = {
        "t164_inputs": {
            "motivation": {"home": {"next_match": {"days": 3}}, "away": {"next_match": None}}
        }
    }
    receipts = []
    receipt = _target_evidence_counts(
        archive, [target], [prediction], utc(CAPTURE), receipts=receipts
    )
    assert receipts[0]["read_time"] is read_time
    assert receipt == dict(
        exact_fallback=int(not read_time),
        after_cutoff=int(not read_time),
        read_time=int(read_time),
        next_known=1,
        next_unknown=1,
    )
    forecasts, refs = tmp_path / "forecasts.jsonl", tmp_path / "refs.jsonl"
    row = _row("test:1", "2026-12-01T12:00:00+00:00")
    _write(forecasts, [row])
    _write(refs, [dict(match_id=row["match_id"], comparisons={})])
    summary = summarize(forecasts, refs, primary="t164-a")
    audit = dict(
        target_evidence=receipt,
        conditional_schedule_safe=True,
        team_ablation_reused_cutoffs_utc=[],
        checked=1,
        truncation_mismatches=[],
        outcome_mismatches=[],
        used_after_cutoff=0,
    )
    manifest = dict(
        status="实验",
        data_commit="a" * 40,
        database_sha256="b" * 64,
        elapsed_seconds=1,
        data_background=dict(coverage_text="覆盖", delay_text="延迟"),
        selection_sha256="c" * 64,
        audit=audit,
        metric_profile=FULL,
    )
    text = render(summary, manifest)
    assert "认比赛用的是最新的对照表，只决定截点前采到的哪份名单挂到哪场比赛上" in text
    assert f"对照采集时间晚于折截点的有 {int(not read_time)} 场" in text
    assert f"靠读的时候临时认球队认出的有 {int(read_time)} 场" in text
    assert (
        "赛程用的是最新的开球时间；回放里『离下一场还有几天』可能含截点之后才改的开球时间，不带进赛果"
        in text
    )
    assert "读到下一场的有 1 个，读不到的有 1 个" in text


def test_two_player_configurations_reuse_only_visible_observations(injury_database, monkeypatch):
    _past_players(injury_database)
    ingest(injury_database, daily=False, captured=DAILY)
    _finish(injury_database)
    _seal(injury_database)
    corpus = history.load_corpus(injury_database, with_absences=True)
    archive = PlayerHistory.read(injury_database, full_metrics=True)
    cache, features = {}, {}
    calls = []
    actual = t164_model.CandidateFold._personnel

    def track(self, row, at, trial, *, training=False):
        if training:
            calls.append((row["match_id"], trial.player_parameters))
        return actual(self, row, at, trial, training=training)

    monkeypatch.setattr(t164_model.CandidateFold, "_personnel", track)

    def replay(at, *, cached=True):
        context = _context(
            corpus,
            archive,
            at,
            feature_cache=features if cached else None,
            component_cache=cache if cached else None,
        )
        targets = context.targets(
            [dict(corpus.fixture("fd:target"), kickoff_utc=at + timedelta(days=2))]
        )
        result = []
        for trial in (TRIAL, replace(TRIAL, personnel_mode="lineup", regularization=3)):
            result.append(context.fold.predict(trial, targets))
        return _json(result), context.fold.personnel_cache_hits

    expected = []
    for after in (1, 8, 15):
        observed, hits = replay(MONDAY + timedelta(days=after))
        if after > 1:
            assert hits > 0
        expected.append(observed)
    assert len([m for m, _ in calls if m == "fd:target"]) == 2
    replay(MONDAY)
    assert len([m for m, _ in calls if m == "fd:target"]) == 4
    assert [replay(MONDAY + timedelta(days=i), cached=False)[0] for i in (1, 8, 15)] == expected


def test_player_caches_do_not_outlive_the_input_snapshot(injury_database):
    _past_players(injury_database)
    ingest(injury_database, daily=False, captured=DAILY)
    _finish(injury_database)
    _seal(injury_database)
    corpus = history.load_corpus(injury_database, with_absences=True)
    cache, features = {}, {}

    def run():
        archive = PlayerHistory.read(injury_database, full_metrics=True)
        context = _context(
            corpus,
            archive,
            MONDAY + timedelta(days=2),
            feature_cache=features,
            component_cache=cache,
        )
        context.fold._training_personnel(TRIAL)
        assert context.fold.personnel_cache_hits == 0
        assert context.fold.personnel_cache_misses > 0
        return context.fold.personnel.fitted(MONDAY, TRIAL.regularization)

    before = run()
    engine = get_engine(injury_database)
    try:
        with session_scope(engine) as session:
            player = session.query(MatchLineup).filter_by(role="player_stats").first()
            player.rating = 9.7
    finally:
        engine.dispose()
    after = run()
    assert before is not after
    assert before.regression is not after.regression
