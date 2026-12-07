"""Full, point-in-time goal-pricing candidates shared by replay and daily inference."""

from dataclasses import dataclass, replace
from time import perf_counter

import numpy as np

from zucai.predict.base import utc
from zucai.predict.goal_pricing.model import _absence_values, score_matrix
from zucai.predict.goal_pricing.same_level_form import WINDOWS
from zucai.predict.goal_pricing.t157_model import (
    SHRINKAGES,
    SIDES,
    _context_features,
    _current_baseline,
    _fit_correction,
)
from zucai.predict.goal_pricing.t157_model import (
    CandidateFold as FormCandidateFold,
)

VARIANTS = ("t164-a", "t164-b")
FORM_MODES = ("goals", "earned", "both")
PERSONNEL_MODES = ("count", "weighted", "lineup")
_REGULARIZATION = (1, 3, 10)
PLAYER_SHRINKAGE_MATCHES = (3, 5, 10)
PLAYER_HALF_LIFE_DAYS = (90, 180, 365)
_FORM_FIELDS = {
    "goals": ("attack_ratio", "defense_ratio", "count"),
    "earned": ("earned_attack_ratio", "earned_defense_ratio", "technical_count"),
}
TURNOVER_FIELDS = (
    "loss_own_attack",
    "loss_other_defense",
    "gain_own_attack",
    "gain_other_defense",
)
_PERSONNEL_FIELDS = {
    "count": ("count_own_attack", "count_other_defense"),
    "weighted": ("weighted_own_attack", "weighted_other_defense"),
    "lineup": (
        "weighted_own_attack",
        "weighted_other_defense",
        "lineup_own_attack",
        "lineup_other_defense",
    ),
}


@dataclass(frozen=True, slots=True)
class Trial:
    variant: str
    shrinkage: int
    opponent_adjusted: bool
    motivation: int
    form_mode: str
    personnel_mode: str
    regularization: int
    player_shrinkage_matches: int = 5
    player_half_life_days: int = 180

    def __post_init__(self):
        if (
            self.variant not in VARIANTS
            or type(self.shrinkage) is not int
            or self.shrinkage not in SHRINKAGES
            or type(self.opponent_adjusted) is not bool
            or type(self.motivation) is not int
            or self.motivation not in range(4)
            or self.form_mode not in FORM_MODES
            or self.personnel_mode not in PERSONNEL_MODES
            or type(self.regularization) not in (int, float)
            or self.regularization not in _REGULARIZATION
            or type(self.player_shrinkage_matches) is not int
            or self.player_shrinkage_matches not in PLAYER_SHRINKAGE_MATCHES
            or type(self.player_half_life_days) is not int
            or self.player_half_life_days not in PLAYER_HALF_LIFE_DAYS
        ):
            raise ValueError("T164 候选配置无效")

    @property
    def families(self):
        return tuple(_FORM_FIELDS) if self.form_mode == "both" else (self.form_mode,)

    @property
    def player_parameters(self):
        return (self.regularization, self.player_shrinkage_matches, self.player_half_life_days)

    @property
    def former_variant(self):
        return "t157-a" if self.variant == "t164-a" else "t157-b"


def _form_values(form):
    windows = [form[side]["windows"] for side in SIDES]
    domestic = form["kind"] == "league"
    reference = [not domestic and form[side]["reference_only"] for side in SIDES]
    result = {}
    for family, (attack, defense, count) in _FORM_FIELDS.items():
        ratios, counts = [], []
        for own, other in (windows, windows[::-1]):
            values = [
                pair[field]
                for size in WINDOWS
                for pair, field in ((own[size], attack), (other[size], defense))
            ]
            ratios.append(
                [np.log(max(value, 1e-8)) if value is not None else 0 for value in values]
            )
            counts.append([side[size][count] / size for side in (own, other) for size in WINDOWS])
        active = ~np.asarray(reference)[:, None]
        result[family] = (np.where(active, ratios, 0.0), np.where(active, counts, 0.0))
    shortage = 1 - min(side[WINDOWS[-1]]["count"] for side in windows) / WINDOWS[-1]
    return result, shortage, domestic, reference


def _form_columns(values, families):
    ratios = [values[family][0] for family in families]
    counts = [values[family][1] for family in families]
    return np.column_stack((*ratios, *counts))


