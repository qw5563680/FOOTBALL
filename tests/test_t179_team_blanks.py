"""Use stored API-Football snapshot proof, never neighboring captures, for team zeroes."""

import hashlib

import pandas as pd
import pytest
from sqlalchemy import select

from test_t142_history import KICKOFF, TEAMS, _fixture, _observation, db_session  # noqa: F401
from zucai.models import MatchStat
from zucai.predict.goal_pricing.history import HistoryCorpus
from zucai.predict.goal_pricing.model import (
    FULL_METRIC_PROFILE,
    TEAM_BLANK_METRICS,
    fit_earned_goals,
)
from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory


def _stat(session, match, key, value, *, reason=None, side="home", hours=4, raw="one", **changes):
    fields = _observation(match, f"{side}:{key}", side, hours)
    fields["raw_sha256"] = hashlib.sha256(raw.encode()).hexdigest()
    fields.update(changes)
    stat = MatchStat(
        **fields,
        endpoint="statistics" if fields["provider"] == "apif" else "csv",
        stat_key=key,
        value=value,
        raw_value=None if reason else value,
        missing_reason=reason,
        unit="count",
    )
    session.add(stat)
    return stat


def _view(corpus, cutoff=None):
    return corpus.view(
        cutoff if cutoff is not None else KICKOFF + pd.Timedelta(hours=10),
        with_schedule=False,
        extended_technical=True,
        metric_profile=FULL_METRIC_PROFILE,
    )


def _counts(*, original=0, zeroed=0, missing=0):
    return dict(original=original, zeroed=zeroed, missing=missing)


def test_only_three_explicit_nulls_become_zero_with_same_snapshot_number(db_session):  # noqa: F811
    game = _fixture(db_session, "apif:17901")
    for key in TEAM_BLANK_METRICS:
        _stat(db_session, game, key, None, reason="null")
    for key in ("shots", "fouls", "passes", "saves", "corners"):
        _stat(db_session, game, key, None, reason="null")
    _stat(db_session, game, "possession", 51)
    db_session.flush()
    before = list(
        db_session.execute(select(MatchStat.stat_key, MatchStat.value, MatchStat.raw_value))
    )
    corpus = HistoryCorpus(db_session)
    assert "_full_statistics" not in corpus.__dict__
    [legacy] = corpus.view(KICKOFF + pd.Timedelta(hours=10), extended_technical=True)
    assert legacy["home_stats"] == {"possession": 51.0}
    assert "_full_statistics" not in corpus.__dict__
    [row] = _view(corpus)
    assert row["home_stats"] == {"possession": 51.0, **dict.fromkeys(TEAM_BLANK_METRICS, 0.0)}
    assert row["away_stats"] == {}
    assert row["team_blank_counts"] == dict.fromkeys(TEAM_BLANK_METRICS, _counts(zeroed=1))
    fitted = fit_earned_goals(
        [row],
        cutoff=KICKOFF + pd.Timedelta(hours=10),
        extended=True,
        metric_profile=FULL_METRIC_PROFILE,
    )
    assert fitted.blank_counts == row["team_blank_counts"]
    receipt = fitted.coefficients["api"]
    assert receipt["n_sides"] == 1
    assert receipt["observed_counts"]["yellow_cards"] == 1
    assert receipt["observed_counts"]["red_cards"] == 1
    assert receipt["observed_counts"]["offsides"] == 1
    assert receipt["observed_counts"]["shots"] == 0
    assert receipt["observed_counts"]["free_kicks_conceded"] == 0
    assert before == list(
        db_session.execute(select(MatchStat.stat_key, MatchStat.value, MatchStat.raw_value))
    )


@pytest.mark.parametrize("reason", ["not_provided", None, "not_provided_before_2024"])
def test_absent_or_unproven_null_does_not_become_zero(db_session, reason):  # noqa: F811
    game = _fixture(db_session, "apif:17902")
    _stat(db_session, game, "yellow_cards", None, reason=reason)
    _stat(db_session, game, "shots", 8)
    db_session.flush()
    [row] = _view(HistoryCorpus(db_session))
    assert "yellow_cards" not in row["home_stats"]
    assert row["team_blank_counts"]["yellow_cards"] == _counts(missing=1)


@pytest.mark.parametrize(
    "different", ["sha", "capture", "side", "fixture", "team", "retained", "future"]
)
def test_other_snapshot_or_unobserved_numbers_cannot_prove_zero(db_session, different):  # noqa: F811
    game = _fixture(db_session, "apif:17903")
    _stat(db_session, game, "red_cards", None, reason="null")
    changes = {}
    if different == "sha":
        changes["raw"] = "different"
    elif different == "capture":
        changes["hours"] = 5
    elif different == "side":
        changes["side"] = "away"
    elif different == "fixture":
        changes["provider_fixture_id"] = "17999"
    elif different == "team":
        changes["team_id"] = TEAMS[1]
    elif different == "retained":
        changes["reason"] = "partial_null_retained"
    else:
        changes["available_utc"] = KICKOFF + pd.Timedelta(hours=12)
    _stat(db_session, game, "shots", 8, **changes)
    db_session.flush()
    [row] = _view(HistoryCorpus(db_session))
    assert "red_cards" not in row["home_stats"]
    assert row["team_blank_counts"]["red_cards"] == _counts(missing=2 if different == "side" else 1)


