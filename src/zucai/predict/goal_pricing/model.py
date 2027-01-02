"""Fit the score-only and technical-data stages of the offline goal model."""

import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field, replace
from math import log
from numbers import Real

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import gammaln

from zucai.predict.base import utc
from zucai.predict.derive import crs, had, hafu, ttg
from zucai.predict.hafu_share import share_from_rows, tiered_share
from zucai.predict.seasons import season_bounds, season_for

EARNED_FEATURES = (
    "expected_goals",
    "shots_on_target",
    "shots_inside_box",
    "shots",
    "shots_outside_box",
    "shots_blocked",
    "corners",
    "possession",
    "pass_accuracy",
    "penalty_goals",
    "red_fraction",
    "opponent_red_fraction",
)
_EXTRA_TEAM_FEATURES = ("fouls", "offsides", "saves", "goals_prevented")
_FULL_TEAM_FEATURES = ("yellow_cards", "red_cards", "passes", "free_kicks", "free_kicks_conceded")
LEGACY_METRIC_PROFILE = "legacy"
FULL_METRIC_PROFILE = "full-v1"
METRIC_PROFILES = (LEGACY_METRIC_PROFILE, FULL_METRIC_PROFILE)
TEAM_BLANK_METRICS = ("yellow_cards", "red_cards", "offsides")
PROMOTION_PLAYOFFS = "升降级附加赛"
STAT_TIERS = ("xg", "api", "fd")
_EARNED_RIDGE = (1, 3, 10)
_ABSENCE_FEATURES = ("own", "opponent")
_ABSENCE_LIMIT = 10
_SCORE_VALUES = np.arange(10)
_LOG_FACTORIALS = gammaln(_SCORE_VALUES + 1)


@dataclass(frozen=True)
class Parameters:
    half_life_days: float = 365
    mix: float = 0.5
    shrink: float = 0.3
    season_discount: float = 1.0
    coach_discount: float = 1.0

    def __post_init__(self):
        values = (
            self.half_life_days,
            self.mix,
            self.shrink,
            self.season_discount,
            self.coach_discount,
        )
        if (
            not np.isfinite(values).all()
            or self.half_life_days <= 0
            or self.shrink <= 0
            or not 0 <= self.mix <= 1
            or not 0 < self.season_discount <= 1
            or not 0 < self.coach_discount <= 1
        ):
            raise ValueError("进球定价参数无效")


@dataclass(frozen=True)
class LevelParameters(Parameters):
    """The full version adds three pulls toward a shared level. Zero switches one off.

    National sides get a width of their own in place of shrink: they lie much further apart
    than clubs and play far fewer matches. Zero gives them the same width as the clubs.

    The last two say whether to learn from the competitions between countries added by T279,
    those of national sides and those of clubs.

    The formal model keeps the five fields above, so its files and numbers stay as they are.
    """

    level_sd: float = 0.5
    home_sd: float = 0.1
    open_sd: float = 0.1
    national_sd: float = 0.6
    extra_nations: bool = True
    extra_clubs: bool = True

    def __post_init__(self):
        super().__post_init__()
        widths = (self.level_sd, self.home_sd, self.open_sd, self.national_sd)
        switches = (self.extra_nations, self.extra_clubs)
        if any(
            not isinstance(w, Real) or isinstance(w, bool) or not 0 <= w < np.inf for w in widths
        ) or any(type(switch) is not bool for switch in switches):
            raise ValueError("进球定价参数无效")


def read_parameters(values):
    return (LevelParameters if "level_sd" in values else Parameters)(**values)


def _finite(value):
    if isinstance(value, (int, float, np.number)) and np.isfinite(value):
        return float(value)
    return np.nan


@dataclass(frozen=True)
class _Regression:
    mean: np.ndarray
    scale: np.ndarray
    coefficients: np.ndarray

    def linear(self, values, *, rowwise=False):
        centered = np.where(np.isfinite(values), values - self.mean, 0.0)
        if rowwise:
            # BLAS may change its reduction order for the last few rows in a batch.
            return self.coefficients[0] + np.einsum(
                "ij,j->i", centered / self.scale, self.coefficients[1:]
            )
        return self.coefficients[0] + (centered / self.scale) @ self.coefficients[1:]


def _fit_poisson(features, targets, weights, offset, *, slope_bounds=None, alpha=1):
    """Fit an intercept and L2-regularized standardized coefficients."""
    observed = np.isfinite(features)
    counts = observed.sum(axis=0).clip(min=1)
    mean = np.where(observed, features, 0).sum(axis=0) / counts
    centered = np.where(observed, features - mean, 0.0)
    scale = np.sqrt((centered**2).sum(axis=0) / counts)
    scale[scale <= 1e-12] = 1.0
    standardized = centered / scale
    weights = weights / weights.sum()
    initial = np.zeros(features.shape[1] + 1)
    initial[0] = np.clip(
        log(max(1e-8, np.dot(weights, targets)) / (weights @ np.exp(offset))), -18, 5
    )

    def objective(coefficients):
        slopes = coefficients[1:]
        log_rates = offset + coefficients[0] + standardized @ slopes
        rates = np.exp(log_rates)
        residual = weights * (rates - targets)
        loss = weights @ (rates - targets * log_rates) + 0.5 * alpha * (slopes @ slopes)
        gradient = np.r_[residual.sum(), standardized.T @ residual + alpha * slopes]
        return loss, gradient

    result = minimize(
        objective,
        initial,
        method="L-BFGS-B",
        jac=True,
        bounds=[(-18, 5), *(slope_bounds or [(-6, 6)] * features.shape[1])],
    )
    if not result.success or not np.isfinite(result.fun):
        raise ValueError(f"正则泊松拟合失败：{result.message}")
    return _Regression(mean, scale, result.x)


