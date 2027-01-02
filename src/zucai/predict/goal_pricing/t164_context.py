"""One cutoff preparation shared by frozen daily inference and T164 replay."""

from collections import Counter, OrderedDict
from dataclasses import dataclass
from datetime import timedelta
from functools import partial
from weakref import proxy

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
)
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.t263_halves import Halves
from zucai.predict.goal_pricing.t263_referees import Referees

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
    """Share only identical player inputs between UTC month-start views."""
    key = ("player_snapshot", month)
    if key in cache or first_strength_cutoff is None or month < first_strength_cutoff:
        return
    rows = players.snapshot_rows(history, month)
    earned = model.targets(rows, require_technical=True)
    registry = cache.setdefault("player_rows", {})
    compact = []
    for row in rows:
        identity = (
            row["match_id"],
            row["member_ids"],
            row.get("result_equivalents", ()),
            row["kickoff_utc"],
            row["available_utc"],
            row["home_id"],
            row["away_id"],
            row["home_goals"],
            row["away_goals"],
            row["league"],
        )
        if identity not in registry:
            registry[identity] = {
                name: row[name]
                for name in (
                    "match_id",
                    "kickoff_utc",
                    "available_utc",
                    "home_id",
                    "away_id",
                    "home",
                    "away",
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
    def __init__(self, corpus, players, technical, cache, venues=None):
        self.corpus, self.players, self.technical, self.cache = corpus, players, technical, cache
        # An empty list marks nothing, so its folds share everything with folds that have none.
        self.venues = venues if venues and (venues.editions or venues.fixtures) else None
        self.expected = None
        self._lineups = {}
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

    def _pitch(self):
        from zucai.predict.goal_pricing.t263_on_pitch import PitchHistory

        # Pages and month-start scores belong to the archive, not to a fold or a trial.
        if "pitch" not in self.cache:
            self.cache["pitch"] = PitchHistory(self.corpus, self.players)
        return self.cache["pitch"]

    def referees(self, history, cutoff):
        """The men of this fold's training matches, for the names of its targets."""
        return Referees(self.players.referees, history, cutoff, self._pitch())

    def halves(self, history, cutoff, form):
        """How this fold's matches went half by half, in the windows of its recent form."""
        return Halves(self.players.halves, history, cutoff, form, self.players._members)

    def receipts(self, extras):
        """What the chosen version read, for the exam and for the day's document."""
        receipt = self.expected.receipts()
        if "referee" in extras:
            receipt["referees"] = self.players.referees.receipt
        if "halves" in extras:
            receipt["halves"] = self.players.halves.receipt
        return receipt

    def lineups(
        self,
        history,
        expected_cutoff,
        regularization,
        half_life_days,
        shrinkage,
        captured,
        extras=(),
    ):
        from zucai.predict.goal_pricing.t164_expected_lineup import ExpectedLineups

        roster, transfers = "roster" in extras, "transfers" in extras
        key = ("expected", captured, half_life_days)
        if extras:
            key += (roster, transfers)
        if key not in self._lineups:
            cache = self.cache.setdefault(key, {})
            positions = self.cache.setdefault(("positions", half_life_days), {})
            # Player skills depend on the month-start fit, not on the
            # match's roster. Share a bounded set across expected trials.
            squads_cache = self.cache.setdefault(("expected", "squads"), OrderedDict())
            clock = ("expected", "cutoff")
            if expected_cutoff < self.cache.get(clock, expected_cutoff):
                squads_cache.clear()
            self.cache[clock] = expected_cutoff

            # The predictor lives on this adapter. Don't retain the whole fold
            # through a callback or through the first caller's roster kwargs.
            adapter = proxy(self)

            def at_month(month):
                if month not in positions:
                    fitted = adapter.fitted(month, regularization)
                    squads = fitted._squads(
                        adapter._snapshot(month)[0],
                        month,
                        half_life_days,
                        shrinkage,
                        10,
                        lineup_cache=squads_cache,
                    )
                    positions[month] = squads.player_positions
                return positions[month]

            def scores_at(month):
                # Snapshot rows carry no venue marks yet.
                return adapter._pitch().scores(month, adapter._snapshot(month)[0], adapter.venues)

            added = {}
            if extras:
                added = dict(roster=roster, pitch=self._pitch(), scores_at=scores_at)
            if transfers:
                added["transfers"] = self.players.transfers
            self._lineups[key] = ExpectedLineups(
                self.players,
                history,
                expected_cutoff,
                at_month,
                cache,
                positions,
                captured_only=captured,
                **added,
            )
        self.expected = self._lineups[key]
        return self.expected

    def features(
        self,
        target,
        cutoff,
        history,
        *,
        regularization,
        half_life_days,
        expected_cutoff=None,
        extras=(),
        **kwargs,
    ):
        if expected_cutoff is not None:
            self.lineups(
                history,
                expected_cutoff,
                regularization,
                half_life_days,
                kwargs.get("shrinkage_minutes", 450),
                kwargs.get("captured_training_only", False),
                extras,
            )
            kwargs["expected"] = self.expected
            kwargs["lineup_cache"] = self.cache["expected", "squads"]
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

    def later_absences(self, targets):
        """Display only: give the targets without a roster the one that was found later."""
        absences = self.personnel.players._absences
        result = {}
        for index, target in enumerate(targets):
            if any((target.get(f"{side}_absence") or {}).get("listed") for side in _SIDES):
                continue
            rosters, cells = absences.later_players(target, self.cutoff)
            if any(roster is not None for roster in rosters):
                roster = dict(zip(_SIDES, rosters, strict=True))
                result[index] = dict(target, **cells, absence_roster=roster, later_absences=True)
        return result

    def later_referees(self, targets):
        """Display only: the targets whose referee was first named after the forecast."""
        return {
            index: dict(target, later_referee=True)
            for index, target in enumerate(targets)
            if self.fold.referees.found_later(target)
        }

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
    neutral_venues=None,
    captured_training_only=False,
    disabled_features=(),
    last_history=None,
):
    """last_history: a list of its own for each cutoff, kept by folds that differ in more."""
    from zucai.predict.goal_pricing.t164_model import CandidateFold
    from zucai.predict.goal_pricing.t164_players import PlayerHistory
    from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory

    cutoff = utc(cutoff)
    excluded = tuple(sorted(set(excluded_team_features)))
    if set(excluded) - set(_EXTRA_TEAM_FEATURES):
        raise ValueError("不支持的球队技术量消融")
    source_identity = corpus if metric_profile == FULL_METRIC_PROFILE else id(corpus)
    if excluded:
        corpus = MaskedTechnicalCorpus(corpus, excluded)
    key = ("components", source_identity, excluded, metric_profile)
    shared = {} if component_cache is None else component_cache
    full_metrics = metric_profile == FULL_METRIC_PROFILE
    if full_metrics and players is None:
        if database is None:
            raise ValueError("T164 准备截点需要只读球员数据来源")
        players = PlayerHistory.read(
            database, with_absences=True, full_metrics=True, date_late=True
        )
    if full_metrics:
        key += (players.cache_token,)
    cache = shared.setdefault(key, {})
    if feature_cache is not None:
        feature_cache = feature_cache.setdefault(key, {})
    if full_metrics:
        venues = neutral_venues if neutral_venues is not None else NeutralVenues.read()
        choices = dict(captured_training_only=captured_training_only)
        kept = [] if last_history is None else last_history
        # Folds only read these rows. Most arms of one week learn from the very same ones.
        if not kept or kept[0] is not venues or kept[1] != choices:
            kept.clear()
            rows = full_history(corpus, cutoff, neutral_venues=venues, **choices)
            kept.extend((venues, choices, rows))
        history = kept[2]
    else:
        venues = None
        history = corpus.view(cutoff, extended_technical=True)
    technical = TechnicalFormHistory(
        history, corpus, earned_models=cache.setdefault("earned", {}), metric_profile=metric_profile
    )
    if full_metrics:
        personnel = PersonnelAdapter(corpus, players, technical, cache, venues)
        personnel.attach_snapshot_reader()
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
    if not full_metrics:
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
        training_parameters=parameters if full_metrics else None,
        full_profile=full_metrics,
        captured_training_only=captured_training_only,
        disabled_features=disabled_features if full_metrics else (),
        official=corpus.official_results(cutoff, history),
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
        venues,
    )
