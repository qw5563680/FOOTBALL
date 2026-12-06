from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest

from zucai.predict.goal_pricing.t164_selection import (
    FRESH_START,
    HOLDOUT_START,
    SELECTION_START,
    canonical_sections,
    choose_candidate,
    tune_trials,
)


@dataclass(frozen=True)
class Trial:
    variant: str
    shrinkage: int
    opponent_adjusted: bool
    motivation: int
    form_mode: str
    personnel_mode: str
    regularization: float


def test_fixed_sections_do_not_reuse_selection_rows():
    def row(key, clock):
        return dict(match_id=key, kickoff_utc=clock)

    rows = [
        row("before", SELECTION_START - timedelta(seconds=1)),
        row("select", SELECTION_START),
        row("holdout", HOLDOUT_START),
        row("fresh", FRESH_START),
    ]
    end = datetime(2026, 12, 6, tzinfo=UTC)
    assert {
        key: [item["match_id"] for item in values]
        for key, values in canonical_sections(rows, end).items()
    } == {"selection": ["select"], "holdout": ["holdout"], "fresh": ["fresh"]}


def test_selected_trials_visit_every_declared_axis_and_reuse_exact_trials():
    seen = set()

    def score(candidates):
        for candidate in candidates:
            assert candidate not in seen
            seen.add(candidate)
        return [
            3.0
            + 0.01 * abs(candidate.shrinkage - 6)
            + 0.01 * (candidate.form_mode != "both")
            + 0.01 * (candidate.regularization != 3)
            - 0.02 * (candidate.variant == "t164-b")
            for candidate in candidates
        ]

    chosen, losses, rounds = tune_trials(Trial, score)
    assert {trial.form_mode for trial in seen} == {"goals", "earned", "both"}
    assert {trial.personnel_mode for trial in seen} == {"count", "weighted", "lineup"}
    assert {trial.regularization for trial in seen} == {1, 3, 10}
    assert {trial.motivation for trial in seen} == set(range(4))
    assert {trial.opponent_adjusted for trial in seen} == {True, False}
    assert {trial.shrinkage for trial in seen} == {3, 6, 10}
    assert len(rounds) > 1 and set(chosen) == {"t164-a", "t164-b"}
    assert choose_candidate(chosen, losses) == "t164-b"
    assert all(t.motivation == 0 and not t.opponent_adjusted for t in chosen.values())
    assert all(t.personnel_mode == "count" and t.regularization == 3 for t in chosen.values())


def test_coordinate_must_supply_the_whole_batch_and_finite_losses():
    for invalid in ([], [float("nan")] * 2):
        with pytest.raises(ValueError, match="有限"):
            tune_trials(Trial, lambda _, values=invalid: values)
