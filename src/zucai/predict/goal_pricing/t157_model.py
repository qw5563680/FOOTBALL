"""The two T157 Poisson corrections, for the offline replay only."""

import hashlib
from bisect import bisect_left
from dataclasses import dataclass
from itertools import pairwise

import numpy as np
from scipy.optimize import minimize

from zucai.predict.base import utc
from zucai.predict.derive import crs, had, hafu, ttg
from zucai.predict.goal_pricing.known_schedule import CupResultHistory
from zucai.predict.goal_pricing.league_standings import LeagueTables
from zucai.predict.goal_pricing.model import (
    _absence_values,
    _context_values,
    _known_coach_changes,
    _visible,
    at_home,
    score_matrix,
    training_weights,
)
from zucai.predict.goal_pricing.same_level_form import WINDOWS, FormHistory

SIDES = ("home", "away")
VARIANTS = ("t157-a", "t157-b")
SHRINKAGES = (3, 6, 10)
_KINDS = ("league", "uefa", "cup", "other")
_STANDINGS = (
    "season_progress",
    "leader_pressure",
    "europe_pressure",
    "relegation_pressure",
    "no_stakes",
)
# What each stage adds to a row of _context_features. An arm can do without any one of them.
_SWITCHES = (
    ("next_match", 2 + len(_KINDS)),
    ("standings", 2 * len(_STANDINGS)),
    ("cup_status", 4),
)
_RATIO_COLUMNS = 2 * len(WINDOWS)
_FORM_COLUMNS = 4 * len(WINDOWS)
_HISTORY_IDENTITY = (
    "match_id",
    "league",
    "home_id",
    "away_id",
    "kickoff_utc",
    "available_utc",
    "home_goals",
    "away_goals",
    "round_name",
)
_SHOOTOUT_IDENTITY = ("match_id", "home_penalties", "away_penalties", "penalties_available_utc")


@dataclass(frozen=True, slots=True)
class Trial:
    variant: str
    shrinkage: int
    opponent_adjusted: bool
    motivation: int

    def __post_init__(self):
        if (
            self.variant not in VARIANTS
            or type(self.shrinkage) is not int
            or self.shrinkage not in SHRINKAGES
            or type(self.opponent_adjusted) is not bool
            or type(self.motivation) is not int
            or self.motivation not in range(4)
        ):
            raise ValueError("T157 候选配置无效")


def _current_baseline(model, fixture):
    """Extract the same pre-dispersion log rates as GoalPricing, for the fixed offset."""
    league = model.league_index.get(fixture["league"])
    if league is None:
        level, advantage = model.fallback_log_rate, model.fallback_home_advantage
    else:
        level, advantage = model.log_league_rates[league], model.home_advantage[league]
    home = model.team_index.get(fixture["home_id"])
    away = model.team_index.get(fixture["away_id"])
    # A team without history takes its competition's group level, as in GoalPricing.
    unseen = model.group_strengths.get(fixture["league"], (0.0, 0.0))
    attacks = np.array([model.attack[i] if i is not None else unseen[0] for i in (home, away)])
    defenses = np.array([model.defense[i] if i is not None else unseen[1] for i in (away, home)])
    strength = attacks + defenses
    competition = np.array([level, level])
    baseline = level + attacks + defenses
    for side, own_ground in enumerate(at_home(fixture)):
        if own_ground:
            competition[side] += advantage
            baseline[side] += advantage
    adjustment = (
        model.absence_factors.adjustment(_absence_values(fixture))
        if model.absence_factors is not None
        else np.zeros(2)
    )
    baseline += model.match_factors.linear(_context_values(fixture))
    baseline += adjustment
    return level, competition + adjustment, strength, baseline