def earned_feature_names(*, extended=False, metric_profile=LEGACY_METRIC_PROFILE):
    if metric_profile not in METRIC_PROFILES:
        raise ValueError("未知的指标清单")
    if metric_profile == FULL_METRIC_PROFILE and not extended:
        raise ValueError("全指标清单仅用于 T164 扩展技术模型")
    return (
        EARNED_FEATURES
        + (_EXTRA_TEAM_FEATURES if extended else ())
        + (_FULL_TEAM_FEATURES if metric_profile == FULL_METRIC_PROFILE else ())
    )


def _side_features(row, side, *, extended=False, metric_profile=LEGACY_METRIC_PROFILE):
    earned_feature_names(extended=extended, metric_profile=metric_profile)
    stats = row.get(f"{side}_stats") or {}
    tier = row.get(f"{side}_stat_tier", row.get("stat_tier", "none"))
    if not stats or tier not in STAT_TIERS:
        return None
    if tier == "xg" and not np.isfinite(_finite(stats.get("expected_goals"))):
        tier = "api"
    other = "away" if side == "home" else "home"
    events = row.get(f"{side}_events") or {}
    counterpart = row.get(f"{other}_events") or {}
    return tier, [
        *(_finite(stats.get(key)) for key in EARNED_FEATURES[:-3]),
        _finite(events.get("penalties")),
        _finite(events.get("red_fraction")),
        _finite(counterpart.get("red_fraction")),
        *(_finite(stats.get(key)) for key in _EXTRA_TEAM_FEATURES if extended),
        *(
            _finite(stats.get(key)) if key != "free_kicks_conceded" or tier == "fd" else np.nan
            for key in _FULL_TEAM_FEATURES
            if metric_profile == FULL_METRIC_PROFILE
        ),
    ]


def _scores(rows):
    return np.array([(r["home_goals"], r["away_goals"]) for r in rows], dtype=float).reshape(-1, 2)


def _visible(rows, cutoff):
    # A known kickoff alone never makes a score available.
    return [
        row
        for row in rows
        if pd.notna(row.get("available_utc"))
        and utc(row["kickoff_utc"]) < utc(row["available_utc"]) < cutoff
    ]


@dataclass(frozen=True)
class EarnedGoals:
    regressions: dict
    counts: dict
    extended: bool = False
    ridge_selection: dict = field(default_factory=dict)
    metric_profile: str = LEGACY_METRIC_PROFILE
    observed_counts: dict = field(default_factory=dict)
    blank_counts: dict | None = None

    @property
    def coefficients(self):
        names = earned_feature_names(extended=self.extended, metric_profile=self.metric_profile)
        return {
            tier: {
                "n_sides": self.counts[tier],
                "intercept": float(regression.coefficients[0]),
                "standardized_coefficients": dict(
                    zip(names, regression.coefficients[1:].tolist(), strict=True)
                ),
                **self.ridge_selection.get(tier, {}),
                **(
                    {"observed_counts": self.observed_counts.get(tier, {})}
                    if self.metric_profile == FULL_METRIC_PROFILE
                    else {}
                ),
            }
            for tier, regression in self.regressions.items()
        }

    def targets(self, rows, *, require_technical=False):
        rows = list(rows)
        expected = np.full((len(rows), 2), np.nan) if require_technical else _scores(rows)
        additions = defaultdict(list)
        for index, row in enumerate(rows):
            if row.get("stat_tier", "none") not in STAT_TIERS:
                continue
            for column, side in enumerate(("home", "away")):
                evidence = _side_features(
                    row, side, extended=self.extended, metric_profile=self.metric_profile
                )
                if evidence is not None and evidence[0] in self.regressions:
                    tier, values = evidence
                    additions[tier].append((index, column, values))
        for tier, sides in additions.items():
            ix, columns, features = zip(*sides, strict=True)
            regression = self.regressions[tier]
            if self.metric_profile == FULL_METRIC_PROFILE:
                logs = regression.linear(np.asarray(features), rowwise=True)
                # Also keep the scalar exp path identical on SIMD batch boundaries.
                expected[ix, columns] = np.fromiter(map(np.exp, logs), float, count=len(logs))
            else:
                expected[ix, columns] = np.exp(regression.linear(np.asarray(features)))
        return expected


