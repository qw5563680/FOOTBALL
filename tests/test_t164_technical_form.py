"""Constructed, entirely offline examples for cutoff-aware technical form."""

import numpy as np
import pandas as pd
import pytest

from test_t142_history import _coach, _event, _fixture, _stat, db_session  # noqa: F401
from test_t157_same_level_form import _game
from zucai.predict.goal_pricing.history import HistoryCorpus, effective_technical_time
from zucai.predict.goal_pricing.model import fit_earned_goals
from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory


def _technical(session, match, hours, *, basis="captured"):
    for side, xg, prevented in (("home", 2.4, -0.2), ("away", 0.7, 0.6)):
        _stat(session, match, "expected_goals", side, hours, xg, basis=basis)
        _stat(session, match, "goals_prevented", side, hours, prevented, basis=basis)
        _stat(session, match, "saves", side, hours, 3, basis=basis)
        _stat(session, match, "offsides", side, hours, 2, basis=basis)
        _stat(session, match, "fouls", side, hours, 9, basis=basis)


def test_t164_technical_window_uses_the_month_start_fit_and_keeps_goals_without_tech(
    db_session,  # noqa: F811
):
    league = "英甲"
    sep = pd.Timestamp("2026-09-01T00:00Z")
    fit_pool = [
        _fixture(db_session, f"apif:{i}", sep - pd.Timedelta(days=i), league=league)
        for i in (1, 2, 3)
    ]
    for game in fit_pool:
        _technical(db_session, game, 3)
    eligible = _fixture(db_session, "apif:5", sep + pd.Timedelta(days=1), league=league)
    late = _fixture(db_session, "apif:6", sep + pd.Timedelta(days=2), league=league)
    _technical(db_session, eligible, 3)
    _technical(db_session, late, 120)
    db_session.flush()
    archive = HistoryCorpus(db_session)
    day = sep + pd.Timedelta(days=4)
    rows = archive.view(day, with_schedule=False, extended_technical=True)
    selected = {row["match_id"]: row for row in rows}
    assert selected[late.match_id]["stat_tier"] == "none"
    assert selected[eligible.match_id]["home_stats"]["goals_prevented"] == -0.2

    form = TechnicalFormHistory(rows, archive)
    target = dict(selected[late.match_id], match_id="target", kickoff_utc=day)
    windows = form.features(target, day)["home"]["windows"]
    for window in windows.values():
        assert window["count"] == 5
        assert window["technical_count"] == 4
        assert window["earned_count"] == 4
        assert window["technical_match_ids"] == window["earned_match_ids"]
        assert late.match_id in window["match_ids"]
        assert late.match_id not in window["technical_match_ids"]

    month_history = archive.view(sep, with_schedule=False, extended_technical=True)
    direct = fit_earned_goals(month_history, cutoff=sep, extended=True)
    assert direct.coefficients == form.earned_at(day).coefficients
    slopes = direct.coefficients["xg"]["standardized_coefficients"]
    assert {"fouls", "offsides", "saves", "goals_prevented"} <= slopes.keys()
    assert direct.coefficients["xg"]["ridge_alpha"] == 1
    assert direct.coefficients["xg"]["validation_n_sides"] == 0
    assert (
        "goals_prevented"
        not in fit_earned_goals(month_history).coefficients["xg"]["standardized_coefficients"]
    )
    technical = direct.targets([selected[eligible.match_id]], require_technical=True)[0]
    np.testing.assert_allclose(
        [windows[6]["earned_goals_for"], windows[6]["earned_goals_against"]], technical
    )
    assert windows[6]["earned_attack_ratio"] == pytest.approx(1.0)
    assert windows[6]["earned_defense_ratio"] == pytest.approx(1.0)

    cropped = archive.truncated(day)
    cropped_rows = cropped.view(day, with_schedule=False, extended_technical=True)
    assert TechnicalFormHistory(cropped_rows, cropped).features(target, day) == form.features(
        target, day
    )


def test_t164_observed_stats_count_even_before_first_monthly_fit(
    db_session,  # noqa: F811
    monkeypatch,
):
    kickoff = pd.Timestamp("2026-11-04T12:00Z")
    capture = kickoff + pd.Timedelta(hours=4)
    day = pd.Timestamp("2026-11-06T12:00Z")
    game = _fixture(db_session, "apif:19", kickoff, league="英甲")
    _technical(db_session, game, 4)
    db_session.flush()

    archive = HistoryCorpus(db_session)
    assert archive.first_team_technical_utc == capture
    rows = archive.view(day, with_schedule=False, extended_technical=True)
    form = TechnicalFormHistory(rows, archive)
    target = dict(rows[0], match_id="target", kickoff_utc=day)

    def skipped(*_args, **_kwargs):
        pytest.fail("No month-start evidence or pre-capture windows to materialize")

    with monkeypatch.context() as before:
        before.setattr(archive, "view", skipped)
        before.setattr(archive, "technical_revisions", skipped)
        assert form.earned_at(day).counts == {}
        cutoff_window = form.features(target, capture)["home"]["windows"][6]
    assert (cutoff_window["count"], cutoff_window["technical_count"]) == (1, 0)

    november = form.features(target, day)["home"]["windows"][6]
    assert (november["count"], november["technical_count"], november["earned_count"]) == (1, 1, 0)
    assert november["technical_match_ids"] == [game.match_id]
    assert november["earned_match_ids"] == []
    assert november["earned_goals_for"] is None
    assert november["earned_goals_against"] is None

    december = pd.Timestamp("2026-12-02T12:00Z")
    target["kickoff_utc"] = december
    december_window = form.features(target, december)["home"]["windows"][6]
    assert (december_window["technical_count"], december_window["earned_count"]) == (1, 1)
    assert december_window["earned_match_ids"] == [game.match_id]


