"""One cutoff preparation shared by frozen daily inference and T164 replay."""

from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from functools import partial
from time import perf_counter

import numpy as np
import pandas as pd

from zucai.absences import LISTED
from zucai.predict.base import utc
from zucai.predict.goal_pricing.absence_history import BACKFILL_SOURCES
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
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues

_SIDES = ("home", "away")
_INCLUSIVE = pd.Timedelta(nanoseconds=1)


def full_history(corpus, cutoff, *, neutral_venues, captured_training_only=False):
    """Use T148 training availability, with a pregame-only comparison arm."""
    cutoff = utc(cutoff)
    rows = corpus.view(cutoff, extended_technical=True, metric_profile=FULL_METRIC_PROFILE)
    for row in rows:
        for side in _SIDES:
            key = f"{side}_absence"
            if captured_training_only and (row.get(key) or {}).get("source") in BACKFILL_SOURCES:
                row[key] = dict(listed=False, missing_n=None, reason="roster_not_visible")
        if not any((row.get(f"{side}_absence") or {}).get("listed") for side in _SIDES):
            if "absence_roster_rows" in row:
                row["absence_roster_rows"] = 0
    return [neutral_venues.apply(row) for row in rows]


def _full_frozen_absences(target, frozen, cutoff):
    page = frozen.get("page") or {}
    seen = page.get("collected_utc")
    if pd.isna(seen):
        return target
    captured = utc(seen)
    if captured > cutoff or captured >= target["kickoff_utc"]:
        return target
    roster = {}
    target = dict(target)
    for side in _SIDES:
        row = frozen.get(side) or {}
        listed = row.get("status") == LISTED
        target[f"{side}_absence"] = dict(
            listed=listed,
            missing_n=row.get("missing_n") if listed else None,
            source="captured" if listed else None,
            available_utc=captured if listed else None,
            captured_utc=seen if listed else None,
            raw_sha256=page.get("raw_sha256"),
            raw_location=page.get("raw_location"),
            reason=None if listed else row.get("reason_code"),
        )
        roster[side] = (
            tuple(
                sorted(
                    {
                        int(player_id)
                        for record in row.get("records", ())
                        if record.get("status") == "确定缺阵"
                        and isinstance(player_id := record.get("player_id"), str)
                        and player_id.isascii()
                        and player_id.isdecimal()
                        and 0 < len(player_id) <= 15
                        and int(player_id) > 0
                    }
                )
            )
            if listed
            else None
        )
    target["absence_roster"] = roster
    return target


def full_targets(corpus, cutoff, fixtures, *, history, neutral_venues, frozen_absences=None):
    cutoff = utc(cutoff)
    targets = corpus.targets(cutoff, fixtures, history=history, metric_profile=FULL_METRIC_PROFILE)
    targets = corpus.target_absences(
        cutoff + _INCLUSIVE, targets, absence_mode="cutoff", metric_profile=FULL_METRIC_PROFILE
    )
    if frozen_absences is not None:
        targets = [
            _full_frozen_absences(row, frozen_absences.get(row["match_id"], {}), cutoff)
            for row in targets
        ]
    return [neutral_venues.apply(row) for row in targets]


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

    def __init__(self, fixtures, zones, rounds, *, cutoff, full_profile=False):
        super().__init__(fixtures, zones, rounds, full_profile=full_profile)
        self.cutoff = utc(cutoff)
        self.full_profile = full_profile

    def _proof(self, fixture, cutoff):
        if not self.full_profile and utc(cutoff) == self.cutoff:
            return "frozen_daily_schedule"
        return super()._proof(fixture, cutoff)


def _remember_snapshot(players, cache, first_strength_cutoff, month, history, model):
    """Share one compact player row per result across all UTC months."""
    key = ("player_snapshot", month)
    if key in cache or first_strength_cutoff is None or month < first_strength_cutoff:
        return
    rows = players.snapshot_rows(history, month)
    earned = model.targets(rows, require_technical=True)
    registry = cache.setdefault("player_rows", {})
    compact = []
    for row in rows:
        identity = row["match_id"], row["member_ids"], row.get("result_equivalents", ())
        if identity not in registry:
            registry[identity] = {
                name: row[name]
                for name in (
                    "match_id",
                    "kickoff_utc",
                    "available_utc",
                    "home_id",
                    "away_id",
                    "home_goals",
                    "away_goals",
                    "league",
                    "result_equivalents",
                )
                if name in row
            }
        compact.append(registry[identity])
    cache[key] = compact, earned


