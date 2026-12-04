"""Offline checks for centered, sign-constrained absence effects."""

import json
from dataclasses import replace
from itertools import product
from math import exp, factorial, log

import numpy as np
import pandas as pd
import pytest

from zucai.predict.goal_pricing import model

CUTOFF = pd.Timestamp("2026-08-03T00:00Z")
FIXTURE = {
    "home_id": 1,
    "away_id": 2,
    "league": "英超",
    "home_context": {"rest_days": 3, "recent14": 4, "season_games": 3},
    "away_context": {"rest_days": 6, "recent14": 2, "season_games": 20},
}


def _listed(count, at):
    return {"listed": True, "missing_n": count, "source": "captured", "available_utc": at}


def _training(*, own_direction=-1, opponent_direction=1):
    rows = []
    combinations = list(product((0, 6), repeat=2))
    for index, (home, away) in enumerate(combinations * 16):
        kickoff = CUTOFF - pd.Timedelta(days=64 - index)
        seen = kickoff - pd.Timedelta(hours=2)
        rows.append(
            {
                **FIXTURE,
                "home_id": 1 + (index // 4) % 2,
                "away_id": 2 - (index // 4) % 2,
                "kickoff_utc": kickoff,
                "available_utc": kickoff + pd.Timedelta(hours=3),
                "home_goals": 4 + (own_direction * home + opponent_direction * away) // 2,
                "away_goals": 4 + (own_direction * away + opponent_direction * home) // 2,
                "home_context": {"rest_days": 3 + index % 7, "season_games": index},
                "away_context": {"rest_days": 6 - index % 5, "season_games": index},
                "home_absence": _listed(home, seen),
                "away_absence": _listed(away, seen),
            }
        )
    return rows


def _json(prediction):
    return json.dumps(prediction, allow_nan=False, sort_keys=True).encode()


def test_joint_fit_reuses_t142_and_changes_only_non_neutral_absence_counts(monkeypatch):
    rows = _training()
    params = model.Parameters()
    legacy_prediction = model.fit(rows, CUTOFF, params).predict(FIXTURE)
    calls = []
    fit_strength = model._fit_strength

    def track_strength(data, parameters, weights):
        calls.append(data.cutoff)
        return fit_strength(data, parameters, weights)

    monkeypatch.setattr(model, "_fit_strength", track_strength)
    baseline, variants = model.fit_pair(rows, CUTOFF, params, absence_alphas=model.ABSENCE_ALPHAS)
    assert calls == [CUTOFF]
    assert list(variants) == [1.0, 0.1, 0.01]
    assert _json(baseline.predict(FIXTURE)) == _json(legacy_prediction)
    learned = variants[0.1]
    assert learned.attack is baseline.attack and learned.defense is baseline.defense
    assert learned.absence_diagnostics["mean_missing_n"] == {"own": 3.0, "opponent": 3.0}
    assert learned.absence_diagnostics["training_matches_with_list"] == len(rows)
    assert learned.absence_diagnostics["direction_zeroed"] == {"own": False, "opponent": False}
    coefficients = learned.absence_diagnostics["log_change_per_player"]
    assert coefficients["own"] < 0 < coefficients["opponent"]

    at = CUTOFF - pd.Timedelta(hours=2)
    centered = dict(FIXTURE, home_absence=_listed(3, at), away_absence=_listed(3, at))
    unlisted = dict(FIXTURE, home_absence={"listed": False, "missing_n": 0})
    for fixture in (FIXTURE, centered, unlisted, dict(centered, away_absence=None)):
        assert _json(learned.predict(fixture)) == _json(legacy_prediction)
    assert learned.absence_impact(unlisted)["reason"] == "没查到名单，未调整"

    one_extra = dict(centered, home_absence={**_listed(4, at), "captured_utc": at})
    prediction = learned.predict(one_extra)
    assert prediction["expected_home_goals"] < legacy_prediction["expected_home_goals"]
    assert prediction["expected_away_goals"] > legacy_prediction["expected_away_goals"]
    impact = learned.absence_impact(one_extra, baseline=legacy_prediction, candidate=prediction)
    assert impact["home"]["missing_n"] == 4
    assert impact["home"]["captured_utc"] == at.isoformat()
    assert impact["home"]["expected_goals_delta"] < 0 < impact["away"]["expected_goals_delta"]

    zero = dict(centered, home_absence=_listed(0, at))
    assert learned.predict(zero)["expected_home_goals"] > legacy_prediction["expected_home_goals"]
    ten = dict(centered, home_absence=_listed(10, at))
    excess = dict(centered, home_absence=_listed(14, at))
    assert _json(learned.predict(excess)) == _json(learned.predict(ten))
    assert learned.absence_impact(excess)["home"]["missing_n"] == 14
    assert learned.absence_impact(excess)["home"]["effective_missing_n"] == 10


def test_direction_restrictions_refit_wrong_sign_to_zero():
    rows = _training(own_direction=1, opponent_direction=-1)
    baseline, variants = model.fit_pair(rows, CUTOFF, model.Parameters(), absence_alphas=(0.1,))
    candidate = variants[0.1]
    assert candidate.absence_diagnostics["direction_zeroed"] == {"own": True, "opponent": True}
    assert candidate.absence_diagnostics["log_change_per_player"] == {"own": 0.0, "opponent": 0.0}
    fixture = dict(FIXTURE, home_absence=_listed(7, CUTOFF))
    assert _json(candidate.predict(fixture)) == _json(baseline.predict(fixture))


def test_one_extra_absence_matches_manual_poisson_rate_adjustment():
    fitted = model.fit(_training(), CUTOFF, model.Parameters(absence_alpha=0.1))
    # Fix both baseline scoring rates at 1.5 and remove shape corrections so
    # that the adjusted 10×10 score distribution can be calculated directly.
    simple = replace(
        fitted,
        attack=np.zeros(2),
        defense=np.zeros(2),
        log_league_rates=np.array([log(1.5)]),
        home_advantage=np.zeros(1),
        match_factors=replace(fitted.match_factors, coefficients=np.zeros(5)),
        dispersion=1.0,
        rho=0.0,
    )
    fixture = dict(FIXTURE, home_absence=_listed(4, CUTOFF), away_absence=_listed(3, CUTOFF))
    slopes = simple.absence_diagnostics["log_change_per_player"]
    home_rate = 1.5 * exp(slopes["own"])
    away_rate = 1.5 * exp(slopes["opponent"])
    home_mass = [home_rate**goals / factorial(goals) for goals in range(10)]
    away_mass = [away_rate**goals / factorial(goals) for goals in range(10)]
    expected = np.outer(home_mass, away_mass)
    np.testing.assert_allclose(simple.predict_score_matrix(fixture), expected / expected.sum())


def test_absence_training_excludes_evidence_at_or_after_cutoff():
    rows = _training()
    early = rows[0].copy()
    late = rows[0].copy()
    for side, at in (("home", CUTOFF), ("away", CUTOFF + pd.Timedelta(days=1))):
        early.pop(f"{side}_absence")
        late[f"{side}_absence"] = _listed(10, at)
    prepared = model.prepare([late, *rows[1:]], CUTOFF)
    assert np.isnan(prepared.absence_context[[0, len(rows)]]).all()
    params = model.Parameters(absence_alpha=0.01)
    loaded = model.fit(prepared, CUTOFF, params)
    cropped = model.fit([early, *rows[1:]], CUTOFF, params)
    assert loaded.absence_diagnostics == cropped.absence_diagnostics
    assert loaded.absence_diagnostics["training_matches_with_list"] == len(rows) - 1
    fixture = dict(FIXTURE, home_absence=_listed(8, CUTOFF))
    assert _json(loaded.predict(fixture)) == _json(cropped.predict(fixture))


def test_absence_parameters_preserve_legacy_serialization():
    baseline = model.Parameters().as_dict()
    assert baseline == {
        "half_life_days": 365,
        "mix": 0.5,
        "shrink": 0.3,
        "season_discount": 1.0,
        "coach_discount": 1.0,
    }
    assert model.Parameters(absence_alpha=0.01).as_dict() == {**baseline, "absence_alpha": 0.01}
    for invalid in (0.0, 0.5, "0.01", True):
        with pytest.raises(ValueError, match="进球定价参数无效"):
            model.Parameters(absence_alpha=invalid)