@pytest.mark.parametrize(("basis", "hours"), [("backfilled", 240), ("captured", 192)])
def test_t164_uses_next_monday_for_historical_team_observations(
    db_session,  # noqa: F811
    basis,
    hours,
):
    kickoff = pd.Timestamp("2026-11-04T12:00Z")
    monday = pd.Timestamp("2026-11-09T12:00Z")
    match = _fixture(db_session, "apif:20", kickoff, league="英甲")
    _technical(db_session, match, hours, basis=basis)
    _event(db_session, match, 1, "home", 192, "Goal", "Penalty", 20)
    _coach(db_session, match, "away", 240, 42)
    db_session.flush()

    corpus = HistoryCorpus(db_session)
    assert corpus.first_team_technical_utc == monday
    epsilon = pd.Timedelta(microseconds=1)
    [known_row] = corpus.view(monday + epsilon, with_schedule=False, extended_technical=True)
    form = TechnicalFormHistory([known_row], corpus)
    target = dict(known_row, match_id="target", kickoff_utc=monday + epsilon)
    for cutoff in (monday - epsilon, monday):
        [row] = corpus.view(cutoff, with_schedule=False, extended_technical=True)
        assert row["stat_tier"] == "none"
        assert row["home_events"] == {}
        assert row["away_coach_id"] is None
        window = form.features(target, cutoff)["home"]["windows"][6]
        assert (window["count"], window["technical_count"], window["earned_count"]) == (1, 0, 0)
        assert corpus.truncated(cutoff).first_team_technical_utc is None

    assert known_row["home_stats"]["goals_prevented"] == -0.2
    assert known_row["home_events"]["penalties"] == 1
    assert known_row["away_coach_id"] == 42
    assert known_row["away_coach_available_utc"] == monday
    assert known_row["earned_technical_available_utc"] == monday
    window = form.features(target, monday + epsilon)["home"]["windows"][6]
    assert (window["count"], window["technical_count"], window["earned_count"]) == (1, 1, 0)
    [legacy] = corpus.view(monday + epsilon, with_schedule=False)
    assert "goals_prevented" not in legacy["home_stats"]
    assert legacy["technical_available_utc"] == monday


def test_t164_recent_capture_at_seven_days_keeps_later_published_time():
    kickoff = pd.Timestamp("2026-11-04T12:00Z")
    captured = kickoff + pd.Timedelta(days=7)
    published = captured + pd.Timedelta(minutes=5)
    assert effective_technical_time(kickoff, captured, published, "captured") == published
    assert effective_technical_time(kickoff, captured, captured, "captured") == captured
    assert effective_technical_time(
        kickoff, captured + pd.Timedelta(microseconds=1), published, "captured"
    ) == pd.Timestamp("2026-11-09T12:00Z")


def test_t164_selects_earned_ridge_on_chronological_training_tail():
    start = pd.Timestamp("2026-10-01T00:00Z")
    cutoff = pd.Timestamp("2026-12-01T00:00Z")
    rows = []
    for index in range(50):
        kickoff = start + pd.Timedelta(days=index)
        xg = 0.4 if index % 2 == 0 else 2.8
        # The held-out tail favors shrinking a relationship learned earlier.
        home_score = 6 if (xg > 2) == (index < 40) else 0
        rows.append(
            dict(
                kickoff_utc=kickoff,
                available_utc=kickoff + pd.Timedelta(hours=3),
                earned_technical_available_utc=kickoff + pd.Timedelta(hours=4),
                stat_tier="xg",
                home_goals=home_score,
                away_goals=6 - home_score,
                home_stats={"expected_goals": xg},
                away_stats={"expected_goals": 3.2 - xg},
            )
        )

    fitted = fit_earned_goals(rows, cutoff=cutoff, extended=True)
    receipt = fitted.coefficients["xg"]
    assert receipt["ridge_alpha"] == 10
    assert receipt["n_sides"] == 100
    assert receipt["validation_n_sides"] == 20
    assert receipt["validation_cutoff_utc"] == "2026-11-10T04:00:00+00:00"
    late = dict(rows[0], earned_technical_available_utc=cutoff, home_goals=10)
    assert fit_earned_goals([*rows, late], cutoff=cutoff, extended=True).coefficients == (
        fitted.coefficients
    )
    assert "ridge_alpha" not in fit_earned_goals(rows, cutoff=cutoff).coefficients["xg"]