def _form_values(form):
    sides = [form[side]["windows"] for side in SIDES]
    values = []
    for own, other in (sides, sides[::-1]):
        ratios = [
            np.log(max(entry[ratio], 1e-8)) if entry[ratio] is not None else 0.0
            for window in WINDOWS
            for entry, ratio in (
                (own[window], "attack_ratio"),
                (other[window], "defense_ratio"),
            )
        ]
        counts = [side[window]["count"] / window for side in (own, other) for window in WINDOWS]
        values.append([*ratios, *counts])
    shortage = 1 - min(side[20]["count"] for side in sides) / 20
    domestic = form["kind"] == "league"
    reference_only = [not domestic and form[side]["reference_only"] for side in SIDES]
    for i, flag in enumerate(reference_only):
        if flag:
            values[i] = [0.0] * _FORM_COLUMNS
    return values, shortage, domestic, reference_only


def _optional(values):
    # Zero is an input convention only. Absent and actual zero have separate columns.
    return [
        *(0.0 if value is None else float(value) for value in values),
        *(float(value is None) for value in values),
    ]


def _timed_hashes(rows):
    """Use the exact visible result history to invalidate reused motivation rows."""
    digest = hashlib.sha256()
    times, prefixes = [], [digest.digest()]
    # Keep the ordinary result visible on its own clock. A later shootout adds
    # a second event, so its score cannot affect any earlier prefix.
    events = []
    for row in rows:
        available = utc(row["available_utc"])
        events.append((available, row["match_id"], False, row))
        known = row.get("penalties_available_utc")
        if known is not None:
            events.append((max(available, utc(known)), row["match_id"], True, row))
    for at, _, shootout, row in sorted(events, key=lambda event: event[:3]):
        times.append(at)
        # A pending draw is deferred; a draw without evidence stops the table.
        if not shootout and row.get("penalties_available_utc") is not None:
            digest.update(b"pending:")
        fields = _SHOOTOUT_IDENTITY if shootout else _HISTORY_IDENTITY
        digest.update(repr(tuple(row.get(field) for field in fields)).encode())
        digest.update(b"\n")
        prefixes.append(digest.digest())
    return times, prefixes


def _context_features(row, contexts, stage, reference_only=None, *, full=False, disabled=()):
    values = []
    for side, old in zip(SIDES, _context_values(row), strict=True):
        features = _optional([n if np.isfinite(n) else None for n in old[:2]])
        if full:
            state = (row.get(f"{side}_context") or {}).get("coach_state", "unknown")
            features.append(float(state == "unknown"))
        current = contexts.get(side, {})
        if stage >= 1:
            if "next_match" in disabled:
                features.extend([0.0] * 6)
            else:
                upcoming = current["next_match"]
                features.extend(_optional([upcoming["days"] / 8 if upcoming else None]))
                features.extend(
                    float(upcoming is not None and upcoming["kind"] == k) for k in _KINDS
                )
        if stage >= 2:
            standing = current["standings"] or {}
            features.extend(
                [0.0] * (2 * len(_STANDINGS))
                if "standings" in disabled
                else _optional([standing.get(key) for key in _STANDINGS])
            )
        if stage >= 3:
            cup = current["cup_status"]
            features.extend(
                [0.0] * 4
                if "cup_status" in disabled
                else _optional([cup[key] for key in ("europe", "domestic_cup")])
            )
        values.append(features)
    if reference_only is not None:
        for i, flag in enumerate(reference_only):
            if flag:
                values[i] = [0.0] * len(values[i])
    return values


@dataclass(frozen=True, slots=True)
class _Fit:
    slopes: np.ndarray
    intercept: float
    reference: float
    shortage_bonus: float

    def changes(self, features, strength, shortage):
        return (
            self.intercept
            + features @ self.slopes
            + strength * (self.reference + shortage * self.shortage_bonus)
        )

    def receipt(self):
        return {
            "window_ratio_coefficient_sum": float(sum(self.slopes[:_RATIO_COLUMNS])),
            "window_ratio_coefficients": self.slopes[:_RATIO_COLUMNS].tolist(),
            "reference_full_coefficient": self.reference,
            "reference_shortage_coefficient": self.shortage_bonus,
        }


