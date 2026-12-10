"""One cutoff preparation shared by frozen daily inference and T164 replay."""

from collections import Counter
from dataclasses import dataclass
from datetime import timedelta

import numpy as np

from zucai.predict.base import utc
from zucai.predict.goal_pricing.daily import _target_absences
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
from zucai.predict.goal_pricing.model import (
    _EXTRA_TEAM_FEATURES,
    FULL_METRIC_PROFILE,
    LEGACY_METRIC_PROFILE,
    AbsenceFitError,
    fit_pair,
)


class MaskedTechnicalCorpus:
    """Remove only requested team metrics from immutable row copies, including revisions."""

    def __init__(self, corpus, excluded):
        self.corpus, self.excluded = corpus, frozenset(excluded)

    def __getattr__(self, key):
        return getattr(self.corpus, key)

    def _mask(self, row):
        return {
            **row,
            **{
                f"{side}_stats": {
                    key: value
                    for key, value in (row.get(f"{side}_stats") or {}).items()
                    if key not in self.excluded
                }
                for side in ("home", "away")
            },
        }

    def view(self, *args, **kwargs):
        return [self._mask(row) for row in self.corpus.view(*args, **kwargs)]

    def technical_revisions(self, row, **kwargs):
        return [
            (stamp, self._mask(value))
            for stamp, value in self.corpus.technical_revisions(row, **kwargs)
        ]

    def truncated(self, *args, **kwargs):
        return MaskedTechnicalCorpus(self.corpus.truncated(*args, **kwargs), self.excluded)


class DailySchedule(MotivationSchedule):
    """Current schedule is frozen evidence; earlier training still uses replay rules."""

    def __init__(self, fixtures, zones, rounds, *, cutoff):
        super().__init__(fixtures, zones, rounds)
        self.cutoff = utc(cutoff)

    def _proof(self, fixture, cutoff):
        if utc(cutoff) == self.cutoff:
            return "frozen_daily_schedule"
        return super()._proof(fixture, cutoff)


class PersonnelAdapter:
    def __init__(self, corpus, players, technical, cache):
        self.corpus, self.players, self.technical, self.cache = corpus, players, technical, cache
        first = players.first_player_observation
        self.first_strength_cutoff = (
            (first.normalize().replace(day=1) + timedelta(days=32)).replace(day=1)
            if first is not None
            else None
        )

    def _snapshot(self, month):
        key = ("player_snapshot", month)
        if key not in self.cache:
            if self.first_strength_cutoff is None or month < self.first_strength_cutoff:
                self.cache[key] = ((), [])
            else:
                profile = (
                    {"metric_profile": FULL_METRIC_PROFILE} if self.players.full_metrics else {}
                )
                history = self.corpus.view(
                    month, with_schedule=False, extended_technical=True, **profile
                )
                rows = self.players.snapshot_rows(history, month)
                self.cache[key] = (
                    rows,
                    self.technical.earned_at(month).targets(rows, require_technical=True),
                )
        return self.cache[key]

    def fitted(self, cutoff, regularization):
        month = utc(cutoff).normalize().replace(day=1)
        key = ("player_fit", month, regularization)
        if key not in self.cache:
            rows, earned = self._snapshot(month)
            self.cache[key] = self.players.fit(month, rows, earned, ridge=regularization)
        return self.cache[key]

    def features(self, target, cutoff, history, *, regularization, half_life_days, **kwargs):
        fitted = self.fitted(cutoff, regularization)
        month = utc(cutoff).normalize().replace(day=1)
        return fitted.features(
            target,
            cutoff,
            self._snapshot(month)[0],
            half_life_days=half_life_days,
            score_as_of=month,
            **kwargs,
        )


@dataclass
class PreparedFold:
    corpus: object
    cutoff: object
    history: list
    counts: Counter
    baseline: object
    fold: object
    technical_training_matches: int
    receipts: dict
    technical: object
    personnel: object

    def coefficients(self, trial):
        earned = self.technical.earned_at(self.cutoff)
        weights = {
            "team": earned.coefficients,
            "players": self.personnel.fitted(self.cutoff, trial.regularization).coefficients,
            "candidate": self.fold.coefficients(trial),
        }
        if earned.metric_profile == FULL_METRIC_PROFILE:
            weights["team_blank_counts"] = earned.blank_counts
        return weights

    def targets(self, batch, *, frozen_absences=None):
        """Use identities only from callers, enriching them at this one cutoff."""
        targets = self.corpus.targets(self.cutoff, batch, history=self.history)
        targets = self.corpus.target_absences(self.cutoff, targets, absence_mode="cutoff")
        if frozen_absences is not None:
            targets = [
                _target_absences(target, frozen_absences.get(target["match_id"], {}))
                for target in targets
            ]
        return targets


def prepare_fold(
    corpus,
    cutoff,
    *,
    parameters,
    schedule,
    zones,
    database=None,
    players=None,
    feature_cache=None,
    component_cache=None,
    excluded_team_features=(),
    metric_profile=LEGACY_METRIC_PROFILE,
):
    from zucai.predict.goal_pricing.t164_model import CandidateFold
    from zucai.predict.goal_pricing.t164_players import PlayerHistory
    from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory

    cutoff = utc(cutoff)
    excluded = tuple(sorted(set(excluded_team_features)))
    if set(excluded) - set(_EXTRA_TEAM_FEATURES):
        raise ValueError("不支持的球队技术量消融")
    source_identity = id(corpus)
    if excluded:
        corpus = MaskedTechnicalCorpus(corpus, excluded)
    key = ("components", source_identity, excluded, metric_profile)
    shared = {} if component_cache is None else component_cache
    cache = shared.setdefault(key, {})
    if feature_cache is not None:
        feature_cache = feature_cache.setdefault(key, {})
    full_metrics = metric_profile == FULL_METRIC_PROFILE
    profile = {"metric_profile": metric_profile} if full_metrics else {}
    history = corpus.view(cutoff, extended_technical=True, **profile)
    technical = TechnicalFormHistory(
        history, corpus, earned_models=cache.setdefault("earned", {}), metric_profile=metric_profile
    )
    earned = technical.earned_at(cutoff)
    try:
        without_absences, with_absences = fit_pair(history, cutoff, parameters, earned=earned)
    except AbsenceFitError as exc:
        without_absences, with_absences = exc.baseline, None
    baseline = with_absences or without_absences
    if players is None:
        if database is None:
            raise ValueError("T164 准备截点需要只读球员数据来源")
        players = PlayerHistory.read(database, with_absences=True, full_metrics=full_metrics)
    elif players.full_metrics != full_metrics:
        raise ValueError("球员历史的指标清单与版本配置不一致")
    personnel = PersonnelAdapter(corpus, players, technical, cache)
    fold = CandidateFold(
        history,
        baseline,
        cutoff,
        schedule,
        zones,
        technical=technical,
        personnel=personnel,
        feature_cache=feature_cache,
    )
    technical_count = int(
        np.isfinite(earned.targets(history, require_technical=True)).any(axis=1).sum()
    )
    return PreparedFold(
        corpus,
        cutoff,
        history,
        Counter(row[f"{side}_id"] for row in history for side in ("home", "away")),
        baseline,
        fold,
        technical_count,
        {"monthly_cutoff_utc": cutoff.normalize().replace(day=1).isoformat()},
        technical,
        personnel,
    )