class PersonnelAdapter:
    def __init__(self, corpus, players, technical, cache):
        self.corpus, self.players, self.technical, self.cache = corpus, players, technical, cache
        first = players.first_player_observation
        self.first_strength_cutoff = (
            (first.normalize().replace(day=1) + timedelta(days=32)).replace(day=1)
            if first is not None
            else None
        )

    def attach_snapshot_reader(self):
        # Avoid a reference cycle retaining the previous fold's whole corpus.
        self.technical.on_month_fit = partial(
            _remember_snapshot, self.players, self.cache, self.first_strength_cutoff
        )

    def _snapshot(self, month):
        key = ("player_snapshot", month)
        if key not in self.cache:
            if self.first_strength_cutoff is None or month < self.first_strength_cutoff:
                self.cache[key] = ((), [])
            else:
                if self.players.full_metrics:
                    model = self.technical.earned_at(month)
                    if key not in self.cache:
                        history = self.corpus.view(
                            month,
                            with_schedule=False,
                            extended_technical=True,
                            metric_profile=FULL_METRIC_PROFILE,
                        )
                        _remember_snapshot(
                            self.players,
                            self.cache,
                            self.first_strength_cutoff,
                            month,
                            history,
                            model,
                        )
                    return self.cache[key]
                history = self.corpus.view(month, with_schedule=False, extended_technical=True)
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
        fitted = self.cache[key]
        if self.players.full_metrics:
            active = self.cache.get("active_player_fit")
            if active is not None and active is not fitted:
                active.clear_squads()
            self.cache["active_player_fit"] = fitted
        return fitted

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
    neutral_venues: NeutralVenues | None = None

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
        if self.neutral_venues is not None:
            return full_targets(
                self.corpus,
                self.cutoff,
                batch,
                history=self.history,
                neutral_venues=self.neutral_venues,
                frozen_absences=frozen_absences,
            )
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


def _turnover_baseline(
    history, cutoff, parameters, earned, cache, dates, discount, *, training_context
):
    baselines = cache.setdefault("t170_long_term_baselines", {})
    key = cutoff, parameters, tuple(sorted(dates.items())), discount, training_context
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
    neutral_venues=None,
    captured_training_only=False,
    disabled_features=(),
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
    full_metrics = metric_profile == FULL_METRIC_PROFILE
    if full_metrics:
        players = _players(players, database, full_metrics=True)
        key += (players.cache_token,)
    cache = shared.setdefault(key, {})
    if feature_cache is not None:
        feature_cache = feature_cache.setdefault(key, {})
    if full_metrics:
        venues = neutral_venues if neutral_venues is not None else NeutralVenues.read()
        history = full_history(
            corpus, cutoff, neutral_venues=venues, captured_training_only=captured_training_only
        )
    else:
        venues = None
        history = corpus.view(cutoff, extended_technical=True)
    technical = TechnicalFormHistory(
        history, corpus, earned_models=cache.setdefault("earned", {}), metric_profile=metric_profile
    )
    if full_metrics:
        personnel = PersonnelAdapter(corpus, players, technical, cache)
        personnel.attach_snapshot_reader()
    earned = technical.earned_at(cutoff)
    counts = Counter(row[f"{side}_id"] for row in history for side in ("home", "away"))
    receipts = {"monthly_cutoff_utc": cutoff.normalize().replace(day=1).isoformat()}
    if (turnover_history is None) != (turnover is None):
        raise ValueError("T170 需要转会资料和选定配置")
    adapter = adapter_key = None
    timings = {}
    if turnover_history is None:
        baseline = _long_term(history, cutoff, parameters, earned)
    if not full_metrics:
        players = _players(players, database, full_metrics=False)
        personnel = PersonnelAdapter(corpus, players, technical, cache)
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
        training_context = (
            (captured_training_only, tuple(sorted(venues.editions.items())), venues.fixtures)
            if venues is not None
            else ()
        )
        baseline = _turnover_baseline(
            history,
            cutoff,
            parameters,
            earned,
            cache,
            dates,
            discount,
            training_context=training_context,
        )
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
        training_parameters=parameters if full_metrics else None,
        full_profile=full_metrics,
        captured_training_only=captured_training_only,
        disabled_features=disabled_features if full_metrics else (),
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
        venues,
    )
