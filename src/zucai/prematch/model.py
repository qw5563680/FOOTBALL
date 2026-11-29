"""Learn how pre-match facts tilt the project's own Dixon–Coles score matrix."""

from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize
from scipy.special import logsumexp

from zucai.predict.derive import had
from zucai.prematch.schema import SCOPE_VERSION, sha


@dataclass
class Adjustment:
    names: list
    center: np.ndarray
    scale: np.ndarray
    weights: np.ndarray
    training_ids: list

    def design(self, pair):
        return (
            np.array(
                [
                    [row.get(k, avg) for k, avg in zip(self.names, self.center, strict=True)]
                    for row in pair
                ]
            )
            - self.center
        ) / self.scale

    def forecast(self, base_grid, pair):
        used = sorted(set(self.names) & (set(pair[0]) | set(pair[1])))
        if not used:
            return None
        terms = self.design(pair) * self.weights
        log_rate_changes = terms.sum(axis=1)
        log_grid = _log_grid(base_grid)
        h, a = np.indices(log_grid.shape)
        adjusted = log_grid + h * log_rate_changes[0] + a * log_rate_changes[1]
        grid = np.exp(adjusted - logsumexp(adjusted))
        probabilities = had(grid)
        outcome = max(probabilities, key=probabilities.get)
        matching = {"h": h > a, "d": h == a, "a": h < a}[outcome]
        score = [
            int(i) for i in np.unravel_index(np.argmax(np.where(matching, grid, -1)), grid.shape)
        ]
        return {
            "probabilities": probabilities,
            "outcome": outcome,
            "score": score,
            "score_matrix": grid.tolist(),
            "used_features": used,
            "feature_contributions": {
                side: {
                    k: {"value": pair[i][k], "log_rate_term": float(terms[i, j])}
                    for j, k in enumerate(self.names)
                    if k in pair[i]
                }
                for i, side in enumerate(("home", "away"))
            },
            "untrained_features": sorted((set(pair[0]) | set(pair[1])) - set(self.names)),
            "log_rate_adjustments": log_rate_changes.tolist(),
        }

    def document(self):
        return dict(
            features=self.names,
            means=self.center.tolist(),
            scales=self.scale.tolist(),
            coefficients=self.weights.tolist(),
            training_ids=self.training_ids,
            penalty="0.5 * L2 squared on standardized coefficients",
        )


def _log_grid(grid):
    grid = np.asarray(grid, dtype=float)
    had(grid)  # the project's probability-grid validation, also rejects NaN and negative mass
    with np.errstate(divide="ignore"):
        return np.log(grid)


def fit(rows):
    """Fit on unique already-settled fixtures. Missing values use training means, never raw zero."""
    if len(rows) < 2:
        return None
    ids = [r["match_id"] for r in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("训练比赛重复")
    names = sorted({k for r in rows for team in r["pair"] for k in team})
    if not names:
        return None
    raw = np.array([[[team.get(k, np.nan) for k in names] for team in r["pair"]] for r in rows])
    mean = np.nanmean(raw, axis=(0, 1))
    std = np.nanstd(raw, axis=(0, 1))
    keep = (np.any(np.isfinite(raw), axis=1).sum(axis=0) >= 2) & (std > 1e-8)
    if not keep.any():
        return None
    center, scale = mean[keep], std[keep]
    x = np.nan_to_num((raw[:, :, keep] - center) / scale)
    log_grids = np.stack([_log_grid(r["grid"]) for r in rows])
    h, a = np.indices(log_grids.shape[1:])
    goals = np.array([r["goals"] for r in rows])
    if (
        not np.issubdtype(goals.dtype, np.integer)
        or goals.min() < 0
        or (goals >= log_grids.shape[1]).any()
        or not np.isfinite(log_grids[np.arange(len(rows)), goals[:, 0], goals[:, 1]]).all()
    ):
        raise ValueError("训练标签超出比分分布范围")

    def objective(beta):
        changes = x @ beta
        logps = log_grids + h * changes[:, 0, None, None] + a * changes[:, 1, None, None]
        norm = logsumexp(logps, axis=(1, 2))
        ps = np.exp(logps - norm[:, None, None])
        loss = (norm - logps[np.arange(len(rows)), goals[:, 0], goals[:, 1]]).mean()
        means = np.column_stack(((ps * h).sum(axis=(1, 2)), (ps * a).sum(axis=(1, 2))))
        grad = np.einsum("nm,nmp->p", means - goals, x) / len(rows) + beta
        return loss + 0.5 * beta @ beta, grad

    result = minimize(objective, np.zeros(len(center)), jac=True, method="L-BFGS-B")
    if not result.success or not np.isfinite(result.x).all():
        raise ValueError("赛前特征拟合未收敛")
    return Adjustment(
        [k for k, ok in zip(names, keep, strict=True) if ok], center, scale, result.x, ids
    )


def model_version(base_sha, adjustment):
    return sha(
        {
            "method": "dixon-coles-prematch-facts-v1",
            "scope_version": SCOPE_VERSION,
            "base_sha256": base_sha,
            "adjustment": adjustment.document(),
        }
    )


def time_holdout(rows):
    """A fixed last-third diagnostic; purge labels unavailable at the split."""
    from zucai.sources.apif_stats import instant

    rows = sorted(rows, key=lambda r: (instant(r["at"]), r["match_id"]))
    if len(rows) < 3:
        return {"status": "insufficient_history", "paired_matches": 0}
    split = instant(rows[len(rows) * 2 // 3]["at"])
    earlier = [r for r in rows if instant(r["available_utc"]) < split]
    trained = fit(earlier)
    later = [r for r in rows if instant(r["at"]) >= split]
    output = dict(
        split_utc=split.isoformat(),
        training_n=len(earlier),
        eligible_n=len(later),
        paired_matches=0,
        validation="chronological_holdout_not_promotion",
    )
    if trained is None:
        return dict(output, status="no_supported_training_features")
    scores = {"base_team": [], "team_with_facts": [], "uniform": []}
    ids = []
    for row in later:
        adjusted = trained.forecast(row["grid"], row["pair"])
        if not adjusted:
            continue
        ids.append(row["match_id"])
        h, a = row["goals"]
        actual = "h" if h > a else "a" if a > h else "d"
        comparisons = {
            "base_team": had(row["grid"]),
            "team_with_facts": adjusted["probabilities"],
            "uniform": dict.fromkeys("hda", 1 / 3),
        }
        for name, probs in comparisons.items():
            scores[name].append(
                (
                    -np.log(max(probs[actual], 1e-15)),
                    sum((v - (k == actual)) ** 2 for k, v in probs.items()),
                )
            )
    metrics = {
        name: {
            "log_loss": float(np.mean(values, axis=0)[0]),
            "brier": float(np.mean(values, axis=0)[1]),
        }
        for name, values in scores.items()
        if values
    }
    return dict(
        output, status="scored" if ids else "no_paired_predictions", paired_ids=ids, metrics=metrics
    ) | {"paired_matches": len(ids)}
