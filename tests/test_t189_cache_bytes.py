"""Exercise full-profile earned goals with varying batch shapes and replay histories."""

import numpy as np

from zucai.predict.goal_pricing import model

FULL = model.FULL_METRIC_PROFILE


def test_earned_goals_do_not_depend_on_batch_length_or_position():
    rng = np.random.default_rng(189)
    names = model.earned_feature_names(extended=True, metric_profile=FULL)
    n = len(names)
    fitted = model._Regression(rng.normal(size=n), rng.uniform(1, 3, n), rng.normal(size=n + 1))
    failures = {}
    for tier in model.STAT_TIERS:
        earned = model.EarnedGoals({tier: fitted}, {}, extended=True, metric_profile=FULL)
        # A single observed side per fixture makes the matrix length exactly the batch size.
        rows = [
            dict(stat_tier=tier, home_stats=dict(zip(names, values, strict=True)))
            for values in rng.normal(size=(64, n))
        ]
        sentinel = rows[0]
        single = earned.targets([sentinel], require_technical=True)[0, 0]
        assert np.isfinite(single)
        for length in range(1, 65):
            batch = rows[:length]
            positions = {0, length // 2, *range(max(0, length - 3), length)}
            for i in positions:
                batch[i] = sentinel
            values = earned.targets(batch, require_technical=True)
            if any(values[i, 0].tobytes() != single.tobytes() for i in positions):
                failures.setdefault(tier, []).append(length)
    assert not failures, f"Batch lengths changing the same side: {failures}"
