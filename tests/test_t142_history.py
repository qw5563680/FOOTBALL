"""Offline cutoff and source proofs for the goal-pricing corpus."""

import hashlib

import pandas as pd
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from zucai.models import Base, Match, MatchEvent, MatchLineup, MatchStat, Result, Team
from zucai.predict.goal_pricing import history
from zucai.result_source_identity import record_result_identity
from zucai.result_source_links import record_result_link

KICKOFF = pd.Timestamp("2026-08-04T10:00Z")
TEAMS = (11, 12)
LEAGUE = "离线赛事"


def _fixture(
    session, key, kickoff=KICKOFF, *, available=None, counterpart=None, goals=(2, 1), league=LEAGUE
):
    match = Match(
        match_id=key,
        source=key.split(":", 1)[0],
        league=league,
        home_team_id=TEAMS[0],
        away_team_id=TEAMS[1],
        kickoff_utc=kickoff,
        status="finished",
        counterpart_id=counterpart,
    )
    session.add(match)
    session.flush()
    session.add(
        Result(
            match_id=key,
            home_goals=goals[0],
            away_goals=goals[1],
            ht_home_goals=1,
            ht_away_goals=0,
            available_utc=available if available is not None else kickoff + pd.Timedelta(hours=3),
            available_source="captured",
        )
    )
    return match


def _observation(match, stat, side, hours, *, provider="apif", basis="captured", version=1):
    captured = pd.Timestamp(match.kickoff_utc) + pd.Timedelta(hours=hours)
    return dict(
        provider=provider,
        provider_fixture_id=match.match_id.split(":", 1)[1]
        if provider == "apif"
        else match.match_id,
        record_key=stat,
        match_id=match.match_id,
        team_id=TEAMS[0] if side == "home" else TEAMS[1],
        side=side,
        period_basis="90",
        extra_time_included=False,
        eligible_90=True,
        captured_utc=captured,
        available_utc=captured if basis == "captured" else None,
        availability_basis=basis,
        raw_sha256=hashlib.sha256(f"{provider}:{stat}:{version}".encode()).hexdigest(),
        raw_location="offline:fixture",
        parser_version="synthetic-t142",
        version=version,
    )


def _stat(session, match, key, side, hours, value, **kwargs):
    fields = _observation(match, f"{side}:{key}", side, hours, **kwargs)
    provider = fields["provider"]
    session.add(
        MatchStat(
            **fields,
            endpoint="statistics" if provider == "apif" else "csv",
            stat_key=key,
            raw_value=value,
            value=value,
            unit="goals" if key == "expected_goals" else "count",
        )
    )


def _coach(session, match, side, hours, value):
    fields = _observation(match, f"{side}:team", side, hours)
    session.add(
        MatchLineup(
            **fields,
            endpoint="lineups",
            role="team",
            captured_before_kickoff=False,
            raw_value={"coach": {"id": value}},
            value={"coach": {"id": value}},
        )
    )


def _event(session, match, n, side, hours, event_type, detail, elapsed):
    fields = _observation(match, f"event:{n}", side, hours)
    session.add(
        MatchEvent(
            **fields,
            endpoint="events",
            event_type=event_type,
            detail=detail,
            elapsed=elapsed,
            raw_value={},
            value={},
        )
    )


@pytest.fixture
def db_session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all((Team(id=TEAMS[0], name="甲"), Team(id=TEAMS[1], name="乙")))
        session.flush()
        yield session
    engine.dispose()


