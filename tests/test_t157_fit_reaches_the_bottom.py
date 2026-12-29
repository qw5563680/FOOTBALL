"""A's correction must not depend on where the optimizer happens to stop."""

import numpy as np
import pytest
from scipy.optimize import minimize

from zucai.predict.goal_pricing import t157_model


def _sample(seed, rows=1500, windows=16):
    rng = np.random.default_rng(seed)
    common = rng.normal(size=(rows, 1))
    ratios = 0.12 * (0.95 * common + 0.31 * rng.normal(size=(rows, windows)))
    counts = 0.12 * (0.9 * common + 0.44 * rng.normal(size=(rows, windows)))
    other = rng.normal(size=(rows, 5))
    personnel = abs(rng.normal(size=(rows, 2))) * 0.1
    strength = 0.25 * (0.8 * common[:, 0] + 0.6 * rng.normal(size=rows))
    shortage = rng.uniform(0, 1, rows)
    offset = np.log(1.35) + rng.normal(0, 0.25, rows)
    truth = rng.poisson(np.exp(offset + 0.5 * ratios.mean(axis=1) + 0.35 * strength)).astype(float)
    weights = rng.uniform(0.2, 1, rows)
    # The real window ratios vary far less than the other columns.
    features = np.c_[np.c_[ratios, counts] / 6, other, personnel]
    return features, truth, weights, offset, strength, shortage


def _changes(sample, variant="t157-a"):
    layout = dict(ratio_columns=16, form_columns=32, positive_tail=2)
    fit = t157_model._fit_correction(*sample, variant=variant, league=True, **layout)
    features, _, _, _, strength, shortage = sample
    return fit.changes(features, strength, shortage)


@pytest.mark.parametrize("seed", [4, 25, 59])
def test_the_fit_does_not_stop_on_a_flat_stretch(seed, monkeypatch):
    sample = _sample(seed)
    fitted = _changes(sample)

    def to_the_end(objective, start, options=None, **kwargs):
        options = {"maxiter": 20_000, "maxfun": 60_000, "ftol": 1e-16, "gtol": 1e-11}
        result = minimize(objective, start, options=options, **kwargs)
        for _ in range(4):
            result = minimize(objective, result.x, options=options, **kwargs)
        result.success = True
        return result

    monkeypatch.setattr(t157_model, "minimize", to_the_end)
    assert abs(fitted - _changes(sample)).max() < 0.001


def test_a_second_descent_that_cannot_move_keeps_the_first(monkeypatch):
    calls = []

    def stuck(objective, start, **kwargs):
        calls.append(start)
        result = minimize(objective, start, **kwargs)
        if len(calls) > 1:
            result.success, result.fun = False, np.nan
        return result

    expected = _changes(_sample(1), "t157-b")
    monkeypatch.setattr(t157_model, "minimize", stuck)
    np.testing.assert_allclose(_changes(_sample(1), "t157-b"), expected, atol=1e-5)
    assert len(calls) == 2


def test_a_failed_first_descent_is_an_error(monkeypatch):
    def failed(objective, start, **kwargs):
        result = minimize(objective, start, **kwargs)
        result.success = False
        return result

    monkeypatch.setattr(t157_model, "minimize", failed)
    with pytest.raises(ValueError, match="拟合失败"):
        _changes(_sample(1))