def _known(value):
    return 0.0 if value is None or not np.isfinite(value) else float(value)


def _personnel_columns(mode, counts, evidence, *, use_absences):
    output = []
    for index, own in enumerate(SIDES):
        other = SIDES[1 - index]
        own_evidence = evidence.get(own, {})
        other_evidence = evidence.get(other, {})
        if not use_absences:
            absence = (0.0, 0.0)
        elif mode == "count":
            missed, opponent_missed = counts[index]
            absence = (-_known(missed), _known(opponent_missed))
        else:
            absence = (
                -_known(own_evidence.get("absence_attack")),
                _known(other_evidence.get("absence_defense")),
            )
        lineup = (
            _known(own_evidence.get("lineup_attack_delta")),
            -_known(other_evidence.get("lineup_defense_delta")),
        )
        output.append([*absence, *lineup] if mode == "lineup" else list(absence))
    return output


def _turnover_columns(evidence):
    output = []
    for own, other in (("home", "away"), ("away", "home")):
        own_values, other_values = evidence[own], evidence[other]
        output.append(
            [
                -_known(own_values["loss"]["attack"]),
                _known(other_values["loss"]["defense"]),
                _known(own_values["gain"]["attack"]),
                -_known(other_values["gain"]["defense"]),
            ]
        )
    return output