def test_t142_archive_deduplicates_with_dated_proof_and_prefers_api_stats(db_session):
    fd = _fixture(db_session, "fd:E0:one")
    jc = _fixture(db_session, "jc:one", counterpart=fd.match_id)
    api = _fixture(db_session, "apif:172")
    record_result_link(db_session, api, jc, KICKOFF + pd.Timedelta(hours=12))
    _stat(db_session, fd, "shots_on_target", "home", 240, 8, provider="fd", basis="backfilled")
    _stat(db_session, api, "expected_goals", "home", 168, 1.3)
    _stat(db_session, api, "shots", "away", 168, 7)
    db_session.flush()

    corpus = history.HistoryCorpus(db_session)
    before_link = corpus.view(KICKOFF + pd.Timedelta(hours=11))
    assert {row["match_id"] for row in before_link} == {api.match_id, jc.match_id}
    [conservative] = corpus.view(KICKOFF + pd.Timedelta(hours=151))
    assert conservative["stat_tier"] == "fd"
    assert conservative["home_stats"] == {"shots_on_target": 8.0}
    assert conservative["member_ids"] == tuple(sorted((fd.match_id, jc.match_id, api.match_id)))
    [at_exact_time] = corpus.view(KICKOFF + pd.Timedelta(hours=168))
    assert at_exact_time["stat_tier"] == "fd"
    [crossed] = corpus.view(KICKOFF + pd.Timedelta(hours=169))
    assert crossed["match_id"] == jc.match_id
    assert crossed["stat_tier"] == "xg"
    assert crossed["home_stats"] == {"expected_goals": 1.3}
    assert crossed["away_stats"] == {"shots": 7.0}


def test_t142_technical_clock_is_strict_and_exact_seven_days_stays_observed(db_session):
    fixture = _fixture(db_session, "apif:555")
    late = 168.5
    _stat(db_session, fixture, "shots", "home", late, 9)
    _stat(db_session, fixture, "shots_inside_box", "away", 168, 4)
    _coach(db_session, fixture, "away", 168, 55)
    _event(db_session, fixture, 0, "home", 168, "Card", "Red Card", 60)
    _event(db_session, fixture, 1, "away", 168, "Goal", "Penalty", 1)
    _event(db_session, fixture, 2, "away", 168, "Goal", "Own Goal", 21)
    _fixture(db_session, "jc:future", kickoff=KICKOFF + pd.Timedelta(days=30))
    db_session.flush()

    corpus = history.HistoryCorpus(db_session)
    [early] = corpus.view(KICKOFF + pd.Timedelta(hours=5))
    assert early["home_stats"] == {}
    assert early["home_events"] == {}
    assert early["away_coach_id"] is None
    [comparison] = corpus.view(KICKOFF + pd.Timedelta(hours=5), policy=history.THREE_HOURS)
    assert comparison["home_stats"] == {"shots": 9.0}
    assert comparison["away_stats"] == {}
    [assumed] = corpus.view(pd.Timestamp("2026-08-10T12:01Z"))
    assert assumed["home_stats"] == {"shots": 9.0}
    assert assumed["away_stats"] == {}
    assert assumed["home_events"] == {}
    assert assumed["away_coach_id"] is None
    [known] = corpus.view(KICKOFF + pd.Timedelta(hours=170))
    assert known["away_stats"] == {"shots_inside_box": 4.0}
    assert known["home_events"]["red_minutes"] == (60,)
    assert known["home_events"]["red_fraction"] == pytest.approx(1 / 3)
    assert known["away_events"]["penalties"] == 1
    assert known["away_events"]["own_goals"] == 1
    assert known["away_coach_id"] == 55


def test_t142_pregame_context_uses_only_earlier_available_games(db_session):
    first = _fixture(db_session, "apif:1")
    second_time = KICKOFF + pd.Timedelta(days=3)
    second = _fixture(db_session, "apif:2", kickoff=second_time)
    third_time = KICKOFF + pd.Timedelta(days=8)
    _fixture(db_session, "apif:3", kickoff=third_time)
    _coach(db_session, first, "home", 4, 101)
    _coach(db_session, second, "home", 4, 102)
    db_session.flush()

    corpus = history.HistoryCorpus(db_session)
    cutoff = second_time + pd.Timedelta(hours=3, minutes=1)
    [old_coach] = corpus.targets(
        cutoff, corpus.matches(third_time, third_time + pd.Timedelta(days=1))
    )
    assert old_coach["home_context"] == dict(
        rest_days=5.0, recent14=2, season_games=2, new_coach_first_five=False
    )
    no_later_than = second_time + pd.Timedelta(hours=4, minutes=1)
    [new_coach] = corpus.targets(no_later_than, [old_coach])
    assert new_coach["home_context"]["new_coach_first_five"] is True
    historical = {row["match_id"]: row for row in corpus.view(third_time + pd.Timedelta(days=1))}
    assert not historical[second.match_id]["home_context"]["new_coach_first_five"]
    assert historical["apif:3"]["home_context"] == new_coach["home_context"]
    assert "home_goals" not in old_coach and "home_stats" not in old_coach


