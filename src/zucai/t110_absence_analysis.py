"""The fixed T110 probability adjustment, paired scoring and placebo comparison."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, timedelta

import numpy as np

BETA_GRID = tuple(i / 100 for i in range(11))
LOG_LOSS_FLOOR = 1e-15
SEED = 3301
BOOTSTRAP_REPLICATES = 2000
PLACEBO_REPLICATES = 200
PLACEBO_MINIMUM_WINS = 190


def _tilt(probabilities, beta, differences):
    margin = beta * differences
    weights = np.stack((np.exp(margin), np.ones_like(margin), np.exp(-margin)), axis=-1)
    weighted = probabilities * weights
    return weighted / weighted.sum(axis=-1, keepdims=True)


def adjust(probabilities, beta, d):
    """Apply the score-cell factors to H/D/A totals, preserving no-op vectors exactly."""
    if beta == 0 or d == 0:
        return probabilities
    clipped = np.clip(float(d), -5, 5)
    return tuple(float(p) for p in _tilt(np.asarray(probabilities, dtype=float), beta, clipped))


@dataclass(frozen=True)
class _Rows:
    records: list
    probabilities: np.ndarray
    actual: np.ndarray
    d: np.ndarray
    baseline: np.ndarray

    @classmethod
    def build(cls, rows):
        records = sorted(rows, key=lambda row: (row["kickoff_utc"], row["match_id"]))
        probabilities = np.asarray([row["probabilities"] for row in records], dtype=float)
        if (
            not records
            or probabilities.shape != (len(records), 3)
            or not np.isfinite(probabilities).all()
            or (probabilities < 0).any()
            or not np.allclose(probabilities.sum(axis=1), 1, rtol=0, atol=1e-8)
            or any(
                type(row["actual"]) is not int or row["actual"] not in (0, 1, 2) for row in records
            )
        ):
            raise ValueError("T110 逐场评分需要非空、有效的实际类别和主平客概率")
        actual = np.asarray([row["actual"] for row in records])
        d = np.clip([row["d"] for row in records], -5, 5)
        baseline = -np.log(
            np.maximum(probabilities[np.arange(len(records)), actual], LOG_LOSS_FLOOR)
        )
        return cls(records, probabilities, actual, d, baseline)

    def losses(self, beta, differences):
        if beta == 0:
            return self.baseline
        affected = differences != 0
        probabilities = _tilt(self.probabilities[affected], beta, differences[affected])
        candidates = probabilities[np.arange(len(probabilities)), self.actual[affected]]
        losses = self.baseline.copy()
        losses[affected] = -np.log(np.maximum(candidates, LOG_LOSS_FLOOR))
        return losses

    def groups(self):
        groups = defaultdict(list)
        for i, row in enumerate(self.records):
            groups[row["league"], row["season"]].append(i)
        return [groups[key] for key in sorted(groups)]


def _best_beta(data, differences):
    return min((float(data.losses(beta, differences).mean()), beta) for beta in BETA_GRID)[1]


def select_beta(rows):
    """Select by minimum full-precision selection loss, then smallest beta."""
    data = _Rows.build(rows)
    return _best_beta(data, data.d)


def _summary(data, candidate):
    return {
        "n": len(candidate),
        "delta": float((candidate - data.baseline).mean()),
        "baseline_log_loss": float(data.baseline.mean()),
        "candidate_log_loss": float(candidate.mean()),
    }


def summarize(rows, beta):
    if not rows:
        return {"n": 0, "delta": None, "baseline_log_loss": None, "candidate_log_loss": None}
    data = _Rows.build(rows)
    return _summary(data, data.losses(beta, data.d))


def bootstrap_interval(rows, deltas):
    """Draw UTC Monday-start weeks, weighting every resample by its match count."""
    blocks = defaultdict(list)
    for row, delta in zip(rows, deltas, strict=True):
        day = row["kickoff_utc"].astimezone(UTC).date()
        monday = day - timedelta(days=day.weekday())
        blocks[monday].append(delta)
    if len(blocks) < 2:
        return None, len(blocks)
    groups = [blocks[key] for key in sorted(blocks)]
    counts = np.asarray([len(group) for group in groups])
    sums = np.asarray([np.sum(group) for group in groups])
    draws = np.random.default_rng(SEED).integers(
        0, len(groups), size=(BOOTSTRAP_REPLICATES, len(groups))
    )
    estimates = sums[draws].sum(axis=1) / counts[draws].sum(axis=1)
    return np.quantile(estimates, [0.025, 0.975]).tolist(), len(blocks)


def _shuffled(differences, groups, rng):
    result = differences.copy()
    for indexes in groups:
        result[indexes] = rng.permutation(differences[indexes])
    return result


def evaluate_holdout(selection, holdout, beta):
    """Score one fixed beta, apply the weekly interval and refit the shuffled placebo grid."""
    selected, evaluated = _Rows.build(selection), _Rows.build(holdout)
    candidate = evaluated.losses(beta, evaluated.d)
    result = _summary(evaluated, candidate)
    ci, weeks = bootstrap_interval(evaluated.records, candidate - evaluated.baseline)

    rng = np.random.default_rng(SEED)
    groups_selection, groups_holdout = selected.groups(), evaluated.groups()
    placebo = []
    for _ in range(PLACEBO_REPLICATES):
        training_d = _shuffled(selected.d, groups_selection, rng)
        testing_d = _shuffled(evaluated.d, groups_holdout, rng)
        shuffled_beta = _best_beta(selected, training_d)
        losses = evaluated.losses(shuffled_beta, testing_d)
        placebo.append(float((losses - evaluated.baseline).mean()))
    wins = sum(result["delta"] < value for value in placebo)
    quantiles = np.quantile(placebo, [0.025, 0.5, 0.975]).tolist()
    result.update(
        ci=ci,
        ci_weeks=weeks,
        placebo_wins=wins,
        placebo_n=PLACEBO_REPLICATES,
        placebo_quantiles=dict(zip(("p025", "median", "p975"), quantiles, strict=True)),
        gates={
            "nonzero_beta": beta > 0,
            "ci_upper_negative": ci is not None and ci[1] < 0,
            "placebo_pass": wins >= PLACEBO_MINIMUM_WINS,
        },
    )
    return result


def group_summaries(rows, beta):
    """Describe the holdout in league and absolute clipped-difference groups."""
    by_league, by_abs_d = defaultdict(list), defaultdict(list)
    for row in rows:
        by_league[row["league"]].append(row)
        by_abs_d[abs(max(-5, min(5, row["d"])))].append(row)
    return {
        "league": {key: summarize(by_league[key], beta) for key in sorted(by_league)},
        "abs_d": {str(key): summarize(by_abs_d[key], beta) for key in sorted(by_abs_d)},
    }