def test_latest_explicit_null_suppresses_older_number_and_revisions_are_scoped(db_session):  # noqa: F811
    game = _fixture(db_session, "apif:17904")
    _stat(db_session, game, "red_cards", 2)
    _stat(db_session, game, "shots", 8)
    _stat(db_session, game, "red_cards", None, reason="null", hours=7, raw="later", version=2)
    _stat(db_session, game, "corners", 3, hours=7, raw="later")
    db_session.flush()
    corpus = HistoryCorpus(db_session)
    exact = KICKOFF + pd.Timedelta(hours=7)
    [before] = _view(corpus, exact)
    assert before["home_stats"]["red_cards"] == 2
    [after] = _view(corpus, exact + pd.Timedelta(nanoseconds=1))
    assert after["home_stats"]["red_cards"] == 0
    assert after["team_blank_counts"]["red_cards"] == _counts(zeroed=1)
    [legacy] = corpus.view(exact + pd.Timedelta(seconds=1), extended_technical=True)
    assert legacy["home_stats"]["red_cards"] == 2
    revisions = corpus.technical_revisions(after, metric_profile=FULL_METRIC_PROFILE)
    assert [version["home_stats"]["red_cards"] for _, version in revisions] == [2.0, 0.0]
    cropped = corpus.truncated(exact)
    assert cropped.technical_revisions(after, metric_profile=FULL_METRIC_PROFILE) == revisions[:1]
    assert _view(cropped, exact) == [before]


def test_latest_null_without_same_snapshot_number_does_not_use_older_support(db_session):  # noqa: F811
    game = _fixture(db_session, "apif:17905")
    _stat(db_session, game, "yellow_cards", 1)
    _stat(db_session, game, "shots", 8)
    _stat(db_session, game, "yellow_cards", None, reason="null", hours=7, raw="later", version=2)
    db_session.flush()
    [row] = _view(HistoryCorpus(db_session))
    assert row["home_stats"] == {"shots": 8.0}
    assert row["team_blank_counts"]["yellow_cards"] == _counts(missing=1)


def test_all_null_sides_are_audited_even_without_any_numeric_archive(db_session):  # noqa: F811
    game = _fixture(db_session, "apif:17906", league="英甲")
    for side in ("home", "away"):
        for key in TEAM_BLANK_METRICS:
            _stat(db_session, game, key, None, reason="null", side=side)
    db_session.flush()
    corpus = HistoryCorpus(db_session)
    assert corpus.first_team_technical_utc is None
    cutoff = pd.Timestamp("2026-09-02T00:00Z")
    rows = _view(corpus, cutoff)
    assert rows[0]["stat_tier"] == "none"
    technical = TechnicalFormHistory(rows, corpus, metric_profile=FULL_METRIC_PROFILE)
    fitted = technical.earned_at(cutoff)
    assert fitted.counts == {}
    assert fitted.blank_counts == dict.fromkeys(TEAM_BLANK_METRICS, _counts(missing=2))
    assert fitted.coefficients == {}


def test_api_census_is_retained_when_fd_provides_the_numeric_model_rows(db_session):  # noqa: F811
    game = _fixture(db_session, "apif:17907")
    for key in TEAM_BLANK_METRICS:
        _stat(db_session, game, key, None, reason="null")
    for side in ("home", "away"):
        _stat(db_session, game, "shots", 10, side=side, provider="fd")
        _stat(db_session, game, "red_cards", None, reason="null", side=side, provider="fd")
    db_session.flush()
    [row] = _view(HistoryCorpus(db_session))
    assert row["stat_tier"] == "fd"
    assert row["home_stats"] == row["away_stats"] == {"shots": 10.0}
    fitted = fit_earned_goals([row], extended=True, metric_profile=FULL_METRIC_PROFILE)
    assert fitted.blank_counts == dict.fromkeys(TEAM_BLANK_METRICS, _counts(missing=1))
    assert fitted.coefficients["fd"]["n_sides"] == 2
    assert fitted.coefficients["fd"]["observed_counts"]["red_cards"] == 0


def test_original_values_and_legacy_receipt_shape_remain_unchanged(db_session):  # noqa: F811
    game = _fixture(db_session, "apif:17908")
    for key, value in zip(TEAM_BLANK_METRICS, (0, 1, 2), strict=True):
        _stat(db_session, game, key, value)
    db_session.flush()
    corpus = HistoryCorpus(db_session)
    rows = _view(corpus)
    fitted = fit_earned_goals(rows, extended=True, metric_profile=FULL_METRIC_PROFILE)
    assert fitted.blank_counts == dict.fromkeys(TEAM_BLANK_METRICS, _counts(original=1))
    legacy_rows = corpus.view(KICKOFF + pd.Timedelta(hours=10), extended_technical=True)
    legacy = fit_earned_goals(legacy_rows, extended=True)
    assert legacy.blank_counts is None
    assert all("observed_counts" not in receipt for receipt in legacy.coefficients.values())
