"""T142 coordinate order and the boundary between selection and holdout."""

import pytest

from zucai.predict.goal_pricing.model import Parameters
from zucai.predict.goal_pricing.selection import select_parameters


def test_selection_runs_prescribed_27_candidates_and_prefers_start_within_tolerance():
    batches = []
    start = Parameters()

    def scores(candidates):
        batches.append(candidates)
        return [1 - 0.0004 * (candidate.half_life_days == 180) for candidate in candidates]

    selected, trials = select_parameters(scores)
    assert selected == start
    assert list(map(len, batches)) == [6, 4, 3, 4, 4, 6]
    assert [row["coordinate"] for row in trials] == [
        name
        for name, count in (
            ("half_life_days", 6),
            ("mix", 4),
            ("shrink", 3),
            ("season_discount", 4),
            ("coach_discount", 4),
            ("half_life_days", 6),
        )
        for _ in range(count)
    ]
    assert len(trials) == 27
    assert (selected, trials) == select_parameters(
        lambda candidates: [1 - 0.0004 * (item.half_life_days == 180) for item in candidates]
    )


def test_selection_refuses_missing_or_nonfinite_loss():
    with pytest.raises(ValueError, match="选参"):
        select_parameters(lambda candidates: [float("nan")] * len(candidates))