class CandidateFold(FormCandidateFold):
    """Fit corrections from pregame rows and use the same inputs for archived forecasts."""

    def __init__(
        self,
        rows,
        baseline,
        cutoff,
        schedule,
        zones,
        *,
        technical,
        personnel,
        feature_cache=None,
        turnover=None,
        turnover_config=None,
        turnover_cache_key=None,
        turnover_timings=None,
    ):
        super().__init__(
            rows,
            replace(baseline, absence_factors=None),
            cutoff,
            schedule,
            zones,
            feature_cache=feature_cache,
            form_history=technical,
        )
        self.personnel = personnel
        self._personnel_arrays = {}
        self._target_batch_full = None
        self._target_inputs = {}
        self.turnover = turnover
        self.turnover_config = turnover_config
        self._turnover_cache_key = turnover_cache_key
        self.turnover_timings = {} if turnover_timings is None else turnover_timings
        self._turnover_array = None
        self._use_turnover_strength = turnover is not None and turnover_config["mode"] in (
            "b",
            "ab",
        )

    def _training_form(self, trial):
        key = (trial.shrinkage, trial.opponent_adjusted)
        if key not in self._form_arrays:
            columns = {family: ([], []) for family in _FORM_FIELDS}
            shortages, leagues, references = [], [], []
            for row in self.rows:
                at = row["kickoff_utc"]
                identity = (
                    row["league"],
                    row["home_id"],
                    row["away_id"],
                    at,
                    self.form.prefix_key(at),
                )
                cache_key = ("full_form", key, row["match_id"])
                cached = (
                    self.feature_cache.get(cache_key) if self.feature_cache is not None else None
                )
                if cached is not None and cached[0] == identity:
                    values, shortage, domestic, reference = cached[1]
                else:
                    form = self._form_for(trial, row, at, include_match_ids=False)
                    values, shortage, domestic, reference = _form_values(form)
                    if self.feature_cache is not None:
                        self.feature_cache[cache_key] = (
                            identity,
                            (values, shortage, domestic, reference),
                        )
                for family, slots in columns.items():
                    for store, value in zip(slots, values[family], strict=True):
                        store.extend(value)
                shortages.extend((shortage, shortage))
                leagues.extend((domestic, domestic))
                references.extend(reference)
            self._form_arrays[key] = (
                {
                    family: tuple(np.asarray(slot) for slot in slots)
                    for family, slots in columns.items()
                },
                np.asarray(shortages),
                np.asarray(leagues),
                np.asarray(references),
            )
        values, shortages, leagues, references = self._form_arrays[key]
        return _form_columns(values, trial.families), shortages, leagues, references

    def _personnel(self, row, at, trial):
        return self.personnel.features(
            row,
            at,
            self.rows,
            regularization=trial.regularization,
            half_life_days=trial.player_half_life_days,
            shrinkage_minutes=90 * trial.player_shrinkage_matches,
        )

    def _training_personnel(self, trial):
        key = (trial.personnel_mode, trial.player_parameters)
        if key not in self._personnel_arrays:
            values = []
            first_possible = getattr(
                self.personnel, "first_strength_cutoff", self.rows[0]["kickoff_utc"]
            )
            for row in self.rows:
                at = utc(row["kickoff_utc"])
                if trial.personnel_mode != "count" and (
                    first_possible is None or at < first_possible
                ):
                    values.extend([[0.0] * len(_PERSONNEL_FIELDS[trial.personnel_mode])] * 2)
                    continue
                counts = _absence_values(row, at)
                evidence = {}
                if trial.personnel_mode != "count":
                    person_key = (
                        "personnel",
                        trial.player_parameters,
                        row["match_id"],
                        row["home_id"],
                        row["away_id"],
                        at,
                    )
                    evidence = (
                        self.feature_cache.get(person_key)
                        if self.feature_cache is not None
                        else None
                    )
                    if evidence is None:
                        evidence = self._personnel(row, at, trial)
                        if self.feature_cache is not None:
                            self.feature_cache[person_key] = evidence
                values.extend(
                    _personnel_columns(trial.personnel_mode, counts, evidence, use_absences=True)
                )
            self._personnel_arrays[key] = np.asarray(values)
        return self._personnel_arrays[key]

    def _training_turnover(self):
        if self._turnover_array is None:
            started = perf_counter()
            values = []
            for row in self.rows:
                at = utc(row["kickoff_utc"])
                key = (
                    "turnover_strength",
                    self._turnover_cache_key,
                    row["match_id"],
                    row["home_id"],
                    row["away_id"],
                    at,
                )
                columns = self.feature_cache.get(key) if self.feature_cache is not None else None
                if columns is None:
                    columns = _turnover_columns(self.turnover.features(row, at, evidence=False))
                    if self.feature_cache is not None:
                        self.feature_cache[key] = columns
                values.extend(columns)
            self._turnover_array = np.asarray(values)
            self.turnover_timings["training_transfers"] = perf_counter() - started
        return self._turnover_array

    def fit(self, trial):
        if trial not in self._fit:
            form, shortages, league, references = self._training_form(trial)
            columns = [
                form,
                self._training_context(trial.motivation, references),
                self._training_personnel(trial),
            ]
            positive = len(_PERSONNEL_FIELDS[trial.personnel_mode])
            if self._use_turnover_strength:
                columns.append(self._training_turnover())
                positive += len(TURNOVER_FIELDS)
            features = np.column_stack(columns)
            base, strength, offset, weights, truth = self._training_baseline()
            if trial.variant == "t164-a":
                offset = base
            self._fit[trial] = {
                domestic: _fit_correction(
                    features[pick],
                    truth[pick],
                    weights[pick],
                    offset[pick],
                    strength[pick],
                    shortages[pick],
                    variant=trial.former_variant,
                    league=domestic,
                    ratio_columns=2 * len(WINDOWS) * len(trial.families),
                    form_columns=form.shape[1],
                    positive_tail=positive,
                )
                for domestic, pick in ((True, league), (False, ~league))
                if pick.any()
            }
        return self._fit[trial]

    def _trial_receipt(self, trial, part):
        if part is None:
            return {"fallback": "no_training_for_scope"}
        width = 2 * len(WINDOWS)
        counts_start = width * len(trial.families)
        personnel_fields = _PERSONNEL_FIELDS[trial.personnel_mode]
        turnover_width = len(TURNOVER_FIELDS) if self._use_turnover_strength else 0
        personnel_end = len(part.slopes) - turnover_width
        result = {
            "baseline_offset_coefficient": int(trial.variant == "t164-b"),
            "form_ratios": {
                name: part.slopes[width * i : width * (i + 1)].tolist()
                for i, name in enumerate(trial.families)
            },
            "form_counts": {
                name: part.slopes[
                    counts_start + width * i : counts_start + width * (i + 1)
                ].tolist()
                for i, name in enumerate(trial.families)
            },
            "reference_full_coefficient": part.reference,
            "reference_shortage_coefficient": part.shortage_bonus,
            "personnel": dict(
                zip(
                    personnel_fields,
                    part.slopes[personnel_end - len(personnel_fields) : personnel_end].tolist(),
                    strict=True,
                )
            ),
        }
        if self._use_turnover_strength:
            result["turnover"] = dict(
                zip(TURNOVER_FIELDS, part.slopes[personnel_end:].tolist(), strict=True)
            )
        return result

    def coefficients(self, trial):
        return {
            ("league" if scope else "nonleague"): self._trial_receipt(trial, part)
            for scope, part in self.fit(trial).items()
        }

    def _inputs(self, trial, targets, *, all_evidence):
        if targets is not self._target_batch_full:
            self._target_batch_full = targets
            self._target_inputs.clear()
        key = (
            trial.shrinkage,
            trial.opponent_adjusted,
            trial.player_parameters,
            3 if all_evidence else trial.motivation,
            all_evidence or trial.personnel_mode != "count",
            self.turnover is not None and all_evidence,
        )
        if key not in self._target_inputs:
            rows = []
            for row in targets:
                at = min(self.cutoff, utc(row["kickoff_utc"]))
                form = self._form_for(trial, row, at)
                motive = self._motivation(row, at, key[3], form)
                people = self._personnel(row, at, trial) if key[4] else {}
                entry = {"form": form, "motivation": motive, "personnel": people}
                if self.turnover is not None and (all_evidence or self._use_turnover_strength):
                    threshold = self.turnover_config["threshold"] if all_evidence else None
                    discount = (
                        self.turnover_config["discount"]
                        if all_evidence and self.turnover_config["mode"] in ("a", "ab")
                        else 1
                    )
                    entry["turnover"] = self.turnover.features(
                        row, at, threshold=threshold, discount=discount, evidence=all_evidence
                    )
                rows.append(entry)
            self._target_inputs[key] = rows
        return self._target_inputs[key]

    def inputs(self, trial, fixtures):
        return self._inputs(trial, fixtures, all_evidence=True)

    def _matrices(self, trial, targets, *, retain_evidence=False, use_absences=True):
        fitted = self.fit(trial)
        inputs = self._inputs(trial, targets, all_evidence=retain_evidence)
        for row, entry in zip(targets, inputs, strict=True):
            at = min(self.cutoff, utc(row["kickoff_utc"]))
            form, shortage, domestic, reference = _form_values(entry["form"])
            columns = [
                _form_columns(form, trial.families),
                _context_features(row, entry["motivation"], trial.motivation, reference),
                _personnel_columns(
                    trial.personnel_mode,
                    _absence_values(row, at),
                    entry["personnel"],
                    use_absences=use_absences,
                ),
            ]
            if self._use_turnover_strength:
                columns.append(_turnover_columns(entry["turnover"]))
            features = np.column_stack(columns)
            level, base, strength, offset = _current_baseline(self.baseline, row)
            part = fitted.get(domestic)
            if part is None:
                matrix = self.baseline.predict_score_matrix(row)
            else:
                if trial.variant == "t164-a":
                    offset = base
                rates = np.exp(
                    np.clip(offset + part.changes(features, strength, shortage), -40, 35)
                )
                matrix = score_matrix(
                    *rates,
                    league_mean=np.exp(level),
                    dispersion=self.baseline.dispersion,
                    rho=self.baseline.rho,
                )
            yield matrix, domestic, entry, part

    def predict(self, trial, targets, *, use_absences=True):
        matrices = self._matrices(trial, targets, retain_evidence=True, use_absences=use_absences)
        output = []
        for row, (matrix, domestic, entry, part) in zip(targets, matrices, strict=True):
            share, probabilities = self._probabilities(matrix, row)
            turnover = entry.get("turnover")
            if turnover is not None:
                entry = {key: value for key, value in entry.items() if key != "turnover"}
            output.append(
                {
                    "score_matrix": matrix.tolist(),
                    "expected_home_goals": float(matrix.sum(axis=1) @ np.arange(matrix.shape[0])),
                    "expected_away_goals": float(matrix.sum(axis=0) @ np.arange(matrix.shape[1])),
                    "probabilities": probabilities,
                    "half_share": share,
                    "form_scope": "league" if domestic else "nonleague",
                    "level_change": entry["form"]["promoted_or_relegated"],
                    "t164_inputs": entry,
                    "t164_fit": self._trial_receipt(trial, part),
                    **({"t170_inputs": turnover} if turnover is not None else {}),
                }
            )
        return output
