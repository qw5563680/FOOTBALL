import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from zucai.predict.goal_pricing import t157_model
from zucai.predict.goal_pricing.absence_replay import BASELINE
from zucai.predict.goal_pricing.model import _AbsenceFit, fit


def _row(index, start=None):
    kickoff = (start or datetime(2025, 8, 1, tzinfo=UTC)) + timedelta(days=3 * index)
    return {
        "match_id": f"apif:{index + 100}",
        "league": "英超",
        "home_id": index % 4 + 1,
        "away_id": (index + 1) % 4 + 1,
        "kickoff_utc": kickoff,
        "available_utc": kickoff + timedelta(hours=3),
        "home_goals": 1 + index % 3,
        "away_goals": index % 2,
        "ht_home_goals": index % 2,
        "ht_away_goals": 0,
    }


def test_t157_a_fits_nonnegative_windows_and_bounded_full_reference():
    rng = np.random.default_rng(157)
    features = rng.normal(size=(300, t157_model._FORM_COLUMNS + 4))
    strength = rng.normal(size=len(features))
    shortage = rng.choice([0, 0.3, 0.75], len(features))
    actual = rng.poisson(np.exp(0.1 + strength * (0.3 + shortage) + 0.2 * features[:, 0]))
    candidate = t157_model._fit_correction(
        features,
        actual,
        np.ones_like(strength),
        np.zeros_like(strength),
        strength,
        shortage,
        variant="t157-a",
        league=True,
    )
    assert (candidate.slopes[: t157_model._FORM_COLUMNS] >= 0).all()
    assert 0 <= candidate.reference <= sum(candidate.slopes[: t157_model._RATIO_COLUMNS])
    assert candidate.shortage_bonus > 0
    unrestricted = t157_model._fit_correction(
        np.zeros_like(features),
        actual,
        np.ones_like(strength),
        np.zeros_like(strength),
        strength,
        shortage,
        variant="t157-a",
        league=False,
    )
    assert unrestricted.reference > 0
    assert np.count_nonzero(unrestricted.slopes) == 0


def test_t157_b_offset_is_exact_t148_family_rate(monkeypatch):
    rows = [_row(i) for i in range(24)]
    fixture = _row(25)
    cutoff = fixture["kickoff_utc"] - timedelta(hours=5)
    fixture["home_absence"] = {
        "listed": True,
        "missing_n": 3,
        "available_utc": cutoff - timedelta(hours=1),
    }
    base = replace(
        fit(rows, cutoff, BASELINE),
        absence_factors=_AbsenceFit(np.array([1.0, 1.0]), np.array([-0.1, 0.2]), np.zeros(2), 1),
    )
    model = t157_model.CandidateFold(rows, base, cutoff, None, None)
    trial = t157_model.Trial("t157-b", 3, False, 0)
    zero = t157_model._Fit(np.zeros(t157_model._FORM_COLUMNS + 4), 0.0, 0.0, 0.0)
    monkeypatch.setattr(model, "fit", lambda _: {True: zero})
    (prediction,) = model.predict(trial, [fixture])
    assert prediction["t157_fit"]["baseline_offset_coefficient"] == 1
    for key, expected in base.predict(fixture).items():
        assert prediction[key] == expected


@pytest.mark.parametrize("variant", t157_model.VARIANTS)
def test_t157_candidate_uses_no_own_or_future_outcome(variant):
    past = [_row(i) for i in range(24)]
    target, future = _row(25), _row(26)
    cutoff = target["kickoff_utc"] - timedelta(hours=6)
    base = fit(past, cutoff, BASELINE)
    full = t157_model.CandidateFold([*past, target, future], base, cutoff, None, None)
    cropped = t157_model.CandidateFold(past, base, cutoff, None, None)
    trial = t157_model.Trial(variant, 6, True, 0)
    tampered = dict(target, home_goals=9, away_goals=9, ht_home_goals=9, ht_away_goals=9)

    def frozen(model, row):
        return json.dumps(model.predict(trial, [row]), sort_keys=True, allow_nan=False).encode()

    assert frozen(full, target) == frozen(cropped, tampered)
    assert len(full.rows) == len(past)
    targets = [target]
    (prediction,) = full.predict(trial, targets)
    assert full.score_probabilities(trial, targets) == [prediction["probabilities"]["crs"]]
    assert full.probabilities(trial, targets) == [prediction["probabilities"]]
    assert sum(np.ravel(prediction["score_matrix"])) == pytest.approx(1.0)
