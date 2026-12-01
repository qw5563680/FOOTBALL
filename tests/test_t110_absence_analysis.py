"""Synthetic checks for the preregistered T110 arithmetic and simulations."""

from datetime import datetime
from math import exp, log

import numpy as np
import pytest

from zucai import t110_absence_analysis as analysis


def _row(
    match_id,
    *,
    kickoff="2025-08-01T12:00:00+00:00",
    league="英超",
    season=2025,
    actual=0,
    probabilities=(0.45, 0.30, 0.25),
    d=1,
):
    return {
        "match_id": match_id,
        "kickoff_utc": datetime.fromisoformat(kickoff),
        "league": league,
        "season": season,
        "actual": actual,
        "probabilities": probabilities,
        "d": d,
    }


@pytest.mark.parametrize(("beta", "d"), [(0.0, 5), (0.08, 0)])
def test_no_adjustment_preserves_original_probability_vector(beta, d):
    probabilities = [0.41, 0.29, 0.3]
    assert analysis.adjust(probabilities, beta, d) is probabilities


def test_clipped_probabilities_match_cellwise_score_matrix():
    # Rows are home goals and columns are away goals.
    matrix = np.array([[0.07, 0.08, 0.06], [0.10, 0.08, 0.11], [0.19, 0.12, 0.19]], dtype=float)
    home = np.tril_indices_from(matrix, -1)
    away = np.triu_indices_from(matrix, 1)

    def hda(grid):
        return grid[home].sum(), np.trace(grid), grid[away].sum()

    candidate = matrix.copy()
    candidate[home] *= exp(0.04 * 5)
    candidate[away] *= exp(-0.04 * 5)
    candidate /= candidate.sum()
    assert analysis.adjust(hda(matrix), 0.04, 9) == pytest.approx(hda(candidate), abs=1e-12)


def test_beta_grid_uses_prefixed_smallest_exact_tie():
    assert analysis.select_beta([_row("m", d=0)]) == 0.0
    assert analysis.select_beta([_row("m", d=1)]) == 0.10
    assert analysis.select_beta([_row("m", d=-1)]) == 0.0


def test_utc_weeks_are_shared_across_leagues_and_weighted_by_match_count():
    rows = [
        _row("a", kickoff="2025-08-03T17:00:00+00:00"),
        _row("b", kickoff="2025-08-04T00:30:00+01:00", league="西甲"),
        _row("c", kickoff="2025-08-04T00:00:00+00:00"),
    ]
    ci, weeks = analysis.bootstrap_interval(rows, [0.0, 2.0, -1.0])
    assert weeks == 2
    assert ci == pytest.approx([-1.0, 1.0], abs=1e-12)
    assert analysis.bootstrap_interval(rows[:2], [0.0, 2.0]) == (None, 1)


def test_placebo_ties_are_excluded_and_gate_is_not_passed():
    selection = [_row("train", season=2024, d=0)]
    heldout = [
        _row("a", d=0),
        _row("b", kickoff="2025-08-04T01:00:00+00:00", d=0),
    ]
    result = analysis.evaluate_holdout(selection, heldout, 0.0)
    assert result["delta"] == 0.0
    assert result["ci"] == [0.0, 0.0]
    assert result["placebo_wins"] == 0
    assert result["placebo_n"] == 200
    assert result["placebo_quantiles"] == {"p025": 0.0, "median": 0.0, "p975": 0.0}
    assert result["gates"] == {
        "nonzero_beta": False,
        "ci_upper_negative": False,
        "placebo_pass": False,
    }


def test_shuffling_is_reproducible_despite_input_order():
    selection = [
        _row("c", season=2024, d=2, actual=0),
        _row("b", season=2024, d=-1, actual=2),
        _row("a", season=2024, d=0, actual=1),
        _row("d", season=2024, d=3, actual=0, league="西甲"),
    ]
    heldout = [
        _row("a5", d=-1, actual=2),
        _row("b5", kickoff="2025-08-04T00:00:00+00:00", d=1, actual=0),
        _row("c5", kickoff="2025-08-08T00:00:00+00:00", d=5, actual=0),
    ]
    beta = analysis.select_beta(selection)
    result = analysis.evaluate_holdout(selection, heldout, beta)
    assert result == analysis.evaluate_holdout(selection[::-1], heldout[::-1], beta)
    assert result["ci"][1] < 0
    assert 0 < result["placebo_wins"] < result["placebo_n"]


def test_matching_model_log_loss_uses_preregistered_floor_and_groups():
    rows = [_row("one", probabilities=(0.0, 0.25, 0.75), d=-9)]
    summary = analysis.summarize(rows, 0.10)
    assert summary["n"] == 1
    assert summary["baseline_log_loss"] == pytest.approx(-log(1e-15))
    assert summary["candidate_log_loss"] == summary["baseline_log_loss"]
    assert analysis.group_summaries(rows, 0.10) == {
        "league": {"英超": summary},
        "abs_d": {"5": summary},
    }