def _minimize_to_rest(objective, bounds):
    """A's share times its ratio sum is flat in places, and one descent can stop there too early."""

    def descend(start):
        options = {"maxiter": 3000, "ftol": 1e-12, "gtol": 1e-8}
        return minimize(
            objective, start, method="L-BFGS-B", jac=True, bounds=bounds, options=options
        )

    result = descend(np.zeros(len(bounds)))
    while result.success:
        # At rest a fresh descent gains nothing. It may even report that it cannot move.
        further = descend(result.x)
        if not result.fun - further.fun > 1e-10:
            break
        result.x, result.fun = further.x, further.fun
    return result


def _mean_squares(features, weights, width=8):
    """A few columns at a time. One alone would be added up in another order, so none is."""
    columns = features.shape[1]
    edges = [*range(0, max(columns - 1, 1), width), columns]
    return np.concatenate(
        [
            np.average(features[:, left:right] ** 2, axis=0, weights=weights)
            for left, right in pairwise(edges)
        ]
    )


def _fit_correction(
    features,
    truth,
    weights,
    offset,
    strength,
    shortage,
    *,
    variant,
    league,
    ratio_columns=_RATIO_COLUMNS,
    form_columns=_FORM_COLUMNS,
    regularization=1,
    positive_tail=0,
    spent=False,
):
    """Constrain A's full-window reference on the original feature scale.

    spent: the caller needs these features no more, so their own memory takes the scaled ones.
    """
    old_weight = weights / weights.sum()
    scales = np.sqrt(_mean_squares(features, old_weight))
    scales[scales < 1e-6] = 1.0
    scaled = np.divide(features, scales, out=features if spent else None)
    ratio_scale = 1 / scales[:ratio_columns]
    ratios = scaled.shape[1]
    # The last coordinates are intercept, reference multiplier and shortage slope.
    # A's league multiplier is a share of the window ratios' total raw slope.
    if variant == "t157-b":
        extra_bounds = [(0, 0), (0, 0), (0, 0)]
    elif league:
        extra_bounds = [(-3, 3), (0, 1), (0, 6)]
    else:
        extra_bounds = [(-3, 3), (0, 6), (0, 0)]
    bounds = [(0, 6)] * form_columns + [(-6, 6)] * (ratios - form_columns - positive_tail)
    bounds.extend([(0, 6)] * positive_tail)

    def objective(theta):
        slopes = theta[:ratios]
        intercept, ref_parameter, bonus = theta[ratios:]
        ratio_sum = slopes[:ratio_columns] @ ratio_scale
        ref = ref_parameter * ratio_sum if league and variant == "t157-a" else ref_parameter
        log_rates = offset + intercept + scaled @ slopes + strength * (ref + shortage * bonus)
        rates = np.exp(np.clip(log_rates, -40, 35))
        active = (-40 < log_rates) & (log_rates < 35)
        residual = old_weight * (rates - truth) * active
        slope_gradient = scaled.T @ residual + regularization * slopes
        ref_gradient = strength @ residual
        if league and variant == "t157-a":
            slope_gradient[:ratio_columns] += ref_parameter * ratio_scale * ref_gradient
            ref_gradient *= ratio_sum
        penalty = 0.5 * regularization * (slopes @ slopes + bonus**2)
        loss = old_weight @ (rates - truth * np.clip(log_rates, -40, 35)) + penalty
        return loss, np.r_[
            slope_gradient,
            residual.sum(),
            ref_gradient,
            (strength * shortage) @ residual + regularization * bonus,
        ]

    result = _minimize_to_rest(objective, [*bounds, *extra_bounds])
    if not result.success or not np.isfinite(result.fun):
        raise ValueError(f"T157 {variant} 泊松修正拟合失败：{result.message}")
    slopes = result.x[:ratios] / scales
    intercept, reference, bonus = result.x[ratios:]
    if league and variant == "t157-a":
        reference *= slopes[:ratio_columns].sum()
    return _Fit(slopes, float(intercept), float(reference), float(bonus))


