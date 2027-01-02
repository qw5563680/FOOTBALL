"""The fit takes over the features it is given instead of copying them. Not one bit may move."""

from dataclasses import astuple, replace

import numpy as np
import pytest

from test_injuries_storage import injury_database as injury_database
from test_t212_cache_order import BASELINE, FIRST, TRIALS, _worker
from test_t212_cache_order import archive as archive
from zucai.predict.goal_pricing.t157_model import _fit_correction, _mean_squares
from zucai.predict.goal_pricing.t164_model import _rows_of


def _table(columns, rows=3000):
    rng = np.random.default_rng(columns)
    return rng.normal(size=(rows, columns)) * rng.uniform(0, 3, columns), rng


@pytest.mark.parametrize("columns", [1, 2, 7, 8, 9, 16, 17, 30])
def test_squares_add_up_like_those_of_the_whole_table(columns):
    table, rng = _table(columns)
    weights = rng.random(len(table))
    whole = np.average(table**2, axis=0, weights=weights)
    assert _mean_squares(table, weights).tobytes() == whole.tobytes()


def test_the_picked_rows_of_all_parts_stand_side_by_side():
    parts, pick = [_table(columns, 50)[0] for columns in (3, 1, 4)], np.arange(50) % 3 == 1
    assert _rows_of(parts, pick).tobytes() == np.column_stack(parts)[pick].tobytes()


def test_only_spent_features_lend_their_memory_and_the_fit_is_the_same():
    table, rng = _table(12)
    rows = len(table)
    others = (
        rng.poisson(1.4, rows).astype(float),
        rng.random(rows),
        rng.normal(0.3, 0.2, rows),
        rng.normal(size=rows),
        rng.random(rows),
    )
    layout = dict(variant="t157-a", league=True, ratio_columns=4, form_columns=8, positive_tail=2)
    given = table.copy()
    kept = _fit_correction(table, *others, **layout)
    assert table.tobytes() == given.tobytes()
    spent = _fit_correction(table, *others, **layout, spent=True)
    assert table.tobytes() != given.tobytes()
    for found, expected in zip(astuple(spent), astuple(kept), strict=True):
        assert np.asarray(found).tobytes() == np.asarray(expected).tobytes()


def test_the_draws_learn_from_rates_of_the_features_as_they_were(archive):
    fold = _worker(archive)._new_fold(FIRST, BASELINE).fold
    trial = replace(TRIALS[0], widen=True, draws=False)
    fitted = fold.fit(trial)
    form, shortages, leagues, references = fold._training_form(trial)
    context = fold._training_context(trial.motivation, references)
    features = np.column_stack((form, context, fold._training_personnel(trial)))
    _, strength, rates, *_ = fold._training_baseline()
    for domestic, part in fitted.items():
        changes = part.changes(features, strength, shortages)
        rates = rates + np.where(leagues == domestic, changes, 0.0)
    assert np.any(features) and np.allclose(fold._training_rates[trial].ravel(), rates, atol=1e-12)