def test_t164_technical_ratios_and_opponent_adjustment_use_the_right_home_away_means():
    rows = [
        _game("one", "英超", "2026-09-01", 2, 3),
        _game("two", "英超", "2026-09-03", 1, 2),
        _game("three", "英超", "2026-09-05", 2, 1),
    ]
    estimates = {"one": (1.0, 4.0), "two": (3.0, 1.0), "three": (2.0, 5.0)}

    class PairModel:
        def targets(self, rows, *, require_technical):
            assert require_technical
            return np.array([row["pair"] for row in rows]).reshape(-1, 2)

    class Corpus:
        def technical_revisions(self, row):
            return [
                (
                    pd.Timestamp(row["available_utc"]).value,
                    {
                        "pair": estimates[row["match_id"]],
                        "stat_tier": "xg",
                        "home_stats": {"expected_goals": 1},
                        "away_stats": {"expected_goals": 1},
                    },
                )
            ]

    month = pd.Timestamp("2026-09-01T00:00Z")
    form = TechnicalFormHistory(rows, Corpus(), earned_models={month: PairModel()})
    target = _game("next", "英超", "2026-09-07", 1, 9)
    kickoff = target["kickoff_utc"]
    raw = form.features(target, kickoff)["home"]["windows"][6]
    adjusted = form.features(target, kickoff, opponent_adjusted=True)["home"]["windows"][6]
    exposure = (1.0 + 3 + 2) / 3 + (4.0 + 1 + 5) / 3
    assert raw["technical_count"] == 2
    assert raw["earned_count"] == 2
    assert raw["earned_goals_for"] == 4.0
    assert raw["earned_goals_against"] == 1.5
    assert raw["earned_attack_ratio"] == pytest.approx((2 * 8 / exposure + 6) / 8)
    assert raw["earned_defense_ratio"] == pytest.approx((2 * 3 / exposure + 6) / 8)
    # At game two opponent 2 had matched league means. At game three its
    # attack was 2 over 4.5 venue goals, and defense was 7 over 4.5.
    attack = (2 * 2 / 4.5 + 6) / 8
    defense = (2 * 7 / 4.5 + 6) / 8
    assert adjusted["earned_attack_ratio"] == pytest.approx(
        (2 * (3 + 5 / defense) / exposure + 6) / 8
    )
    assert adjusted["earned_defense_ratio"] == pytest.approx(
        (2 * (1 + 2 / attack) / exposure + 6) / 8
    )


def test_t164_technical_revisions_obey_exact_cutoff_and_keep_earlier_values(
    db_session,  # noqa: F811
):
    match = _fixture(db_session, "apif:17", league="英甲")
    _stat(db_session, match, "expected_goals", "home", 4, 0.5)
    _stat(db_session, match, "expected_goals", "away", 4, 1.5)
    _stat(db_session, match, "expected_goals", "home", 7, 2.5, version=2)
    _stat(db_session, match, "expected_goals", "home", 240, 3.5, version=3)
    db_session.flush()

    corpus = HistoryCorpus(db_session)
    kickoff = pd.Timestamp(match.kickoff_utc)
    revised_at = kickoff + pd.Timedelta(hours=7)
    known_at = revised_at + pd.Timedelta(seconds=1)
    [same_time] = corpus.view(revised_at, with_schedule=False, extended_technical=True)
    [after] = corpus.view(known_at, with_schedule=False, extended_technical=True)
    assert same_time["home_stats"] == {"expected_goals": 0.5}
    assert after["home_stats"] == {"expected_goals": 2.5}
    assert not fit_earned_goals([after], cutoff=revised_at, extended=True).counts
    assert fit_earned_goals([same_time], cutoff=revised_at, extended=True).counts == {"xg": 2}
    revisions = corpus.technical_revisions(after)

    assert [time for time, _ in revisions] == [
        (kickoff + pd.Timedelta(hours=4)).value,
        revised_at.value,
        pd.Timestamp("2026-08-10T12:00Z").value,
    ]
    assert [version["home_stats"]["expected_goals"] for _, version in revisions] == [0.5, 2.5, 3.5]
    cropped = corpus.truncated(revised_at)
    assert cropped.technical_revisions(after) == revisions[:1]

    monday = pd.Timestamp("2026-08-10T12:00Z")
    [exact] = corpus.view(monday, with_schedule=False, extended_technical=True)
    assert exact["home_stats"]["expected_goals"] == 2.5
    cropped = corpus.truncated(monday)
    assert cropped.technical_revisions(after) == revisions[:2]

    past_monday = monday + pd.Timedelta(microseconds=1)
    cropped = corpus.truncated(past_monday)
    [visible] = cropped.view(past_monday, with_schedule=False, extended_technical=True)
    assert visible["home_stats"]["expected_goals"] == 3.5
    assert visible["earned_technical_available_utc"] == monday
    assert cropped.technical_revisions(after) == revisions
    [late_source] = [item for item in cropped._statistics[match.match_id] if item.version == 3]
    assert late_source.captured == kickoff + pd.Timedelta(hours=240)
