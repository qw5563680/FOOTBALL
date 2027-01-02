"""Full, point-in-time goal-pricing candidates shared by replay and daily inference."""

from array import array
from collections import OrderedDict
from dataclasses import asdict, dataclass, replace
from functools import cached_property

import numpy as np
import pandas as pd

from zucai.predict.base import utc
from zucai.predict.goal_pricing.absence_history import BACKFILL_SOURCES
from zucai.predict.goal_pricing.model import _absence_values, at_home, score_matrix
from zucai.predict.goal_pricing.same_level_form import WINDOWS
from zucai.predict.goal_pricing.t157_model import (
    SHRINKAGES,
    SIDES,
    _current_baseline,
    _fit_correction,
)
from zucai.predict.goal_pricing.t157_model import (
    CandidateFold as FormCandidateFold,
)
from zucai.predict.goal_pricing.t275_draws import DrawHistory
from zucai.predict.goal_pricing.version_parameters import EXTRAS

VARIANTS = ("t164-a", "t164-b")
FORM_MODES = ("goals", "earned", "both")
PERSONNEL_MODES = ("count", "weighted", "lineup", "expected")
_REGULARIZATION = (1, 3, 10)
PLAYER_SHRINKAGE_MATCHES = (3, 5, 10)
PLAYER_HALF_LIFE_DAYS = (90, 180, 365)
_FORM_FIELDS = {
    "goals": ("attack_ratio", "defense_ratio", "count"),
    "earned": ("earned_attack_ratio", "earned_defense_ratio", "technical_count"),
}
_PERSONNEL_FIELDS = {
    "count": ("count_own_attack", "count_other_defense"),
    "expected": ("expected_own_attack", "expected_other_defense"),
    "weighted": ("weighted_own_attack", "weighted_other_defense"),
    "lineup": (
        "weighted_own_attack",
        "weighted_other_defense",
        "lineup_own_attack",
        "lineup_other_defense",
    ),
}
# Across folds keep two or more player configurations independently of form entries.
MAX_PERSONNEL_CACHE_ENTRIES = 250_000
_TRAINING_INPUTS = (
    "absence_attack",
    "absence_defense",
    "absence_unseen_players_n",
    "lineup_attack_delta",
    "lineup_defense_delta",
)
_FULL_COUNTS = ("count_own_attack", "count_other_defense")
_FULL_KNOWN = ("absence_own_known", "absence_other_known")
_FULL_UNSEEN = ("absence_own_unseen", "absence_other_unseen")
_FULL_WEIGHTED_KNOWN = ("weighted_own_known", "weighted_other_known")
_FULL_LINEUP_KNOWN = ("lineup_own_known", "lineup_other_known")
# "roster" only helps to guess the eleven and has no column of its own.
_EXTRA_VALUES = (
    "recent_attack",
    "recent_defense",
    "today_attack",
    "today_defense",
    "defenders",
    "forwards",
    "cancelled_for",
    "cancelled_against",
    "absent_minutes",
    "left_minutes",
    "joined_minutes",
)
# What a forecast reads instead when it must ignore today's absence list.
_NOMINAL = {
    "today_attack": "nominal_attack",
    "today_defense": "nominal_defense",
    "joined_minutes": "nominal_joined_minutes",
}
# Each entry reads one side's value: whose, which, and the sign that should raise own goals.
_EXTRA_COLUMNS = {
    "on_pitch": (
        ("own", "recent_attack", 1),
        ("other", "recent_defense", -1),
        ("own", "today_attack", 1),
        ("other", "today_defense", -1),
    ),
    "shape": (
        ("own", "defenders", 0),
        ("own", "forwards", 0),
        ("other", "defenders", 0),
        ("other", "forwards", 0),
    ),
    "video": (("own", "cancelled_for", 0), ("other", "cancelled_against", 0)),
    "absent_minutes": (("own", "absent_minutes", -1), ("other", "absent_minutes", 1)),
    "transfers": (
        ("own", "left_minutes", -1),
        ("other", "left_minutes", 1),
        ("own", "joined_minutes", 1),
        ("other", "joined_minutes", -1),
    ),
}
_MINUTES = ("own_absent_minutes", "other_absent_minutes")
# One number for both sides: what it does to all goals, and to those of the side at home.
# It needs no flag. An unknown referee reads zero, and whether a page names him says nothing.
_REFEREE = ("referee_goals", "referee_home")
# How far each attack leans towards the first half, and how far those who meet this defense do.
# They need no flag either. Without measured halves a side reads zero, like an even one.
_HALVES = ("own_first_half", "other_first_half")
# Who plays this match, who misses it and who referees it. Cups, European and national matches
# with a roster are far too few to learn it from, so they borrow what the leagues teach.
_LEAGUE_TAUGHT = {
    *_REFEREE,
    *_HALVES,
    *_FULL_KNOWN,
    *_FULL_LINEUP_KNOWN,
    *_PERSONNEL_FIELDS["expected"],
    *(
        name + flag
        for name in ("own_today_attack", "other_today_defense", *_MINUTES)
        for flag in ("", "_known")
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
    # Pre-T150 frozen configurations have no switch and retain their original design.
    use_absence_counts: bool = True
    # Pre-T269 configurations have no switch either. They widened every gap a second time.
    widen: bool = True
    # Pre-T275 configurations leave the score table unchanged.
    draws: bool = False
    # Configurations frozen before T263 have none of these.
    extras: tuple = ()

    def __post_init__(self):
        object.__setattr__(self, "extras", tuple(self.extras))
        if (
            self.variant not in VARIANTS
            or type(self.shrinkage) is not int
            or self.shrinkage not in SHRINKAGES
            or type(self.opponent_adjusted) is not bool
            or type(self.motivation) is not int
            or self.motivation not in range(4)
            or self.form_mode not in FORM_MODES
            or self.personnel_mode not in PERSONNEL_MODES
            or type(self.use_absence_counts) is not bool
            or type(self.widen) is not bool
            or type(self.draws) is not bool
            or (self.use_absence_counts and self.personnel_mode == "expected")
            or (not self.use_absence_counts and self.personnel_mode == "count")
            or type(self.regularization) not in (int, float)
            or self.regularization not in _REGULARIZATION
            or type(self.player_shrinkage_matches) is not int
            or self.player_shrinkage_matches not in PLAYER_SHRINKAGE_MATCHES
            or type(self.player_half_life_days) is not int
            or self.player_half_life_days not in PLAYER_HALF_LIFE_DAYS
            or self.extras != tuple(item for item in EXTRAS if item in self.extras)
            or (self.extras and self.personnel_mode != "expected")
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


def _form_values(form, *, full=False):
    windows = [form[side]["windows"] for side in SIDES]
    domestic = form["kind"] == "league"
    reference = [not domestic and form[side]["reference_only"] for side in SIDES]
    result = {}
    for family, (attack, defense, count) in _FORM_FIELDS.items():
        ratios, counts, unknown = [], [], []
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
            if full:
                observed = "earned_count" if family == "earned" else "count"
                unknown.append(
                    [
                        float(pair[field] is None or pair[observed] == 0)
                        for size in WINDOWS
                        for pair, field in ((own[size], attack), (other[size], defense))
                    ]
                )
        active = ~np.asarray(reference)[:, None]
        result[family] = (np.where(active, ratios, 0.0), np.where(active, counts, 0.0))
        if full:
            result[family] = (*result[family], np.where(active, unknown, 0.0))
    shortage = 1 - min(side[WINDOWS[-1]]["count"] for side in windows) / WINDOWS[-1]
    return result, shortage, domestic, reference


def _form_columns(values, families):
    ratios = [values[family][0] for family in families]
    counts = [values[family][1] for family in families]
    unknown = [values[family][2] for family in families if len(values[family]) == 3]
    return np.column_stack((*ratios, *counts, *unknown))


def _personnel_columns(mode, counts, evidence, *, use_absences):
    def known(value):
        return 0.0 if value is None or not np.isfinite(value) else float(value)

    output = []
    for index, own in enumerate(SIDES):
        other = SIDES[1 - index]
        own_evidence = evidence.get(own, {})
        other_evidence = evidence.get(other, {})
        if not use_absences:
            absence = (0.0, 0.0)
        elif mode == "count":
            missed, opponent_missed = counts[index]
            absence = (-known(missed), known(opponent_missed))
        else:
            absence = (
                -known(own_evidence.get("absence_attack")),
                known(other_evidence.get("absence_defense")),
            )
        lineup = (
            known(own_evidence.get("lineup_attack_delta")),
            -known(other_evidence.get("lineup_defense_delta")),
        )
        output.append([*absence, *lineup] if mode == "lineup" else list(absence))
    return output


def _extra_columns(trial):
    return tuple(column for item in trial.extras for column in _EXTRA_COLUMNS.get(item, ()))


def _full_personnel_fields(trial):
    """Flags and free values first, then the signals that may only push one way."""
    mode = trial.personnel_mode
    if mode == "expected":
        columns = [(f"{who}_{name}", sign) for who, name, sign in _extra_columns(trial)]
        free = tuple(f"{name}_known" for name, _ in columns)
        free += tuple(name for name, sign in columns if not sign)
        signed = tuple(name for name, sign in columns if sign)
        free = _FULL_KNOWN + _FULL_LINEUP_KNOWN + free
        if "halves" in trial.extras:
            free = _HALVES + free
        if "referee" in trial.extras:
            free = _REFEREE + free
        return free, _PERSONNEL_FIELDS[mode] + signed
    unknown = _FULL_KNOWN
    if mode != "count":
        unknown += _FULL_UNSEEN + _FULL_WEIGHTED_KNOWN
    if mode == "lineup":
        unknown += _FULL_LINEUP_KNOWN
    signals = (_FULL_COUNTS if trial.use_absence_counts else ()) + (
        _PERSONNEL_FIELDS[mode] if mode != "count" else ()
    )
    return unknown, signals


def _full_absence_counts(row, at, *, training):
    """Keep the fit and prediction clocks strict except for marked display-only targets."""
    clean = {}
    kickoff = utc(row["kickoff_utc"])
    for side in SIDES:
        key = f"{side}_absence"
        item = row.get(key) or {}
        stamp = item.get("captured_utc")
        available = item.get("available_utc")
        if pd.isna(available):
            continue
        known = utc(available)
        source = item.get("source")
        if training and source in BACKFILL_SOURCES:
            usable = known < at
        elif not training and row.get("later_absences") is True:
            usable = True
        elif source != "captured" or pd.isna(stamp):
            continue
        else:
            visible_at = max(utc(stamp), known)
            usable = visible_at < at if training else visible_at <= at and visible_at < kickoff
        if usable:
            clean[key] = item
    return _absence_values(clean)


def _extra_values(slot, absences=True):
    values = slot.get("extras")
    if isinstance(values, dict):
        names = _EXTRA_VALUES
        if not absences:
            names = (_NOMINAL.get(name, name) for name in names)
        values = map(values.get, names)
        return [np.nan if value is None else value for value in values]
    return [np.nan] * len(_EXTRA_VALUES) if values is None else values


def _full_extra_columns(columns, own, other, *, guessed, absences, listed):
    """This match's eleven needs a guess and its missing men a roster; the rest need neither."""
    sides = {
        who: dict(zip(_EXTRA_VALUES, _extra_values(slot, absences), strict=True))
        for who, slot in (("own", own), ("other", other))
    }
    flags, free, signed = [], [], []
    for who, name, sign in columns:
        value = sides[who][name]
        known = bool(np.isfinite(value)) and (guessed or not name.startswith("today"))
        known = known and (listed[who] or name != "absent_minutes")
        flags.append(float(known))
        (signed if sign else free).append((sign or 1) * float(value) if known else 0.0)
    return [*flags, *free], signed


def _against_usual(trial, columns, usual=None):
    """Every roster misses someone. Only more or fewer than the usual listed side says anything."""
    fields = sum(_full_personnel_fields(trial), ())
    columns = np.asarray(columns, dtype=float)
    own, other = map(fields.index, _MINUTES)
    own_known, other_known = (fields.index(f"{name}_known") for name in _MINUTES)
    if usual is None:
        listed = columns[:, own_known] == 1
        usual = -float(columns[listed, own].mean()) if listed.any() else 0.0
    columns[:, own] += usual * columns[:, own_known]
    columns[:, other] -= usual * columns[:, other_known]
    return columns, usual


def _league_taught(trial):
    """Places, counted from the last column, of the slopes the other half borrows."""
    # Versions frozen before T263 go on learning each half alone.
    if not trial.extras:
        return []
    fields = sum(_full_personnel_fields(trial), ())
    return [i - len(fields) for i, name in enumerate(fields) if name in _LEAGUE_TAUGHT]


def _full_personnel_columns(
    trial,
    counts,
    evidence,
    *,
    use_absences,
    disabled,
    referee=(0.0, 0.0),
    halves=((0.0, 0.0), (0.0, 0.0)),
):
    mode = trial.personnel_mode
    absent = trial.use_absence_counts and use_absences and "absence_count" not in disabled
    weighted = use_absences and not {"weighted_absence", "player_strength"} & disabled
    lineup = not {"lineup_strength", "player_strength"} & disabled
    if mode == "expected":
        # Roster presence and XI availability are reported separately. The owner
        # requires both regression flags to be gated by the same usable-side mask.
        rows = []
        for i, side in enumerate(SIDES):
            own, other = (evidence.get(team, {}) for team in (side, SIDES[1 - i]))
            values = (own.get("lineup_attack_delta"), other.get("lineup_defense_delta"))
            used = [
                float(weighted and lineup and np.isfinite(count) and value is not None)
                for count, value in zip(counts[i], values, strict=True)
            ]
            # Without a roster both predictions read the same guess, so they stay identical.
            free, signed = _full_extra_columns(
                _extra_columns(trial),
                own,
                other,
                guessed=lineup and "weighted_absence" not in disabled,
                absences=use_absences,
                listed={
                    who: use_absences and "weighted_absence" not in disabled and np.isfinite(count)
                    for who, count in zip(("own", "other"), counts[i], strict=True)
                },
            )
            # One man for both sides. What he does for the side at home he takes from the other.
            strictness, lean = referee
            rows.append(
                [
                    *([strictness, -lean if i else lean] if "referee" in trial.extras else ()),
                    *((halves[i][0], halves[1 - i][1]) if "halves" in trial.extras else ()),
                    *used,
                    *used,
                    *free,
                    values[0] if used[0] else 0.0,
                    -values[1] if used[1] else 0.0,
                    *signed,
                ]
            )
        return rows
    signals = _personnel_columns(mode, counts, evidence, use_absences=weighted)
    raw_counts = (
        _personnel_columns("count", counts, evidence, use_absences=absent)
        if trial.use_absence_counts
        else ((), ())
    )
    output = []
    for i, side in enumerate(SIDES):
        other = SIDES[1 - i]
        known = [
            float(np.isfinite(value) and (absent or (weighted and mode != "count")))
            for value in counts[i]
        ]
        if mode != "count":
            known.extend(
                float(
                    (evidence.get(team, {}).get("absence_unseen_players_n") or 0) if weighted else 0
                )
                for team in (side, other)
            )
            known.extend(
                (
                    float(weighted and evidence.get(side, {}).get("absence_attack") is not None),
                    float(weighted and evidence.get(other, {}).get("absence_defense") is not None),
                )
            )
        if mode == "lineup":
            known.extend(
                (
                    float(lineup and evidence.get(side, {}).get("lineup_attack_delta") is not None),
                    float(
                        lineup and evidence.get(other, {}).get("lineup_defense_delta") is not None
                    ),
                )
            )
            if not lineup:
                signals[i][-2:] = (0.0, 0.0)
        output.append([*known, *raw_counts[i], *(signals[i] if mode != "count" else ())])
    return output


def _roster_version(cell):
    if not cell:
        return None
    return (
        cell.get("source"),
        cell.get("available_utc"),
        cell.get("receipt_sha256"),
        cell.get("raw_sha256"),
        cell.get("provider_fixture_id"),
        cell.get("missing_n"),
    )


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
        training_parameters=None,
        full_profile=False,
        captured_training_only=False,
        disabled_features=(),
        official=None,
    ):
        super().__init__(
            rows,
            replace(baseline, absence_factors=None),
            cutoff,
            schedule,
            zones,
            feature_cache=feature_cache,
            form_history=technical,
            training_parameters=training_parameters,
            full_context=full_profile,
            disabled_features=disabled_features,
            official=official,
        )
        self.full_profile = full_profile
        self.captured_training_only = captured_training_only
        self.personnel = personnel
        self._personnel_arrays = {}
        self._usual_absent_minutes = {}
        self._training_player_absence_counts = {}
        self.personnel_cache_hits = 0
        self.personnel_cache_misses = 0
        self._personnel_cache = (
            feature_cache.setdefault("personnel_lru", OrderedDict())
            if full_profile and feature_cache is not None
            else None
        )
        self._target_batch_full = None
        self._target_inputs = {}
        self._training_rates, self._draw_factors = {}, {}

    def _training_form(self, trial):
        key = (trial.shrinkage, trial.opponent_adjusted)
        if key not in self._form_arrays:
            columns = {
                family: tuple([] for _ in range(2 + int(self.full_profile)))
                for family in _FORM_FIELDS
            }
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
                    values, shortage, domestic, reference = _form_values(
                        form, full=self.full_profile
                    )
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

    def _personnel(self, row, at, trial, *, training=False):
        roster = {}
        if self.full_profile and training:
            roster = {
                "training_cutoff": self.cutoff,
                "captured_training_only": self.captured_training_only,
            }
        elif self.full_profile and "absence_roster" in row:
            counts = _full_absence_counts(row, at, training=False)[0]
            roster = {
                "absence_roster": {
                    side: row["absence_roster"].get(side) if np.isfinite(count) else None
                    for side, count in zip(SIDES, counts, strict=True)
                }
            }
        if trial.personnel_mode == "expected":
            if not self.full_profile:
                raise ValueError("猜首发需要最终版指标")
            roster.update(
                expected_cutoff=self.cutoff, captured_training_only=self.captured_training_only
            )
            if trial.extras:
                roster["extras"] = trial.extras
        return self.personnel.features(
            row,
            at,
            self.rows,
            regularization=trial.regularization,
            half_life_days=trial.player_half_life_days,
            shrinkage_minutes=90 * trial.player_shrinkage_matches,
            **roster,
        )

    @cached_property
    def referees(self):
        """Who refereed what, as known at this cutoff. Every trial reads the same answer."""
        return self.personnel.referees(self.rows, self.cutoff)

    @cached_property
    def halves(self):
        """Who leaned towards the first half, as known at this cutoff and as of each match."""
        return self.personnel.halves(self.rows, self.cutoff, self.form)

    def _personnel_columns(
        self,
        trial,
        row,
        at,
        evidence,
        *,
        use_absences,
        training=False,
        strictness=0.0,
        halves=((0.0, 0.0), (0.0, 0.0)),
    ):
        if self.full_profile:
            first, second = at_home(row)
            columns = _full_personnel_columns(
                trial,
                _full_absence_counts(row, at, training=training),
                evidence,
                use_absences=use_absences,
                disabled=self.disabled_features,
                referee=(strictness, strictness * (first - second)),
                halves=halves,
            )
            if "absent_minutes" in trial.extras and not training:
                columns, _ = _against_usual(trial, columns, self.usual_absent_minutes(trial))
            return columns
        return _personnel_columns(
            trial.personnel_mode, _absence_values(row, at), evidence, use_absences=use_absences
        )

    def _training_evidence(self, trial, row, at):
        key = (
            "personnel",
            trial.personnel_mode == "expected",
            trial.player_parameters,
            row["match_id"],
            row["home_id"],
            row["away_id"],
            at,
        )
        if not self.full_profile:
            if self.feature_cache is None:
                return self._personnel(row, at, trial, training=True)
            if key not in self.feature_cache:
                self.feature_cache[key] = self._personnel(row, at, trial, training=True)
            return self.feature_cache[key]

        cache = self._personnel_cache
        if cache is not None:
            # Match identity fixes the historical team and lineup lookup.
            # Backfill and daily rosters can replace one another independently
            # on either side. A boolean for "some roster visible" is insufficient.
            expected = trial.personnel_mode == "expected"
            key += (
                self.captured_training_only,
                row["league"],
                row.get("member_ids", ()),
                row.get("result_equivalents", ()),
                *(_roster_version(row.get(side + "_absence")) for side in SIDES),
            )
            if expected:
                reader = self.personnel.lineups(
                    self.rows,
                    self.cutoff,
                    trial.regularization,
                    trial.player_half_life_days,
                    90 * trial.player_shrinkage_matches,
                    self.captured_training_only,
                    trial.extras,
                )
                key += (reader.history_key(at),)
                if trial.extras:
                    marked = self.personnel.venues is not None
                    moved = "transfers" in trial.extras
                    key += ("extras", "roster" in trial.extras, moved, marked)
            if key in cache:
                cache.move_to_end(key)
                self.personnel_cache_hits += 1
                evidence, month = cache[key]
                if month is not None and month not in reader.models:
                    reader.models_at(month)
                return evidence
        self.personnel_cache_misses += 1
        evidence = self._personnel(row, at, trial, training=True)
        if cache is None:
            return evidence
        # Never retain the full player list and its evidence for each fold/setting.
        compact = {}
        for side, slot in evidence.items():
            compact[side] = {
                **{field: slot.get(field) for field in _TRAINING_INPUTS},
                "absence_players_n": slot.get("absence_players_n"),
                "absence_evidence": {"source": (slot.get("absence_evidence") or {}).get("source")},
            }
            if trial.extras:
                compact[side]["extras"] = array("d", _extra_values(slot))
        month = None
        if expected and any(not x["lineup_official"] for x in evidence.values()):
            month = at.normalize().replace(day=1)
        cache[key] = compact, month
        if len(cache) > MAX_PERSONNEL_CACHE_ENTRIES:
            cache.popitem(last=False)
        return compact

    def _training_personnel(self, trial):
        key = (
            trial.personnel_mode,
            trial.player_parameters,
            trial.use_absence_counts,
            trial.extras,
        )
        if key not in self._personnel_arrays:
            values = []
            roster_counts = dict(captured=0, backfilled=0)
            first_possible = getattr(
                self.personnel, "first_strength_cutoff", self.rows[0]["kickoff_utc"]
            )
            referees = np.zeros(len(self.rows))
            if "referee" in trial.extras:
                referees = self.referees.training
            halves = np.zeros((len(self.rows), 2, 2))
            if "halves" in trial.extras:
                halves = self.halves.training
            for row, strictness, leans in zip(self.rows, referees, halves, strict=True):
                at = utc(row["kickoff_utc"])
                has_personnel = trial.personnel_mode != "count" and not (
                    first_possible is None or at < first_possible
                )
                if not self.full_profile and trial.personnel_mode != "count" and not has_personnel:
                    values.extend([[0.0] * len(_PERSONNEL_FIELDS[trial.personnel_mode])] * 2)
                    continue
                evidence = {}
                if has_personnel:
                    evidence = self._training_evidence(trial, row, at)
                    if self.full_profile:
                        for side in SIDES:
                            slot = evidence.get(side) or {}
                            source = (slot.get("absence_evidence") or {}).get("source")
                            if source in BACKFILL_SOURCES:
                                source = "backfilled"
                            if source in roster_counts and (
                                slot.get("lineup_attack_delta") is not None
                                if trial.personnel_mode == "expected"
                                else slot.get("absence_attack") is not None
                                and slot.get("absence_defense") is not None
                            ):
                                roster_counts[source] += 1
                values.extend(
                    self._personnel_columns(
                        trial,
                        row,
                        self.cutoff if self.full_profile else at,
                        evidence,
                        use_absences=True,
                        training=True,
                        strictness=strictness,
                        halves=leans,
                    )
                )
            if "absent_minutes" in trial.extras:
                values, self._usual_absent_minutes[key] = _against_usual(trial, values)
            self._personnel_arrays[key] = np.asarray(values)
            if self.full_profile and trial.personnel_mode != "count":
                self._training_player_absence_counts[key] = roster_counts
        return self._personnel_arrays[key]

    def usual_absent_minutes(self, trial):
        """What a listed side misses on average in the rows this fold learns from."""
        self._training_personnel(trial)
        return self._usual_absent_minutes[
            trial.personnel_mode, trial.player_parameters, trial.use_absence_counts, trial.extras
        ]

    def training_player_absence_counts(self, trial):
        """Return the counted roster sources for this fitted personnel configuration."""
        return self._training_player_absence_counts.get(
            (
                trial.personnel_mode,
                trial.player_parameters,
                trial.use_absence_counts,
                trial.extras,
            )
        )

    def fit(self, trial):
        # The switches only change how fitted rates are priced. Every setting shares one fit.
        trial = replace(trial, widen=True, draws=False)
        if trial not in self._fit:
            form, shortages, league, references = self._training_form(trial)
            features = np.column_stack(
                (
                    form,
                    self._training_context(trial.motivation, references),
                    self._training_personnel(trial),
                )
            )
            base, strength, offset, weights, truth = self._training_baseline()
            if trial.variant == "t164-a":
                offset = base
            ratio_count = 2 * len(WINDOWS) * len(trial.families)
            positive_personnel = (
                _full_personnel_fields(trial)[1]
                if self.full_profile
                else _PERSONNEL_FIELDS[trial.personnel_mode]
            )
            taught, fitted = _league_taught(trial), {}
            for domestic, pick in ((True, league), (False, ~league)):
                if not pick.any():
                    continue
                design, start = features[pick], offset[pick]
                if borrows := bool(taught) and not domestic:
                    lent = fitted[True].slopes[taught] if fitted else np.zeros(len(taught))
                    start = start + design[:, taught] @ lent
                    design[:, taught] = 0
                fitted[domestic] = part = _fit_correction(
                    design,
                    truth[pick],
                    weights[pick],
                    start,
                    strength[pick],
                    shortages[pick],
                    variant=trial.former_variant,
                    league=domestic,
                    ratio_columns=ratio_count,
                    form_columns=2 * ratio_count,
                    positive_tail=len(positive_personnel),
                )
                if borrows:
                    part.slopes[taught] = lent
            self._fit[trial] = fitted
            rates = offset.copy()
            for domestic, part in fitted.items():
                pick = league == domestic
                rates[pick] += part.changes(features[pick], strength[pick], shortages[pick])
            self._training_rates[trial] = np.clip(rates, -40, 35).reshape(-1, 2)
        return self._fit[trial]

    @cached_property
    def _draw_history(self):
        *_, weights, truth = self._training_baseline()
        return DrawHistory(
            self.rows,
            truth.reshape(-1, 2),
            weights[::2],
            [_current_baseline(self.baseline, row)[0] for row in self.rows],
            self.official,
            self.schedule,
        )

    def draw_factors(self, trial):
        if trial not in self._draw_factors:
            self.fit(trial)
            self._draw_factors[trial] = self._draw_history.factors(
                self._training_rates[replace(trial, widen=True, draws=False)],
                dispersion=self.baseline.dispersion if trial.widen else 1.0,
                rho=self.baseline.rho,
            )
        return self._draw_factors[trial]

    def _trial_receipt(self, trial, part):
        if part is None:
            return {"fallback": "no_training_for_scope"}
        width = 2 * len(WINDOWS)
        counts_start = width * len(trial.families)
        fields = (
            sum(_full_personnel_fields(trial), ())
            if self.full_profile
            else _PERSONNEL_FIELDS[trial.personnel_mode]
        )
        usual = {}
        if "absent_minutes" in trial.extras:
            usual = {"usual_absent_minutes": self.usual_absent_minutes(trial)}
        receipt = {
            **usual,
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
                    fields,
                    part.slopes[-len(fields) :].tolist(),
                    strict=True,
                )
            ),
        }
        if trial.draws:
            receipt["draw_factors"] = asdict(self.draw_factors(trial))
        return receipt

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
            trial.personnel_mode == "expected",
            bool(trial.extras),
            "roster" in trial.extras,
            "transfers" in trial.extras,
            "referee" in trial.extras,
            "halves" in trial.extras,
            "absent_minutes" in trial.extras,
        )
        if key not in self._target_inputs:
            rows = []
            for row in targets:
                at = min(self.cutoff, utc(row["kickoff_utc"]))
                form = self._form_for(trial, row, at)
                motive = self._motivation(row, at, key[3], form)
                people = self._personnel(row, at, trial) if key[4] else {}
                if trial.extras and not key[-1]:
                    # The guess is shared. A version without this input shows what it always did.
                    for slot in people.values():
                        del slot["extras"]["absent_minutes"]
                entry = {"form": form, "motivation": motive, "personnel": people}
                if "referee" in trial.extras:
                    entry["referee"] = self.referees.evidence(row)
                if "halves" in trial.extras:
                    entry["halves"] = self.halves.evidence(row)
                if self.full_profile and all_evidence:
                    counts = _full_absence_counts(row, at, training=False)[0]
                    entry.update(
                        absence={
                            side: {
                                "known": bool(np.isfinite(count)),
                                "missing_n": int(count) if np.isfinite(count) else None,
                            }
                            for side, count in zip(SIDES, counts, strict=True)
                        },
                        coach={
                            side: (row.get(f"{side}_context") or {}).get("coach_state", "unknown")
                            for side in SIDES
                        },
                        neutral_venue=bool(row.get("neutral_venue")),
                    )
                    if row.get("away_ground"):
                        entry["away_ground"] = True
                rows.append(entry)
            self._target_inputs[key] = rows
        return self._target_inputs[key]

    def inputs(self, trial, fixtures):
        return self._inputs(trial, fixtures, all_evidence=True)

    def _matrices(self, trial, targets, *, retain_evidence=False, use_absences=True):
        fitted = self.fit(trial)
        draws = self.draw_factors(trial) if trial.draws else None
        inputs = self._inputs(trial, targets, all_evidence=retain_evidence)
        for row, entry in zip(targets, inputs, strict=True):
            at = min(self.cutoff, utc(row["kickoff_utc"]))
            form, shortage, domestic, reference = _form_values(
                entry["form"], full=self.full_profile
            )
            features = np.column_stack(
                (
                    _form_columns(form, trial.families),
                    self._context_features(row, entry["motivation"], trial.motivation, reference),
                    self._personnel_columns(
                        trial,
                        row,
                        at,
                        entry["personnel"],
                        use_absences=use_absences,
                        strictness=entry["referee"]["strictness"] if "referee" in entry else 0.0,
                        halves=[
                            (slot["attack"], slot["defense"])
                            for slot in (entry["halves"][side] for side in SIDES)
                        ]
                        if "halves" in entry
                        else ((0.0, 0.0), (0.0, 0.0)),
                    ),
                )
            )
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
                    # The recent-form layer has already set the gap between the two teams.
                    dispersion=self.baseline.dispersion if trial.widen else 1.0,
                    rho=self.baseline.rho,
                )
                if draws is not None:
                    first = None if domestic else self._draw_history.decided_first_leg(row, at)
                    matrix = draws.apply(matrix, entry["form"]["kind"], first is not None)
                    if first is not None:
                        fields = ("match_id", "home_goals", "away_goals")
                        entry = {**entry, "decided_first_leg": {k: first[k] for k in fields}}
            yield matrix, domestic, entry, part

    def predict(self, trial, targets, *, use_absences=True):
        matrices = self._matrices(trial, targets, retain_evidence=True, use_absences=use_absences)
        output = []
        for row, (matrix, domestic, entry, part) in zip(targets, matrices, strict=True):
            share, probabilities = self._probabilities(matrix, row)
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
                }
            )
        return output
