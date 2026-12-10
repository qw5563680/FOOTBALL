"""One cutoff preparation shared by frozen daily inference and T164 replay."""

from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from time import perf_counter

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
    turnover_change_counts,
)

_TURNOVER_THRESHOLDS = (0.35, 0.25, 0.15)
_TURNOVER_FIELDS = ("regularization", "player_shrinkage_matches", "player_half_life_days")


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

    def squads(
        self, cutoff, *, regularization, half_life_days, shrinkage_minutes, lineup_matches=10
    ):
        """Expose the same historical month-start squads used for T164 personnel values."""
        month = utc(cutoff).normalize().replace(day=1)
        key = (
            "player_squads",
            month,
            regularization,
            half_life_days,
            shrinkage_minutes,
            lineup_matches,
        )
        if key not in self.cache:
            self.cache[key] = self.fitted(month, regularization)._squads(
                self._snapshot(month)[0], month, half_life_days, shrinkage_minutes, lineup_matches
            )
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

    @property
    def turnover(self):
        return self.fold.turnover

    @property
    def turnover_timings(self):
        return self.fold.turnover_timings

    @property
    def turnover_diagnostics(self):
        if self.turnover is None:
            return {}
        teams = set(self.counts)
        summary = {
            f"{threshold:.2f}": len(self.turnover.change_dates(self.cutoff, threshold, teams=teams))
            for threshold in _TURNOVER_THRESHOLDS
        }
        return {
            "teams": len(teams),
            "changed_teams": summary,
            "discounted_training_matches": self.receipts["discounted_training_matches"],
        }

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


def _players(players, database, *, full_metrics):
    from zucai.predict.goal_pricing.t164_players import PlayerHistory

    if players is not None:
        if players.full_metrics != full_metrics:
            raise ValueError("球员历史的指标清单与版本配置不一致")
        return players
    if database is None:
        raise ValueError("T164 准备截点需要只读球员数据来源")
    return PlayerHistory.read(database, with_absences=True, full_metrics=full_metrics)


def _long_term(history, cutoff, parameters, earned, **turnover):
    try:
        without_absences, with_absences = fit_pair(
            history, cutoff, parameters, earned=earned, **turnover
        )
    except AbsenceFitError as exc:
        return exc.baseline
    return with_absences or without_absences


def _turnover_adapter(transfer_history, turnover, trial, personnel):
    from zucai.predict.goal_pricing.t170_transfers import TurnoverAdapter

    if (
        trial is None
        or turnover.get("mode") not in ("none", "a", "b", "ab")
        or turnover.get("threshold") not in _TURNOVER_THRESHOLDS
        or turnover.get("discount") not in (0.7, 0.5, 0.3)
    ):
        raise ValueError("T170 转会选定配置无效")
    overrides = turnover.get("player_parameters", {})
    player_parameters = tuple(
        overrides.get(name, getattr(trial, name)) for name in _TURNOVER_FIELDS
    )
    regularization, matches, half_life = player_parameters
    return TurnoverAdapter(
        transfer_history,
        personnel,
        regularization=regularization,
        half_life_days=half_life,
        shrinkage_minutes=90 * matches,
    ), (id(transfer_history), player_parameters)


def _turnover_baseline(history, cutoff, parameters, earned, cache, dates, discount):
    baselines = cache.setdefault("t170_long_term_baselines", {})
    key = cutoff, parameters, tuple(sorted(dates.items())), discount
    if key not in baselines:
        if len(baselines) >= 32:
            baselines.pop(next(iter(baselines)))
        baselines[key] = _long_term(
            history,
            cutoff,
            parameters,
            earned,
            turnover_changes=dates or None,
            turnover_discount=discount,
        )
    return baselines[key]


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
    turnover_history=None,
    turnover=None,
    trial=None,
):
    from zucai.predict.goal_pricing.t164_model import CandidateFold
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
    counts = Counter(row[f"{side}_id"] for row in history for side in ("home", "away"))
    receipts = {"monthly_cutoff_utc": cutoff.normalize().replace(day=1).isoformat()}
    if (turnover_history is None) != (turnover is None):
        raise ValueError("T170 需要转会资料和选定配置")
    adapter = adapter_key = None
    timings = {}
    if turnover_history is None:
        baseline = _long_term(history, cutoff, parameters, earned)
    personnel = PersonnelAdapter(
        corpus, _players(players, database, full_metrics=full_metrics), technical, cache
    )
    if turnover_history is not None:
        adapter, adapter_key = _turnover_adapter(turnover_history, turnover, trial, personnel)
        dates, discount = {}, 1.0
        timings.update(change_dates=0.0, training_transfers=0.0)
        if turnover["mode"] in ("a", "ab"):
            started = perf_counter()
            dates = adapter.change_dates(cutoff, turnover["threshold"], teams=set(counts))
            timings["change_dates"] = perf_counter() - started
            if dates:
                discount = turnover["discount"]
        baseline = _turnover_baseline(history, cutoff, parameters, earned, cache, dates, discount)
        receipts["discounted_training_matches"] = (
            int(np.count_nonzero(turnover_change_counts(history, cutoff, dates))) if dates else 0
        )
    fold = CandidateFold(
        history,
        baseline,
        cutoff,
        schedule,
        zones,
        technical=technical,
        personnel=personnel,
        feature_cache=feature_cache,
        turnover=adapter,
        turnover_config=turnover,
        turnover_cache_key=adapter_key,
        turnover_timings=timings,
    )
    technical_count = int(
        np.isfinite(earned.targets(history, require_technical=True)).any(axis=1).sum()
    )
    return PreparedFold(
        corpus,
        cutoff,
        history,
        counts,
        baseline,
        fold,
        technical_count,
        receipts,
        technical,
        personnel,
    )