class CandidateFold:
    """A cutoff's candidate feature arrays and the fits trained on them."""

    def __init__(
        self,
        rows,
        baseline,
        cutoff,
        schedule,
        zones,
        *,
        feature_cache=None,
        form_history=None,
        training_parameters=None,
        full_context=False,
        disabled_features=(),
        official=None,
    ):
        self.cutoff = utc(cutoff)
        self.rows = sorted(
            _visible(rows, self.cutoff), key=lambda r: (r["kickoff_utc"], r["match_id"])
        )
        if not self.rows or baseline.cutoff != self.cutoff:
            raise ValueError("T157 需要同一截点的 t148-v1 和已知赛果")
        # Standings and cup progress count rulings that nothing else may learn from.
        plain = official is None or official is rows
        self.official = self.rows if plain else _visible(official, self.cutoff)
        self.baseline = baseline
        self.schedule = schedule
        self.zones = zones
        self.form = FormHistory(self.rows) if form_history is None else form_history
        self.feature_cache = feature_cache
        self.training_parameters = training_parameters
        self.full_context = full_context
        self.disabled_features = frozenset(disabled_features)
        self._tables = None
        self._cup_history = None
        self._form_arrays = {}
        self._context_arrays = None
        self._history_hashes = None
        self._base = None
        self._fit = {}
        self._target_batch = None
        self._target_forms = {}
        self._target_motivation = {}

    def _motivation(self, fixture, cutoff, stage, form=None):
        result = {}
        for side in SIDES:
            context = result[side] = {}
            if stage >= 1:
                domestic = (
                    form[side]["league"]
                    if form is not None
                    else self.form.domestic_league(fixture, side, cutoff)
                )
                context["next_match"] = self.schedule.next_match(
                    fixture, side, cutoff, domestic_league=domestic
                )
            if stage >= 2:
                if self._tables is None:
                    self._tables = LeagueTables(self.official, self.zones, self.schedule.rounds)
                context["standings"] = self._tables.context(fixture, side, cutoff)
            if stage >= 3:
                if self._cup_history is None:
                    self._cup_history = CupResultHistory(self.official, self.schedule)
                context["cup_status"] = self._cup_history.context(fixture, side, cutoff)
        return result

    def _form_for(self, trial, fixture, cutoff, *, include_match_ids=True):
        return self.form.features(
            fixture,
            cutoff,
            shrink=trial.shrinkage,
            opponent_adjusted=trial.opponent_adjusted,
            include_match_ids=include_match_ids,
        )

    def inputs(self, trial, fixtures):
        output = []
        for row in fixtures:
            cutoff = min(self.cutoff, utc(row["kickoff_utc"]))
            form = self._form_for(trial, row, cutoff)
            output.append(
                {"form": form, "motivation": self._motivation(row, cutoff, trial.motivation, form)}
            )
        return output

    def _training_form(self, trial):
        key = (trial.shrinkage, trial.opponent_adjusted)
        if key not in self._form_arrays:
            values, shortages, league, reference_only = [], [], [], []
            for row in self.rows:
                cache_key = (key, row["match_id"])
                signature = None
                cached = None
                if self.feature_cache is not None:
                    signature = (
                        row["league"],
                        row["home_id"],
                        row["away_id"],
                        row["kickoff_utc"],
                        self.form.prefix_key(row["kickoff_utc"]),
                    )
                    cached = self.feature_cache.get(cache_key)
                if cached is not None and signature == cached[0]:
                    side_values, missing, domestic, only = cached[1]
                else:
                    form = self._form_for(trial, row, row["kickoff_utc"], include_match_ids=False)
                    result = _form_values(form)
                    side_values, missing, domestic, only = result
                    if self.feature_cache is not None:
                        self.feature_cache[cache_key] = (
                            signature,
                            (np.asarray(side_values), missing, domestic, only),
                        )
                values.extend(side_values)
                shortages.extend([missing, missing])
                league.extend([domestic, domestic])
                reference_only.extend(only)
            self._form_arrays[key] = (
                np.asarray(values),
                np.asarray(shortages),
                np.asarray(league),
                np.asarray(reference_only),
            )
        return self._form_arrays[key]

    def prepare_motivation(self, stage):
        """Build the widest required feature matrix just once for each replay week."""
        start = 4 + int(self.full_context)
        width = start + sum(size for _, size in _SWITCHES[:stage])
        if self._context_arrays is None or self._context_arrays.shape[1] < width:
            values = []
            if self.feature_cache is not None and stage and self._history_hashes is None:
                self._history_hashes = _timed_hashes(self.official)
            for row in self.rows:
                values.extend(self._training_motivation(row, stage, width))
            self._context_arrays = np.asarray(values)
            for name, size in _SWITCHES:
                if name in self.disabled_features:
                    self._context_arrays[:, start : start + size] = 0.0
                start += size
        return width

    def _training_motivation(self, row, stage, width):
        """Whole rows. Arms without an input and narrower stages share the widest one stored."""
        at = row["kickoff_utc"]
        if self.feature_cache is None or not stage:
            return _context_features(
                row, self._motivation(row, at, stage), stage, full=self.full_context
            )
        times, prefixes = self._history_hashes
        identity = (
            self.schedule,
            self.zones,
            row["league"],
            row["home_id"],
            row["away_id"],
            at,
            prefixes[bisect_left(times, at)],
            self.form.prefix_key(at),
            *(
                tuple(n if np.isfinite(n) else None for n in side[:2])
                for side in _context_values(row)
            ),
            *(
                (row.get(f"{side}_context") or {}).get("coach_state")
                for side in SIDES
                if self.full_context
            ),
        )
        key = ("motivation", row["match_id"])
        prior = self.feature_cache.get(key)
        if prior is not None and identity == prior[0] and prior[1].shape[1] >= width:
            return prior[1][:, :width]
        values = np.asarray(
            _context_features(row, self._motivation(row, at, stage), stage, full=self.full_context)
        )
        self.feature_cache[key] = (identity, values)
        return values

    def _context_features(self, row, motivation, stage, reference_only=None):
        return _context_features(
            row,
            motivation,
            stage,
            reference_only,
            full=self.full_context,
            disabled=self.disabled_features,
        )

    def _training_context(self, stage, reference_only):
        width = self.prepare_motivation(stage)
        return np.where(reference_only[:, None], 0.0, self._context_arrays[:, :width])

    def _training_baseline(self):
        if self._base is None:
            rates = [_current_baseline(self.baseline, row) for row in self.rows]
            columns = [np.asarray([rate[i] for rate in rates]).ravel() for i in (1, 2, 3)]
            times = np.asarray(
                [(self.cutoff - r["kickoff_utc"]).total_seconds() for r in self.rows]
            )
            weights = np.repeat(np.exp2(-times / (730 * 86400)), 2)
            params = self.training_parameters
            if params is not None and (
                params.half_life_days != 730
                or params.coach_discount != 1.0
                or params.season_discount != 1.0
            ):
                changes = _known_coach_changes(self.rows, self.cutoff)
                weights = np.repeat(training_weights(self.rows, self.cutoff, params, changes), 2)
            truth = np.asarray([(r["home_goals"], r["away_goals"]) for r in self.rows]).ravel()
            self._base = (*columns, weights, truth)
        return self._base

    def fit(self, trial):
        if trial not in self._fit:
            form, shortages, league, reference_only = self._training_form(trial)
            features = np.column_stack(
                (form, self._training_context(trial.motivation, reference_only))
            )
            base, strength, offset, weights, truth = self._training_baseline()
            if trial.variant == "t157-a":
                offset = base
            self._fit[trial] = {
                domestic: _fit_correction(
                    features[pick],
                    truth[pick],
                    weights[pick],
                    offset[pick],
                    strength[pick],
                    shortages[pick],
                    variant=trial.variant,
                    league=domestic,
                    spent=True,  # Picked rows are a copy.
                )
                for domestic, pick in ((True, league), (False, ~league))
                if pick.any()
            }
        return self._fit[trial]

    def _prepared_targets(self, trial, targets):
        if targets is not self._target_batch:
            self._target_batch = targets
            self._target_forms.clear()
            self._target_motivation.clear()
        form_key = (trial.shrinkage, trial.opponent_adjusted)
        if form_key not in self._target_forms:
            self._target_forms[form_key] = [
                self._form_for(trial, row, min(self.cutoff, utc(row["kickoff_utc"])))
                for row in targets
            ]
        if trial.motivation not in self._target_motivation:
            self._target_motivation[trial.motivation] = [
                self._motivation(
                    row, min(self.cutoff, utc(row["kickoff_utc"])), trial.motivation, form
                )
                for row, form in zip(targets, self._target_forms[form_key], strict=True)
            ]
        return zip(
            self._target_forms[form_key], self._target_motivation[trial.motivation], strict=True
        )

    def _matrices(self, trial, targets, *, retain_evidence=False):
        fitted = self.fit(trial)
        inputs = (
            [(item["form"], item["motivation"]) for item in self.inputs(trial, targets)]
            if retain_evidence
            else self._prepared_targets(trial, targets)
        )
        for row, (form, motivation) in zip(targets, inputs, strict=True):
            numbers, shortage, league, reference_only = _form_values(form)
            context = _context_features(row, motivation, trial.motivation, reference_only)
            features = np.column_stack((numbers, context))
            level, base, strength, offset = _current_baseline(self.baseline, row)
            part = fitted.get(league)
            if part is None:
                matrix = self.baseline.predict_score_matrix(row)
            else:
                if trial.variant == "t157-a":
                    offset = base
                log_rates = offset + part.changes(features, strength, shortage)
                home, away = np.exp(np.clip(log_rates, -40, 35))
                matrix = score_matrix(
                    home,
                    away,
                    league_mean=np.exp(level),
                    dispersion=self.baseline.dispersion,
                    rho=self.baseline.rho,
                )
            yield matrix, league, form, motivation, part

    def score_probabilities(self, trial, targets):
        return [crs(matrix) for matrix, *_ in self._matrices(trial, targets)]

    def _probabilities(self, matrix, row):
        share = self.baseline.half_share(row["league"])
        return share, {
            "had": had(matrix),
            "crs": crs(matrix),
            "ttg": ttg(matrix),
            "hafu": hafu(matrix, share["share"]) if share is not None else None,
        }

    def probabilities(self, trial, targets):
        return [
            self._probabilities(matrix, row)[1]
            for row, (matrix, *_) in zip(targets, self._matrices(trial, targets), strict=True)
        ]

    def predict(self, trial, targets):
        predictions = []
        matrices = self._matrices(trial, targets, retain_evidence=True)
        for row, (matrix, league, form, motivation, part) in zip(targets, matrices, strict=True):
            share, probabilities = self._probabilities(matrix, row)
            predictions.append(
                {
                    "score_matrix": matrix.tolist(),
                    "expected_home_goals": float(matrix.sum(axis=1) @ np.arange(matrix.shape[0])),
                    "expected_away_goals": float(matrix.sum(axis=0) @ np.arange(matrix.shape[1])),
                    "probabilities": probabilities,
                    "half_share": share,
                    "form_scope": "league" if league else "nonleague",
                    "level_change": form["promoted_or_relegated"],
                    "t157_inputs": {"form": form, "motivation": motivation},
                    "t157_fit": {
                        "baseline_offset_coefficient": int(trial.variant == "t157-b"),
                        **(part.receipt() if part else {"fallback": "no_training_for_scope"}),
                    },
                }
            )
        return predictions