def _earned_ridge(features, targets, clocks):
    """Compare strengths on the last fifth of this tier's known observations."""
    default = {"ridge_alpha": _EARNED_RIDGE[0], "validation_n_sides": 0}
    observed = sorted(clock for clock in clocks if clock != pd.NaT.value)
    if not observed:
        return default
    cutoff = observed[len(observed) * 4 // 5]
    clocks = np.asarray(clocks)
    training = (clocks != pd.NaT.value) & (clocks < cutoff)
    validation = clocks >= cutoff
    n_train, n_validation = int(training.sum()), int(validation.sum())
    # Observations with identical knowledge times stay together, including a
    # match's two sides. Sparse strata do not supply an out-of-sample choice.
    if n_train < 20 or n_validation < 8:
        return default
    losses = []
    for alpha in _EARNED_RIDGE:
        regression = _fit_poisson(
            features[training], targets[training], np.ones(n_train), np.zeros(n_train), alpha=alpha
        )
        log_rates = regression.linear(features[validation])
        losses.append((float(np.mean(np.exp(log_rates) - targets[validation] * log_rates)), alpha))
    return {
        "ridge_alpha": min(losses)[1],
        "validation_n_sides": n_validation,
        "validation_cutoff_utc": pd.Timestamp(cutoff, unit="ns", tz="UTC").isoformat(),
    }


def fit_earned_goals(rows, cutoff=None, *, extended=False, metric_profile=LEGACY_METRIC_PROFILE):
    """Fit the three evidence cohorts from known current-month training rows."""
    earned_feature_names(extended=extended, metric_profile=metric_profile)
    features, targets, clocks = defaultdict(list), defaultdict(list), defaultdict(list)
    blank_counts = (
        {key: dict.fromkeys(("original", "zeroed", "missing"), 0) for key in TEAM_BLANK_METRICS}
        if metric_profile == FULL_METRIC_PROFILE
        else None
    )
    at = None if cutoff is None else utc(cutoff)
    if at is not None:
        # Most matches have no technical page, and nothing below reads them.
        rows = _visible(
            (
                row
                for row in rows
                if row.get("stat_tier", "none") in STAT_TIERS or row.get("team_blank_counts")
            ),
            at,
        )
    for row in rows:
        if blank_counts is not None:
            seen = row.get("team_blank_available_utc")
            if at is None or (pd.notna(seen) and utc(seen) < at):
                for key, values in (row.get("team_blank_counts") or {}).items():
                    for state in ("original", "zeroed", "missing"):
                        blank_counts[key][state] += values[state]
        if row.get("stat_tier", "none") not in STAT_TIERS:
            continue
        known = row.get("earned_technical_available_utc", row.get("technical_available_utc"))
        if extended and at is not None and (pd.isna(known) or utc(known) >= at):
            continue
        result_known = row.get("available_utc")
        joined_clock = (
            max(utc(result_known), utc(known)).value
            if extended and pd.notna(known) and pd.notna(result_known)
            else pd.NaT.value
        )
        for side in ("home", "away"):
            evidence = _side_features(row, side, extended=extended, metric_profile=metric_profile)
            if evidence is not None:
                tier, values = evidence
                features[tier].append(values)
                targets[tier].append(row[f"{side}_goals"])
                if extended:
                    clocks[tier].append(joined_clock)
    regressions, ridge_selection, observed_counts = {}, {}, {}
    for tier in STAT_TIERS:
        if tier in features:
            count = len(features[tier])
            x, y = np.asarray(features[tier]), np.asarray(targets[tier])
            if metric_profile == FULL_METRIC_PROFILE:
                observed_counts[tier] = dict(
                    zip(
                        earned_feature_names(extended=extended, metric_profile=metric_profile),
                        np.isfinite(x).sum(axis=0).tolist(),
                        strict=True,
                    )
                )
            if extended:
                ridge_selection[tier] = _earned_ridge(x, y, clocks[tier])
            regressions[tier] = _fit_poisson(
                x,
                y,
                np.ones(count),
                np.zeros(count),
                alpha=ridge_selection.get(tier, {}).get("ridge_alpha", 1),
            )
    return EarnedGoals(
        regressions,
        {tier: len(values) for tier, values in features.items()},
        extended,
        ridge_selection,
        metric_profile,
        observed_counts,
        blank_counts,
    )


def mix_targets(actual, earned, weight):
    return actual.copy() if weight == 0 else (1 - weight) * actual + weight * earned


def coach_name_key(name):
    """Compare adjacent coach observations only within the same team's timeline."""
    if not isinstance(name, str):
        return ""
    words = "".join(
        c
        for c in unicodedata.normalize("NFD", name.lower())
        if not unicodedata.combining(c) and c != "."
    ).split()
    return words[0][0] + words[-1] if words else ""


def same_coach(left, right):
    # The optional name key is projected on full-profile rows only.
    return left[0] == right[0] or bool(left[1] and left[1] == right[1])


def _known_coach_changes(rows, cutoff):
    previous = {}
    changes = {}
    for row in rows:
        kickoff = utc(row["kickoff_utc"])
        for side in ("home", "away"):
            team, coach = row[f"{side}_id"], row.get(f"{side}_coach_id")
            seen = row.get(f"{side}_coach_available_utc")
            if pd.isna(coach) or pd.isna(seen) or utc(seen) >= cutoff:
                continue
            old = previous.get(team)
            identity = coach, row.get(f"{side}_coach_name_key")
            if old is not None and not same_coach(old, identity):
                changes[team] = (kickoff, utc(seen))
            previous[team] = identity
    return changes


def _weight_inputs(rows, cutoff, coach_changes):
    dates = pd.DatetimeIndex([utc(row["kickoff_utc"]) for row in rows])
    known = {
        team: utc(change)
        for team, (change, observed) in coach_changes.items()
        if utc(change) < cutoff and utc(observed) < cutoff
    }
    starts = {
        league: season_bounds(season_for(cutoff, league), league)[0]
        for league in sorted({row["league"] for row in rows})
    }
    older = np.array(
        [kickoff < starts[row["league"]] for row, kickoff in zip(rows, dates, strict=True)]
    )
    changes = np.array(
        [
            sum(team in known and kickoff < known[team] for team in (r["home_id"], r["away_id"]))
            for r, kickoff in zip(rows, dates, strict=True)
        ]
    )
    days = (cutoff - dates).total_seconds().to_numpy() / 86400
    return days, older, changes


def _weights(days, older, changes, parameters):
    return (
        np.exp2(-days / parameters.half_life_days)
        * np.where(older, parameters.season_discount, 1.0)
        * np.power(parameters.coach_discount, changes)
    )


def training_weights(rows, cutoff, parameters, coach_changes):
    return _weights(*_weight_inputs(list(rows), utc(cutoff), coach_changes), parameters)


def _context_values(fixture):
    home = fixture.get("home_context") or {}
    away = fixture.get("away_context") or {}
    rest = _finite(home.get("rest_days")) - _finite(away.get("rest_days"))
    congestion = _finite(home.get("recent14")) - _finite(away.get("recent14"))

    def flags(row):
        count = row.get("season_games")
        early = np.nan if not np.isfinite(_finite(count)) else float(count < 5)
        change = row.get("new_coach_first_five")
        return early, np.nan if change is None else float(change)

    return (rest, congestion, *flags(home)), (-rest, -congestion, *flags(away))


def _absence_count(fixture, side, cutoff=None):
    evidence = fixture.get(f"{side}_absence") or {}
    if evidence.get("listed") is not True:
        return np.nan
    available = evidence.get("available_utc")
    if cutoff is not None and (pd.isna(available) or utc(available) >= cutoff):
        return np.nan
    count = evidence.get("missing_n")
    if isinstance(count, bool) or not isinstance(count, (int, np.integer)) or count < 0:
        return np.nan
    return float(min(count, _ABSENCE_LIMIT))


def _absence_values(fixture, cutoff=None):
    home = _absence_count(fixture, "home", cutoff)
    away = _absence_count(fixture, "away", cutoff)
    return (home, away), (away, home)


@dataclass(frozen=True)
class PreparedHistory:
    cutoff: pd.Timestamp
    team_index: dict
    league_index: dict
    attack: np.ndarray
    defense: np.ndarray
    leagues: np.ndarray
    home: np.ndarray
    actual: np.ndarray
    earned: np.ndarray
    weight_inputs: tuple
    context: np.ndarray
    half_samples: dict
    all_half_sample: dict | None
    absence_context: np.ndarray | None = None
    absence_roster_rows: int = 0


def _valid_share(report):
    return report if report and 0 < report["share"] < 1 else None


def _rate_column(row):
    """A promotion play-off joins two divisions: neither league's scoring level learns from it."""
    return PROMOTION_PLAYOFFS if row.get("promotion_playoff") else row["league"]


def at_home(row):
    """Which listed side plays on its own ground: the first, the second or neither."""
    if row.get("neutral_venue", False):
        return False, False
    away = bool(row.get("away_ground", False))
    return not away, away


def prepare(rows, cutoff, *, earned=None, coach_changes=None):
    """Materialize compact numerical arrays once for a weekly cutoff."""
    cutoff = utc(cutoff)
    rows = _visible(rows, cutoff)
    if not rows:
        raise ValueError("截点前没有可用赛果")
    actual = _scores(rows)
    if not np.isfinite(actual).all() or (actual < 0).any() or (actual % 1).any():
        raise ValueError("进球定价训练要求有效的常规时间比分")
    teams = sorted({row[f"{side}_id"] for row in rows for side in ("home", "away")})
    league_names = sorted({_rate_column(row) for row in rows})
    team_index = {team: index for index, team in enumerate(teams)}
    league_index = {league: index for index, league in enumerate(league_names)}
    home = np.array([team_index[r["home_id"]] for r in rows])
    away = np.array([team_index[r["away_id"]] for r in rows])
    if (home == away).any():
        raise ValueError("进球定价训练要求不同的主客队身份")
    league = np.array([league_index[_rate_column(r)] for r in rows])
    grounds = np.array([at_home(r) for r in rows], dtype=float)
    # Flatten sides in home block / away block order for indexed likelihoods.
    context = np.asarray([_context_values(r) for r in rows]).transpose(1, 0, 2).reshape(-1, 4)
    absences = None
    if any("home_absence" in row or "away_absence" in row for row in rows):
        counts = np.asarray([_absence_values(row, cutoff) for row in rows])
        absences = counts.transpose(1, 0, 2).reshape(-1, 2)
    weight_inputs = _weight_inputs(
        rows,
        cutoff,
        _known_coach_changes(sorted(rows, key=lambda r: r["kickoff_utc"]), cutoff)
        if coach_changes is None
        else coach_changes,
    )
    groups = defaultdict(list)
    for row in rows:
        groups[row["league"]].append(row)
    if earned is None:
        earned = fit_earned_goals(rows)
    return PreparedHistory(
        cutoff,
        team_index,
        league_index,
        np.r_[home, away],
        np.r_[away, home],
        np.tile(league, 2),
        grounds.T.ravel(),
        actual,
        earned.targets(rows),
        weight_inputs,
        context,
        {name: _valid_share(share_from_rows(games)) for name, games in groups.items()},
        _valid_share(share_from_rows(rows)),
        absences,
        sum(row.get("absence_roster_rows", 0) for row in rows),
    )


def _fit_strength(data, parameters, weights, *, minimize=minimize):
    """Joint competition/club likelihood with zero-centered Gaussian team priors."""
    n_teams, n_leagues = len(data.team_index), len(data.league_index)
    attacks, defenses = data.attack, data.defense
    leagues, at_home = data.leagues, data.home
    goal = mix_targets(data.actual, data.earned, parameters.mix).T.ravel()
    team_stop = 2 * n_teams
    league_stop = team_stop + n_leagues
    regularization = parameters.shrink**-2
    weight_sum = weights.sum()
    weighted_n = np.bincount(leagues, weights=weights, minlength=n_leagues)
    means = np.bincount(leagues, weights=weights * goal, minlength=n_leagues) / weighted_n
    initial = np.r_[np.zeros(team_stop), np.log(np.maximum(means, 1e-5)), np.zeros(n_leagues)]

    def log_rates(coefficients):
        return (
            coefficients[attacks]
            + coefficients[n_teams + defenses]
            + coefficients[team_stop + leagues]
            + at_home * coefficients[league_stop + leagues]
        )

    def coordinate_sums(values):
        return np.r_[
            np.bincount(attacks, weights=values, minlength=n_teams),
            np.bincount(defenses, weights=values, minlength=n_teams),
            np.bincount(leagues, weights=values, minlength=n_leagues),
            np.bincount(leagues, weights=at_home * values, minlength=n_leagues),
        ]

    # The diagonal Fisher information differs sharply between a recent league
    # with thousands of rows and an old cup with one heavily discounted result.
    # Rescale the optimization coordinates, preserving the objective and bounds.
    curvature = coordinate_sums(weights * np.exp(log_rates(initial)))
    curvature[:team_stop] += regularization
    scales = np.sqrt(weight_sum / np.maximum(curvature, 1e-12))

    def likelihood(coefficients):
        coefficients = coefficients * scales
        log_rate = log_rates(coefficients)
        rates = np.exp(log_rate)
        error = weights * (rates - goal)
        strength = coefficients[:team_stop]
        penalty = 0.5 * regularization * (strength @ strength)
        loss = (weights @ (rates - goal * log_rate) + penalty) / weight_sum
        gradient = coordinate_sums(error)
        gradient[:team_stop] += regularization * strength
        return loss, gradient * scales / weight_sum

    bounds = np.array([(-6, 6)] * team_stop + [(-14, 5)] * n_leagues + [(-6, 6)] * n_leagues)
    result = minimize(
        likelihood,
        initial / scales,
        jac=True,
        method="L-BFGS-B",
        bounds=bounds / scales[:, None],
        options={"maxiter": 500, "ftol": 1e-12, "gtol": 1e-8},
    )
    if not result.success or not np.isfinite(result.fun):
        raise ValueError(f"球队攻防拟合失败：{result.message}")
    coefficients = result.x * scales
    return (
        coefficients[:n_teams],
        coefficients[n_teams:team_stop],
        coefficients[team_stop:league_stop],
        coefficients[league_stop:],
        log_rates(coefficients),
    )


def _level_groups(data):
    """Only use the two sides of each match already admitted by prepare()."""
    from zucai.predict.goal_pricing.same_level_form import competition_kind

    leagues = sorted(data.league_index, key=data.league_index.get)
    domestic = {i for i, name in enumerate(leagues) if competition_kind(name) == "league"}
    counts = [defaultdict(int) for _ in data.team_index]
    recent = [defaultdict(int) for _ in data.team_index]
    last = [{} for _ in data.team_index]
    days = data.weight_inputs[0]
    for team, league, age in zip(data.attack, data.leagues, np.tile(days, 2), strict=True):
        counts[team][league] += 1
        last[team][league] = min(age, last[team].get(league, age))
        if league in domestic and age <= 400:
            recent[team][league] += 1

    def group(i):
        # A final tie at the very same kickoff uses the sorted competition name.
        if not recent[i] and (past := domestic & counts[i].keys()):
            return leagues[min(past, key=lambda j: (last[i][j], j))]
        frequency = recent[i] or counts[i]
        return leagues[min(frequency, key=lambda j: (-frequency[j], last[i][j], j))]

    return {team: group(i) for team, i in data.team_index.items()}


def _national_sides(data):
    """Count a strict majority in the visible history, even for a lone friendly."""
    from zucai.predict.goal_pricing.same_level_form import between_national_sides

    leagues = sorted(data.league_index, key=data.league_index.get)
    national = np.array([between_national_sides(league) for league in leagues])
    # Every match has one row for each side's attack, so it counts once for either team.
    games = np.bincount(data.attack, minlength=len(data.team_index))
    return 2 * np.bincount(data.attack, national[data.leagues], len(games)) > games


def _fit_level_strength(
    data,
    parameters,
    weights,
    level_sd,
    home_sd=0.0,
    open_sd=0.0,
    national_sd=0.0,
    *,
    minimize=minimize,
):
    """Fit team deviations and group means jointly, with independent Gaussian priors.

    With home_sd, each competition's home advantage is pulled toward their common mean.
    In a cup the weaker side often hosts, so its own few matches cannot tell a weak host
    from a home disadvantage.

    With open_sd, the mean of a team's attack and defense has that width of its own. It
    says how many goals the team's matches see, and teams differ in it far less than in
    strength. Half their difference keeps the team's own width divided by sqrt(2).

    With national_sd, the deviations of national sides have that width instead of shrink.
    """
    national = _national_sides(data) if national_sd else None
    if national is not None and not (level_sd or home_sd or open_sd or national.any()):
        # Use the identical optimizer path when no team needs a different width.
        return _fit_strength(data, parameters, weights, minimize=minimize), {}, {}

    # Without the group layer every team shares one group that the bounds hold at zero.
    groups = _level_groups(data) if level_sd else dict.fromkeys(data.team_index, "")
    names = sorted(set(groups.values()))
    index = {name: i for i, name in enumerate(names)}
    n, g, k = len(groups), len(names), len(data.league_index)
    membership = np.empty(n, dtype=int)
    for team, i in data.team_index.items():
        membership[i] = index[groups[team]]
    attacks, defenses, leagues, at_home = data.attack, data.defense, data.leagues, data.home
    goal = mix_targets(data.actual, data.earned, parameters.mix).T.ravel()
    stop = 2 * (n + g)
    group_penalty = level_sd**-2 if level_sd else 1.0
    own = np.full(n, parameters.shrink**-2)
    if national is not None:
        own[national] = national_sd**-2
    penalty = np.r_[own, own, np.full(2 * g, group_penalty)]
    home_penalty = home_sd**-2 if home_sd else 0.0
    open_penalty = (open_sd**-2 - 2 * own) / 4 if open_sd else np.zeros(n)
    weight_sum = weights.sum()
    means = np.bincount(leagues, weights=weights * goal) / np.bincount(leagues, weights=weights)
    initial = np.r_[np.zeros(stop), np.log(np.maximum(means, 1e-5)), np.zeros(k)]

    def totals(x):
        attack = x[:n] + x[2 * n : 2 * n + g][membership]
        defense = x[n : 2 * n] + x[2 * n + g : stop][membership]
        return attack, defense

    def log_rates(x):
        attack, defense = totals(x)
        return (
            attack[attacks]
            + defense[defenses]
            + x[stop + leagues]
            + at_home * x[stop + k + leagues]
        )

    def coordinate_sums(values):
        # Each group derivative is the sum of its teams' unpenalized derivatives.
        a = np.bincount(attacks, weights=values, minlength=n)
        d = np.bincount(defenses, weights=values, minlength=n)
        return np.r_[
            a,
            d,
            np.bincount(membership, weights=a, minlength=g),
            np.bincount(membership, weights=d, minlength=g),
            np.bincount(leagues, weights=values, minlength=k),
            np.bincount(leagues, weights=at_home * values, minlength=k),
        ]

    curvature = coordinate_sums(weights * np.exp(log_rates(initial)))
    curvature[:stop] += penalty
    curvature[: 2 * n] += np.tile(open_penalty, 2)
    curvature[stop + k :] += home_penalty
    scales = np.sqrt(weight_sum / np.maximum(curvature, 1e-12))

    def likelihood(x):
        x = x * scales
        log_rate = log_rates(x)
        rates = np.exp(log_rate)
        prior = penalty * x[:stop]
        gap = x[stop + k :] - x[stop + k :].mean()
        both = x[:n] + x[n : 2 * n]
        pull = open_penalty * both
        loss = weights @ (rates - goal * log_rate) + 0.5 * (prior @ x[:stop])
        loss += 0.5 * home_penalty * (gap @ gap) + 0.5 * (pull @ both)
        gradient = coordinate_sums(weights * (rates - goal))
        gradient[:stop] += prior
        gradient[stop + k :] += home_penalty * gap
        gradient[:n] += pull
        gradient[n : 2 * n] += pull
        return loss / weight_sum, gradient * scales / weight_sum

    group_bounds = (-6, 6) if level_sd else (0, 0)
    bounds = np.array(
        [(-6, 6)] * (2 * n) + [group_bounds] * (2 * g) + [(-14, 5)] * k + [(-6, 6)] * k
    )
    result = minimize(
        likelihood,
        initial / scales,
        jac=True,
        method="L-BFGS-B",
        bounds=bounds / scales[:, None],
        options={"maxiter": 3000, "ftol": 1e-12, "gtol": 1e-8},
    )
    if not result.success or not np.isfinite(result.fun):
        raise ValueError(f"球队攻防拟合失败：{result.message}")
    x = result.x * scales
    levels = {name: (float(x[2 * n + i]), float(x[2 * n + g + i])) for name, i in index.items()}
    strengths = (*totals(x), x[stop : stop + k], x[stop + k :], log_rates(x))
    return (strengths, groups, levels) if level_sd else (strengths, {}, {})


def _adjust_log_rates(log_rates, log_level, dispersion):
    return log_level + dispersion * (log_rates - log_level)


def _rho_interval(home, away):
    # These limits are exactly the DC positivity constraints on the four cells.
    return -0.999 / np.maximum(home, away), 0.999 / np.maximum(1.0, home * away)


def _fit_score_shape(log_rates, log_strength, goals, weights):
    home_old, away_old = log_rates.reshape(2, -1)
    ys, zs = goals.T
    score00 = (ys == 0) & (zs == 0)
    score01 = (ys == 0) & (zs == 1)
    score10 = (ys == 1) & (zs == 0)
    score11 = (ys == 1) & (zs == 1)
    weights = weights / weights.sum()

    def state(log_dispersion, direction):
        dispersion = np.exp(log_dispersion)
        home_log = _adjust_log_rates(home_old, log_strength, dispersion)
        away_log = _adjust_log_rates(away_old, log_strength, dispersion)
        home, away = np.exp(home_log), np.exp(away_log)
        low, high = _rho_interval(home, away)
        rho = direction * (high.min() if direction >= 0 else -low.max())
        return home, away, home_log, away_log, rho

    def likelihood(proposal):
        home, away, home_log, away_log, rho = state(*proposal)
        adjust = np.ones(len(goals))
        adjust[score00] -= home[score00] * away[score00] * rho
        adjust[score01] += home[score01] * rho
        adjust[score10] += away[score10] * rho
        adjust[score11] -= rho
        return weights @ (home + away - ys * home_log - zs * away_log - np.log(adjust))

    # A finite log range keeps rates numerically evaluable during optimization.
    result = minimize(
        likelihood,
        [0.0, 0.0],
        method="Powell",
        bounds=[(-2.3, 1.1), (-1.0, 1.0)],
        options={"xtol": 1e-7, "ftol": 1e-10},
    )
    if not result.success or not np.isfinite(result.fun):
        raise ValueError(f"比分分布校准失败：{result.message}")
    rho = state(*result.x)[-1]
    return float(np.exp(result.x[0])), float(rho)


def score_matrix(home, away, *, league_mean, dispersion, rho):
    home_log, away_log = _adjust_log_rates(np.log([home, away]), np.log(league_mean), dispersion)
    home, away = np.exp([home_log, away_log])
    low, high = _rho_interval(home, away)
    rho = np.clip(rho, low, high)
    home_probs = _SCORE_VALUES * home_log - _LOG_FACTORIALS
    away_probs = _SCORE_VALUES * away_log - _LOG_FACTORIALS
    # The common Poisson normalizers cancel once the 0–9 table is normalized.
    joint = home_probs[:, None] + away_probs[None, :]
    joint[0, 0] += np.log1p(-home * away * rho)
    joint[0, 1] += np.log1p(home * rho)
    joint[1, 0] += np.log1p(away * rho)
    joint[1, 1] += np.log1p(-rho)
    probabilities = np.exp(joint - joint.max())
    return probabilities / probabilities.sum()


@dataclass(frozen=True)
class _AbsenceFit:
    means: np.ndarray
    per_player: np.ndarray
    direction_zeroed: np.ndarray
    listed_matches: int

    def adjustment(self, values):
        values = np.asarray(values)
        return np.where(np.isfinite(values), values - self.means, 0.0) @ self.per_player


def _fit_absence(context, counts, targets, weights, offset):
    listed = (
        0 if counts is None else int(np.isfinite(counts[:, 0]).reshape(2, -1).any(axis=0).sum())
    )
    if not listed:
        return _AbsenceFit(np.zeros(2), np.zeros(2), np.zeros(2, dtype=bool), listed)
    features = np.column_stack((context, counts))
    context_size = context.shape[1]
    regression = _fit_poisson(features, targets, weights, offset)
    own, opponent = regression.coefficients[-2:]
    wrong_sign = np.array([own > 0, opponent < 0])
    if wrong_sign.any():
        bounds = [(-6, 6)] * context_size + [
            (0, 0) if wrong_sign[0] else (-6, 0),
            (0, 0) if wrong_sign[1] else (0, 6),
        ]
        regression = _fit_poisson(features, targets, weights, offset, slope_bounds=bounds)
    return _AbsenceFit(
        regression.mean[-2:],
        regression.coefficients[-2:] / regression.scale[-2:],
        wrong_sign,
        listed,
    )


@dataclass(frozen=True)
class GoalPricing:
    cutoff: pd.Timestamp
    training_rows: int
    team_index: dict
    league_index: dict
    attack: np.ndarray
    defense: np.ndarray
    log_league_rates: np.ndarray
    home_advantage: np.ndarray
    fallback_log_rate: float
    fallback_home_advantage: float
    match_factors: _Regression
    dispersion: float
    rho: float
    half_samples: dict
    all_half_sample: dict | None
    absence_factors: _AbsenceFit | None = None
    team_groups: dict = field(default_factory=dict)
    group_strengths: dict = field(default_factory=dict)

    @property
    def absence_diagnostics(self):
        fit = self.absence_factors
        if fit is None:
            return None
        return {
            "alpha": 1.0,
            "mean_missing_n": dict(
                zip(
                    _ABSENCE_FEATURES,
                    fit.means.tolist() if fit.listed_matches else [None, None],
                    strict=True,
                )
            ),
            "log_change_per_player": dict(
                zip(_ABSENCE_FEATURES, fit.per_player.tolist(), strict=True)
            ),
            "direction_zeroed": dict(
                zip(_ABSENCE_FEATURES, fit.direction_zeroed.tolist(), strict=True)
            ),
            "training_matches_with_list": fit.listed_matches,
            "training_matches": self.training_rows,
            "training_share_with_list": fit.listed_matches / self.training_rows,
        }

    def half_share(self, league):
        return tiered_share(self.half_samples.get(league), self.all_half_sample)

    def predict_score_matrix(self, fixture):
        fallback = self.group_strengths.get(fixture["league"], (0.0, 0.0))

        def strength(values, team, default):
            index = self.team_index.get(team)
            return values[index] if index is not None else default

        league = self.league_index.get(fixture["league"])
        home_id, away_id = fixture["home_id"], fixture["away_id"]
        level = self.log_league_rates[league] if league is not None else self.fallback_log_rate
        advantage = (
            self.home_advantage[league] if league is not None else self.fallback_home_advantage
        )
        base_home = (
            level
            + strength(self.attack, home_id, fallback[0])
            + strength(self.defense, away_id, fallback[1])
        )
        base_away = (
            level
            + strength(self.attack, away_id, fallback[0])
            + strength(self.defense, home_id, fallback[1])
        )
        first, second = at_home(fixture)
        if first:
            base_home += advantage
        elif second:
            base_away += advantage
        logs = [base_home, base_away] + self.match_factors.linear(_context_values(fixture))
        if self.absence_factors is not None:
            adjustment = self.absence_factors.adjustment(_absence_values(fixture))
            if adjustment.any():
                logs += adjustment
        home, away = np.exp(logs)
        return score_matrix(
            home, away, league_mean=np.exp(level), dispersion=self.dispersion, rho=self.rho
        )

    def predict(self, fixture):
        grid = self.predict_score_matrix(fixture)
        share = self.half_share(fixture["league"])
        return {
            "score_matrix": grid.tolist(),
            "expected_home_goals": float(grid.sum(axis=1) @ _SCORE_VALUES),
            "expected_away_goals": float(grid.sum(axis=0) @ _SCORE_VALUES),
            "probabilities": {
                "had": had(grid),
                "crs": crs(grid),
                "ttg": ttg(grid),
                "hafu": hafu(grid, share["share"]) if share is not None else None,
            },
            "half_share": share,
        }

    def absence_impact(self, fixture, *, baseline=None, candidate=None):
        if self.absence_factors is None:
            return None
        values = _absence_values(fixture)
        changed = self.absence_factors.adjustment(values).any()
        if changed:
            if baseline is None:
                baseline = replace(self, absence_factors=None).predict(fixture)
            if candidate is None:
                candidate = self.predict(fixture)
        impact = {"reason": None if np.isfinite(values).any() else "没查到名单，未调整"}
        for index, side in enumerate(("home", "away")):
            evidence = fixture.get(f"{side}_absence") or {}
            count = values[index][0]
            goal_key = f"expected_{side}_goals"
            captured = evidence.get("captured_utc")
            delta = candidate[goal_key] - baseline[goal_key] if changed else 0.0
            impact[side] = {
                "missing_n": int(evidence["missing_n"]) if np.isfinite(count) else None,
                "effective_missing_n": int(count) if np.isfinite(count) else None,
                "source": evidence.get("source"),
                "captured_utc": None if pd.isna(captured) else utc(captured).isoformat(),
                "expected_goals_delta": delta,
            }
        return impact


class AbsenceFitError(ValueError):
    """An absence-only fit failed after the baseline fit succeeded."""

    def __init__(self, baseline):
        super().__init__("缺阵因素拟合失败")
        self.baseline = baseline


def _fit(
    rows,
    cutoff,
    parameters,
    *,
    earned,
    coach_changes,
    with_absences,
    level_sd,
    on_strength_iterations=None,
):
    if level_sd is None:
        level_sd = getattr(parameters, "level_sd", 0.0)
    if not np.isfinite(level_sd) or level_sd < 0:
        raise ValueError("联赛水平宽度须为非负有限数")
    home_sd = getattr(parameters, "home_sd", 0.0)
    open_sd = getattr(parameters, "open_sd", 0.0)
    national_sd = getattr(parameters, "national_sd", 0.0)
    if isinstance(rows, PreparedHistory):
        data = rows
        if data.cutoff != utc(cutoff):
            raise ValueError("预处理记录的截点不符")
    else:
        data = prepare(rows, cutoff, earned=earned, coach_changes=coach_changes)
    match_weights = _weights(*data.weight_inputs, parameters)
    weights = np.tile(match_weights, 2)
    # The offline trial observes the optimizer result without changing the baseline fit.
    options = {}
    if on_strength_iterations is not None:

        def record(*args, **kwargs):
            result = minimize(*args, **kwargs)
            on_strength_iterations(result.nit)
            return result

        options["minimize"] = record
    if level_sd or home_sd or open_sd or national_sd:
        strengths, groups, levels = _fit_level_strength(
            data, parameters, weights, level_sd, home_sd, open_sd, national_sd, **options
        )
    else:
        strengths = _fit_strength(data, parameters, weights, **options)
        groups, levels = {}, {}
    attack, defense, league, advantage, logs = strengths
    targets = data.actual.T.ravel()
    factors = _fit_poisson(data.context, targets, weights, logs)
    # Estimate the injury effects while controlling for all four context factors.
    # Apply only the incremental effects to the original forecast and calibration,
    # so mean or unlisted counts reproduce the legacy fixture exactly.
    absences, absence_error = None, None
    if with_absences:
        try:
            absences = _fit_absence(data.context, data.absence_context, targets, weights, logs)
        except ValueError as exc:
            absence_error = exc
    logs += factors.linear(data.context)
    dispersion, rho = _fit_score_shape(
        logs, league[data.leagues[: len(data.actual)]], data.actual, match_weights
    )
    league_weights = np.bincount(data.leagues, weights=weights, minlength=len(league))
    baseline = GoalPricing(
        data.cutoff,
        len(data.actual),
        data.team_index,
        data.league_index,
        attack,
        defense,
        league,
        advantage,
        float(np.average(league, weights=league_weights)),
        float(np.average(advantage, weights=league_weights)),
        factors,
        dispersion,
        rho,
        data.half_samples,
        data.all_half_sample,
        team_groups=groups,
        group_strengths=levels,
    )
    if absence_error is not None:
        raise AbsenceFitError(baseline) from absence_error
    return baseline, absences


def fit(
    rows,
    cutoff,
    parameters,
    *,
    earned=None,
    coach_changes=None,
    level_sd=None,
    on_strength_iterations=None,
):
    baseline, _ = _fit(
        rows,
        cutoff,
        parameters,
        earned=earned,
        coach_changes=coach_changes,
        with_absences=False,
        level_sd=level_sd,
        on_strength_iterations=on_strength_iterations,
    )
    return baseline


def fit_pair(rows, cutoff, parameters, *, earned=None, coach_changes=None, level_sd=None):
    """Fit T142 and the fixed-penalty absence candidate with shared team strength."""
    baseline, absences = _fit(
        rows,
        cutoff,
        parameters,
        earned=earned,
        coach_changes=coach_changes,
        with_absences=True,
        level_sd=level_sd,
    )
    return baseline, replace(baseline, absence_factors=absences)
