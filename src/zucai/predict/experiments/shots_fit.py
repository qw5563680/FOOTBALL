"""Offline Dixon–Coles fit with a fractional Poisson training target."""

from math import log

import numpy as np
from penaltyblog.models import DixonColesGoalModel, dixon_coles_weights
from scipy.special import gammaln

from zucai.predict.base import availability_sources, model_sources, utc
from zucai.predict.dixon_coles import DixonColes, InsufficientHistory
from zucai.predict.placeholder_overlaps import screen_training_overlaps
from zucai.predict.pooled import fitting_history
from zucai.predict.pooled_fit import complete_gradient

TARGET_WEIGHT = 0.5


def fractional_targets(history, shots, *, as_of, policy, target_weight=TARGET_WEIGHT):
    """Replace the target only for fixtures with a known pair of FD shots."""
    if target_weight not in (0, TARGET_WEIGHT):
        raise ValueError("折算进球权重须为预登记的 0.5，或仅用于零权重核验的 0")
    actual = history[["home_goals", "away_goals"]].to_numpy(dtype=float, copy=True)
    observed = [
        (index, pair)
        for index, key in enumerate(history.match_id)
        if (pair := shots.pair({"match_id": key}, as_of=as_of, policy=policy)) is not None
    ]
    if not observed:
        return actual, None, 0
    rows, counts = zip(*observed, strict=True)
    counts = np.asarray(counts)
    denominator = counts.sum()
    if denominator == 0:
        return actual, None, len(rows)
    selection = list(rows)
    ratio = float(actual[selection].sum() / denominator)
    actual[selection] = (1 - target_weight) * actual[selection] + target_weight * ratio * counts
    return actual, ratio, len(rows)


class _FractionalEngine(DixonColesGoalModel):
    """Extend the Poisson term while retaining the actual discrete score's DC tau."""

    def __init__(self, *args, targets, **kwargs):
        super().__init__(*args, **kwargs)
        # penaltyblog's score vectors are integer-only. The continuous target
        # changes y*log(rate) and log(Gamma(y+1)), and leaves the DC correction
        # tied to the observed 0–0, 0–1, 1–0 and 1–1 categories.
        actual = np.column_stack((self.goals_home, self.goals_away))
        self._gradient_delta = None
        if np.array_equal(actual, targets):
            return
        home_delta, away_delta = (self.weights[:, None] * (actual - targets)).T
        self._normalization_delta = float(
            np.dot(self.weights, (gammaln(targets + 1) - gammaln(actual + 1)).sum(axis=1))
        )
        home, away, size = self.home_idx, self.away_idx, self.n_teams
        attack = np.bincount(home, weights=home_delta, minlength=size) + np.bincount(
            away, weights=away_delta, minlength=size
        )
        defence = np.bincount(away, weights=home_delta, minlength=size) + np.bincount(
            home, weights=away_delta, minlength=size
        )
        self._gradient_delta = np.r_[attack, defence, home_delta @ (1 - self.neutral_venue), 0]

    def _loss_function(self, params):
        loss = super()._loss_function(params)
        if self._gradient_delta is None:
            return loss
        # The only parameter-dependent delta is linear in the original log-rates.
        return loss + self._gradient_delta @ params + self._normalization_delta

    def _gradient(self, params):
        if self._gradient_delta is None:
            # The domestic integer fit must keep the upstream search trajectory.
            return super()._gradient(params)
        return complete_gradient(self, params) + self._gradient_delta


def fit_hybrid(
    history,
    *,
    shots,
    as_of,
    policy,
    half_life_days,
    draw_calibration,
    unknown_team_prior=True,
    target_weight=TARGET_WEIGHT,
):
    """Fit independently using the same rows, weights and prediction rules as production."""
    cutoff = utc(as_of)
    model = DixonColes(
        half_life_days, unknown_team_prior=unknown_team_prior, draw_calibration=draw_calibration
    )
    if history.league.nunique() > 1:
        raise ValueError("折算进球只支持单联赛训练")
    model.sources = model_sources(
        {"sources": history.attrs.get("sources", sorted(history.source.unique()))}
    )
    if not history.source.isin(model.sources).all():
        raise ValueError("历史数据来源超出显式选择的来源范围")
    if not history.attrs.get("linked_source_selection"):
        screen_training_overlaps(history)
    eligible, _ = fitting_history(history, cutoff, pooled=False)
    teams = set(eligible.home) | set(eligible.away)
    if len(teams) < 2 or len(eligible) < 2 * len(teams) + 1:
        raise InsufficientHistory("截点前可用赛果不足以拟合球队参数")
    goals = eligible[["home_goals", "away_goals"]].to_numpy(dtype=float)
    if (
        not np.isfinite(goals).all()
        or (goals < 0).any()
        or (goals != np.floor(goals)).any()
        or (eligible.home == eligible.away).any()
    ):
        raise ValueError("无效的常规时间赛果或主客队")
    targets, ratio, shot_rows = fractional_targets(
        eligible, shots, as_of=cutoff, policy=policy, target_weight=target_weight
    )
    weights = dixon_coles_weights(
        eligible.kickoff_utc.dt.normalize(),
        xi=log(2) / half_life_days,
        base_date=cutoff.normalize(),
    )
    engine = _FractionalEngine(
        eligible.home_goals,
        eligible.away_goals,
        eligible.home,
        eligible.away,
        targets=targets,
        weights=weights,
    )
    engine.fit()
    if not np.isfinite(engine.loglikelihood):
        raise ValueError("拟合未得到有限的对数似然")
    model.engine, model.teams = engine, teams
    params = engine.get_params()
    attack = np.sort([params[f"attack_{team}"] for team in teams])
    defence = np.sort([params[f"defence_{team}"] for team in teams])
    count = max(1, int(np.ceil(len(teams) / 4)))
    model.prior_parameters = {
        "attack": float((attack[:count].mean() + attack.mean()) / 2),
        "defence": float((defence[-count:].mean() + defence.mean()) / 2),
        "method": "weakest_quartile_half_shrinkage",
    }
    model.draw_offset = 0.0
    model.calibration_training_rows = model.calibration_skipped_training_rows = 0
    if model.draw_calibration:
        model._fit_draw_calibration(eligible, weights)
    model.as_of, model.training_rows = cutoff, len(eligible)
    model.league = eligible.league.iloc[0]
    model.latest_available = eligible.available_utc.max()
    provenance = availability_sources(eligible)
    model.assumed_training_share = float((provenance == "assumed").mean())
    model.replayed_training_share = float((provenance == "replayed").mean())
    model.availability_basis = (
        "replayed"
        if model.replayed_training_share
        else "strict"
        if provenance.isin(("published", "captured")).all()
        else "mixed"
    )
    model.training_source_counts = {
        source: int(count) for source, count in eligible.source.value_counts().sort_index().items()
    }
    model.shot_conversion_ratio, model.shot_training_rows = ratio, shot_rows
    return model
