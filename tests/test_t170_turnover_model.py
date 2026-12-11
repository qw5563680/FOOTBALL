"""Verify that turnover modifies the intended model layers at the intended clocks."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from test_t157_model import _row
from zucai.predict.goal_pricing import model, t164_context, t164_model, t170_transfers
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
from zucai.predict.goal_pricing.t164_players import PlayerHistory

DAY = timedelta(days=1)
PARAMETERS = model.Parameters(half_life_days=365, season_discount=0.7, coach_discount=0.5)
TRIAL = t164_model.Trial("t164-b", 6, False, 0, "both", "count", 3)
TURNOVER = {"threshold": 0.25, "discount": 0.5}


class Corpus:
    def __init__(self, rows):
        self.rows = rows

    def view(self, at, **kwargs):
        return [row for row in self.rows if row["available_utc"] < at]

    def technical_revisions(self, row):
        return []


class Transfers:
    def __init__(self, date):
        self.date = date
        self.calls = []


class StubAdapter:
    def __init__(self, transfers, personnel, **options):
        self.history = transfers
        self.options = options

    def change_dates(self, cutoff, threshold, teams=None):
        if threshold > 0.25 or self.history.date >= cutoff:
            return {}
        return {team: self.history.date for team in (1, 2) if teams is None or team in teams}

    def features(self, row, cutoff, *, threshold=None, discount=1, evidence=True):
        self.history.calls.append((row["match_id"], cutoff, evidence))
        active = self.history.date < cutoff
        return {
            "home": {
                "loss": {"attack": 2.0 if active else 0.0, "defense": 3.0 if active else 0.0},
                "gain": {"attack": 7.0 if active else 0.0, "defense": 5.0 if active else 0.0},
            },
            "away": {
                "loss": {"attack": None, "defense": 1.0 if active else 0.0},
                "gain": {"attack": 0.0, "defense": None if evidence else np.nan},
            },
            **({"discount": discount, "people_manifest_sha256": "a" * 64} if evidence else {}),
        }


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setattr(t170_transfers, "TurnoverAdapter", StubAdapter)
    history = [_row(index) for index in range(23)]
    target = _row(24)
    cutoff = target["kickoff_utc"] - DAY
    transfers = Transfers(history[12]["kickoff_utc"])
    corpus = Corpus(history)
    options = {
        "parameters": PARAMETERS,
        "schedule": MotivationSchedule([], {}),
        "zones": {},
        "players": PlayerHistory({}, {}, (), None, {}),
        "component_cache": {},
    }

    def prepare(mode=None, **turnover):
        extras = (
            {
                "turnover_history": transfers,
                "turnover": {**TURNOVER, "mode": mode, **turnover},
                "trial": TRIAL,
            }
            if mode is not None
            else {}
        )
        return t164_context.prepare_fold(corpus, cutoff, **options, **extras)

    return history, target, transfers, prepare


def test_long_term_a_multiplies_season_and_coach_plus_one_factor_per_affected_team():
    cutoff = datetime(2026, 10, 1, tzinfo=UTC)
    change = datetime(2026, 9, 9, tzinfo=UTC)
    before = _row(0, start=datetime(2025, 12, 1, tzinfo=UTC))
    just_before = replace_row(_row(1, start=change - timedelta(days=3, seconds=1)), 1, 4)
    equal = replace_row(_row(2, start=change - timedelta(days=6)), 1, 2)
    future = replace_row(_row(3, start=change - timedelta(days=8)), 3, 4)
    rows = [before, just_before, equal, future]
    coaches = {1: (change, change + DAY)}
    changes = {1: change, 2: change, 3: cutoff, 4: cutoff + DAY}
    effective = model.training_weights(
        rows, cutoff, PARAMETERS, coaches, turnover_changes=changes, turnover_discount=0.5
    )
    old = model.training_weights(rows, cutoff, PARAMETERS, coaches)
    without_coach_or_season = model.training_weights(
        rows, cutoff, replace(PARAMETERS, season_discount=1, coach_discount=1), {}
    )
    assert np.array_equal(model.turnover_change_counts(rows, cutoff, changes), [2, 1, 0, 0])
    assert effective == pytest.approx(old * np.asarray([0.25, 0.5, 1.0, 1.0]))
    assert effective[0] == pytest.approx(without_coach_or_season[0] * 0.7 * 0.5 * 0.5**2)


def replace_row(row, home, away):
    return dict(row, home_id=home, away_id=away)


def test_a_uses_effective_training_weights_and_preserves_730_day_correction_and_recent_form(
    setup, monkeypatch
):
    history, target, transfers, prepare = setup
    old_fit = model._fit_strength
    used = []

    def capture(prepared, parameters, weights):
        used.append(weights.copy())
        return old_fit(prepared, parameters, weights)

    monkeypatch.setattr(model, "_fit_strength", capture)
    baseline = prepare()
    changed = prepare("a")
    both = prepare("ab")
    strength_only = prepare("b")
    assert both.baseline is changed.baseline
    assert len(used) == 3
    np.testing.assert_array_equal(used[2], used[0])
    cutoff = changed.cutoff
    factors = np.power(
        0.5, model.turnover_change_counts(history, cutoff, {1: transfers.date, 2: transfers.date})
    )
    assert np.array_equal(used[1], used[0] * np.tile(factors, 2))
    assert changed.turnover_diagnostics == {
        "teams": 4,
        "changed_teams": {"0.35": 0, "0.25": 2, "0.15": 2},
        "discounted_training_matches": int(np.count_nonzero(factors < 1)),
    }
    training_weights = changed.fold._training_baseline()[3]
    np.testing.assert_array_equal(training_weights, baseline.fold._training_baseline()[3])
    trial = replace(TRIAL, opponent_adjusted=True)
    expected_form = baseline.fold._training_form(trial)
    for variant in (changed, both, strength_only):
        for actual, expected in zip(variant.fold._training_form(trial), expected_form, strict=True):
            np.testing.assert_array_equal(actual, expected)
    old_prediction = baseline.fold.predict(trial, [target])[0]
    a_prediction = changed.fold.predict(trial, [target])[0]
    assert a_prediction["t164_inputs"] == old_prediction["t164_inputs"]
    assert a_prediction["t170_inputs"]["discount"] == 0.5
    assert "turnover" not in a_prediction["t164_fit"]
    assert all(evidence for _, _, evidence in transfers.calls)
    assert changed.turnover_timings["change_dates"] > 0
    assert changed.turnover_timings["training_transfers"] == 0


@pytest.mark.parametrize("mode", ("b", "ab"))
def test_b_fits_historical_matches_at_their_own_kickoff_and_predicts_at_current_cutoff(setup, mode):
    history, target, transfers, prepare = setup
    context = prepare(mode, player_parameters={"player_half_life_days": 90})
    assert context.turnover.options["half_life_days"] == 90
    target_batch = [target]

    # A T170 replay can calculate probabilities without full receipts. The
    # daily/archive path must still give the same probabilities and include them.
    replay = context.fold.probabilities(TRIAL, target_batch)[0]
    result = context.fold.predict(TRIAL, target_batch)[0]
    assert replay == result["probabilities"]
    recorded = {
        match_id: (at, evidence)
        for match_id, at, evidence in transfers.calls
        if match_id != target["match_id"]
    }
    assert len(recorded) == len(history)
    for row in history:
        assert recorded[row["match_id"]] == (row["kickoff_utc"], False)
    training = context.fold._training_turnover().reshape(len(history), 2, 4)
    assert not np.any(training[12])
    assert training[13].tolist() == [[-2.0, 1.0, 7.0, 0.0], [0.0, 3.0, 0.0, -5.0]]
    assert transfers.calls[-1] == (target["match_id"], context.cutoff, True)
    assert (target["match_id"], context.cutoff, False) in transfers.calls
    assert result["t170_inputs"]["home"]["loss"]["attack"] == 2
    assert result["t170_inputs"]["people_manifest_sha256"] == "a" * 64
    assert result["t170_inputs"]["discount"] == (0.5 if mode == "ab" else 1)
    coefficients = result["t164_fit"]["turnover"]
    assert tuple(coefficients) == t164_model.TURNOVER_FIELDS
    assert all(value >= 0 for value in coefficients.values())
    assert context.turnover_timings["training_transfers"] > 0


def test_unused_turnover_keeps_grid_and_four_market_payloads_byte_identical(setup):
    _, target, transfers, prepare = setup
    old = prepare().fold.predict(TRIAL, [target])[0]
    without_turnover = prepare("none").fold
    result = without_turnover.predict(TRIAL, [target])[0]
    assert np.asarray(result["score_matrix"]).tobytes() == np.asarray(old["score_matrix"]).tobytes()
    assert result["probabilities"] == old["probabilities"]
    assert result["t164_inputs"] == old["t164_inputs"]
    assert result["t164_fit"] == old["t164_fit"]
    assert "t170_inputs" not in old
    assert result["t170_inputs"]["home"]["loss"]["attack"] == 2
    assert transfers.calls == [(target["match_id"], without_turnover.cutoff, True)]
    assert without_turnover._turnover_array is None