def test_t142_prunes_future_raw_rows_before_recomputing_and_works_without_quote_tables(db_session):
    cutoff = pd.Timestamp("2026-08-10T12:01Z")
    fixture = _fixture(db_session, "apif:999")
    late_result = _fixture(
        db_session, "jc:late-result", KICKOFF + pd.Timedelta(days=1), available=cutoff
    )
    future_fixture = _fixture(db_session, "apif:1000", cutoff + pd.Timedelta(days=1))
    _stat(db_session, fixture, "shots", "home", 180, 5)
    _stat(db_session, fixture, "shots_inside_box", "away", 168, 6)
    _coach(db_session, fixture, "away", 168, 1)
    _event(db_session, fixture, 0, "away", 168, "Goal", "Penalty", 3)
    db_session.flush()

    corpus = history.HistoryCorpus(db_session)
    training = corpus.view(cutoff)
    pruned = corpus.truncated(cutoff)
    assert history.future_rows_used(training, cutoff) == 0
    assert pruned.view(cutoff) == training
    assert len(pruned._results) == 1
    assert late_result.match_id not in {r["match_id"] for r in training}
    assert future_fixture.match_id not in pruned._fixtures
    assert fixture.match_id not in pruned._events and fixture.match_id not in pruned._coaches
    assert [observation.key for observation in pruned._statistics[fixture.match_id]] == [
        "home:shots"
    ]
    assert training[0]["home_stats"] == {"shots": 5.0}

    for table in ("odds", "closing_odds"):
        db_session.execute(text(f"DROP TABLE {table}"))
    assert history.HistoryCorpus(db_session).view(cutoff) == training


def test_t142_assumed_technical_clocks_can_keep_late_capture_at_the_historical_cutoff():
    exact_week = KICKOFF + pd.Timedelta(days=7)
    later_than_week = exact_week + pd.Timedelta(seconds=1)
    monday_noon = pd.Timestamp("2026-08-10T12:00:00Z")
    assert (
        history.effective_technical_time(KICKOFF, exact_week, exact_week, "captured") == exact_week
    )
    assert (
        history.effective_technical_time(KICKOFF, later_than_week, later_than_week, "captured")
        == monday_noon
    )
    assert history.effective_technical_time(KICKOFF, KICKOFF, None, "backfilled") == monday_noon


def test_t142_t63_overlap_quarantine_waits_for_both_labels_to_be_known(db_session):
    league = "英超"
    for team in TEAMS:
        db_session.get(Team, team).aliases = [f"apif:{league}:team:{team}"]
    api = _fixture(db_session, "apif:12", league=league)
    fd = _fixture(db_session, "fd:E0:12", league=league, available=KICKOFF + pd.Timedelta(hours=6))
    record_result_identity(db_session, api, KICKOFF + pd.Timedelta(hours=4))
    corpus = history.HistoryCorpus(db_session)
    [early] = corpus.view(KICKOFF + pd.Timedelta(hours=5))
    assert early["match_id"] == api.match_id
    [later] = corpus.view(KICKOFF + pd.Timedelta(hours=7))
    assert later["match_id"] == fd.match_id
    assert later["member_ids"] == (fd.match_id,)  # Quarantine grants no same-match proof.


def test_t142_missing_half_scores_remain_json_null_alongside_known_half_scores(db_session):
    known = _fixture(db_session, "jc:half")
    missing = _fixture(db_session, "apif:123", kickoff=KICKOFF + pd.Timedelta(hours=1))
    db_session.get(Result, missing.match_id).ht_away_goals = None
    rows = {
        row["match_id"]: row
        for row in history.HistoryCorpus(db_session).view(KICKOFF + pd.Timedelta(hours=5))
    }
    assert type(rows[known.match_id]["ht_away_goals"]) is int
    assert rows[missing.match_id]["ht_away_goals"] is None
