"""Score frozen scorelines and half/full-time against a past-results-only baseline."""

import math
import sqlite3
from calendar import monthrange
from collections import Counter, defaultdict
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from statistics import fmean

import numpy as np

from zucai.formal_model import GOAL_PRICING
from zucai.league_registry import load_registry
from zucai.predict.derive import crs, ttg
from zucai.predict.hafu_share import HAFU_SELECTIONS, ht_outcome_from_scores
from zucai.scoreboard.score import instant, outcome

SCORE_BUCKETS = tuple(crs([[1.0]]))
TOTAL_GOALS_BUCKETS = tuple(ttg([[1.0]]))
_OTHER_SCORE = {"h": "胜其他", "d": "平其他", "a": "负其他"}
_OTHER_OUTCOME = {label: side for side, label in _OTHER_SCORE.items()}
_FROZEN_IDENTITY = ("match_id", "batch_id", "model_name", "model_version")
_FROZEN_EVIDENCE = (
    "forecast_path",
    "forecast_sha256",
    "generated_utc",
    "kickoff_utc",
    "league",
    "model_probabilities",
    "model_definition_id",
    "source_variant",
)


def score_bucket(home, away):
    exact = f"{home}:{away}"
    if exact in SCORE_BUCKETS:
        return exact
    return _OTHER_SCORE[outcome({"home_goals": home, "away_goals": away})]


def total_goals_bucket(home, away):
    total = home + away
    return str(total) if total < 7 else "7+"


def _score_outcome(label):
    if label in _OTHER_OUTCOME:
        return _OTHER_OUTCOME[label]
    home, away = map(int, label.split(":"))
    return outcome({"home_goals": home, "away_goals": away})


_SCORE_OUTCOMES = {label: _score_outcome(label) for label in SCORE_BUCKETS}
_HAFU_OUTCOMES = {label: label[-1] for label in HAFU_SELECTIONS}


def _market_loss(probability):
    # Match the clipping used by the existing scoreboard.
    return -math.log(max(probability, 1e-15))


def _paired_loss(actual, order, probabilities, baseline, *, model_loss=None):
    blind, n = baseline
    return {
        "actual": actual,
        "model_log_loss": _market_loss(probabilities[actual]) if model_loss is None else model_loss,
        "baseline_log_loss": _market_loss(blind[actual]),
        "model_hit": max(order, key=probabilities.__getitem__) == actual,
        "baseline_hit": max(order, key=blind.__getitem__) == actual,
        "baseline_n": n,
    }


def _outcome_loss_difference(actual, buckets, probabilities, blind):
    labels = [label for label, result in buckets.items() if result == actual]
    model = math.fsum(probabilities[label] for label in labels)
    baseline = math.fsum(blind[label] for label in labels)
    return _market_loss(model) - _market_loss(baseline)


def _score_market(row, grid, baseline):
    home, away = row["home_goals"], row["away_goals"]
    probabilities = crs(grid)
    scores = [(h, a) for h, line in enumerate(grid) for a in range(len(line))]
    top_five = sorted(scores, key=lambda pair: (-grid[pair[0]][pair[1]], pair))[:5]
    return {
        **_paired_loss(score_bucket(home, away), SCORE_BUCKETS, probabilities, baseline),
        "top_five_hit": (home, away) in top_five,
        "outcome_log_loss_difference": _outcome_loss_difference(
            outcome(row), _SCORE_OUTCOMES, probabilities, baseline[0]
        ),
    }


def _total_goals_market(row, grid, baseline):
    home, away = row["home_goals"], row["away_goals"]
    return {
        **_paired_loss(total_goals_bucket(home, away), TOTAL_GOALS_BUCKETS, ttg(grid), baseline),
        "expected_goals": math.fsum(
            (h + a) * probability
            for h, line in enumerate(grid)
            for a, probability in enumerate(line)
        ),
        "actual_goals": home + away,
    }


def _half_full_time_market(row, baseline):
    half = row.get("half_full_time")
    if not half or half.get("status") != "scored":
        return None
    actual, probabilities = half["actual"], half["probabilities"]
    return {
        **_paired_loss(
            actual, HAFU_SELECTIONS, probabilities, baseline, model_loss=half["log_loss"]
        ),
        "outcome_log_loss_difference": _outcome_loss_difference(
            actual[-1], _HAFU_OUTCOMES, probabilities, baseline[0]
        ),
    }


def _frozen_identity(row):
    return tuple(row.get(key) for key in _FROZEN_IDENTITY)


def _frozen_grid(row, candidates):
    grids = []
    for forecast in candidates:
        if any(
            row.get(key) is not None and row[key] != forecast.get(key) for key in _FROZEN_EVIDENCE
        ):
            continue
        grid = forecast.get("score_matrix")
        if grid is not None:
            grids.append(grid)
    if grids and all(grid == grids[0] for grid in grids):
        return grids[0]
    return None


def new_market_scores(scored, forecasts, baseline, existing):
    """Append one record per already scored official frozen prediction."""
    known = {row["record_id"] for row in existing}
    by_identity = defaultdict(list)
    for forecast in forecasts:
        if forecast.get("status") == "predicted" and forecast.get("mode") == "prematch":
            by_identity[_frozen_identity(forecast)].append(forecast)

    added, missing_matrix = [], 0
    for row in scored:
        record_id = row["record_id"]
        if record_id in known or row.get("validation_status") == "experimental_unadopted":
            continue
        grid = _frozen_grid(row, by_identity.get(_frozen_identity(row), ()))
        if grid is None:
            missing_matrix += 1
            continue
        reference = baseline(row["generated_utc"])
        added.append(
            {
                "record_id": record_id,
                "league": row["league"],
                "kickoff_utc": row["kickoff_utc"],
                **{key: row[key] for key in ("formal_model", "formal_model_version") if key in row},
                "score": _score_market(row, grid, reference["score"]),
                "total_goals": _total_goals_market(row, grid, reference["total_goals"]),
                "half_full_time": _half_full_time_market(row, reference["half_full_time"]),
            }
        )
        known.add(record_id)
    return added, missing_matrix


def _fd_baseline_routes():
    """Accept only approved FD division/league pairs in the domestic-league registry."""
    domestic = {"欧洲联赛及升降级", "欧洲以外联赛及升降级"}
    return {
        (mapping["code"], row["project_name"])
        for row in load_registry()["competitions"]
        if row["master_fields"]["赛事类型"] in domestic
        for mapping in row["mappings"]
        if mapping["provider"] == "fd" and mapping["status"] == "verified"
    }


def _three_years_before(cutoff):
    # Calendar years in UTC. When the destination year has no February 29,
    # use February 28 at the same UTC time.
    year = cutoff.year - 3
    day = min(cutoff.day, monthrange(year, cutoff.month)[1])
    return cutoff.replace(year=year, day=day)


class BlindMarketBaseline:
    """Laplace-smoothed FD result frequencies at each forecast generation time."""

    def __init__(self, database):
        routes = _fd_baseline_routes()
        self._games = []
        self._by_cutoff = {}
        uri = Path(database).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                "SELECT m.match_id,m.league,m.kickoff_utc,r.available_utc,"
                "r.home_goals,r.away_goals,r.ht_home_goals,r.ht_away_goals "
                "FROM matches m JOIN results r ON r.match_id=m.match_id "
                "WHERE m.source='fd' AND m.status='finished' "
                "AND (m.result_provider='fd' OR m.result_provider IS NULL) "
                "AND r.available_source IN ('assumed','captured','published') "
                "AND r.available_utc IS NOT NULL"
            )
            for row in rows:
                identity = row["match_id"].split(":", 2)
                if (
                    len(identity) != 3
                    or identity[0] != "fd"
                    or not identity[2]
                    or (identity[1], row["league"]) not in routes
                ):
                    continue
                try:
                    kickoff, available = instant(row["kickoff_utc"]), instant(row["available_utc"])
                except (TypeError, ValueError, OverflowError):
                    continue
                home, away = row["home_goals"], row["away_goals"]
                if available <= kickoff or any(type(n) is not int or n < 0 for n in (home, away)):
                    continue
                ht_home, ht_away = row["ht_home_goals"], row["ht_away_goals"]
                half = None
                if (
                    type(ht_home) is int
                    and type(ht_away) is int
                    and 0 <= ht_home <= home
                    and 0 <= ht_away <= away
                ):
                    half = ht_outcome_from_scores(ht_home, ht_away) + outcome(row)
                self._games.append(
                    (
                        kickoff,
                        available,
                        score_bucket(home, away),
                        total_goals_bucket(home, away),
                        half,
                    )
                )

    def __call__(self, generated_utc):
        cutoff = instant(generated_utc)
        if cutoff not in self._by_cutoff:
            self._by_cutoff[cutoff] = self._frequencies(cutoff)
        return self._by_cutoff[cutoff]

    def _frequencies(self, cutoff):
        start = _three_years_before(cutoff)
        scores, totals, halves = Counter(), Counter(), Counter()
        # FD first imports carry the declared availability clock. Corrected scores
        # carry a newer clock; the current results table cannot restore the prior version.
        for kickoff, available, score, total, half in self._games:
            if start <= kickoff < cutoff and available <= cutoff:
                scores[score] += 1
                totals[total] += 1
                if half is not None:
                    halves[half] += 1
        markets = {}
        for name, buckets, counts in (
            ("score", SCORE_BUCKETS, scores),
            ("total_goals", TOTAL_GOALS_BUCKETS, totals),
            ("half_full_time", HAFU_SELECTIONS, halves),
        ):
            size = sum(counts.values())
            markets[name] = (
                {bucket: (counts[bucket] + 1) / (size + len(buckets)) for bucket in buckets},
                size,
            )
        return markets


_MARKET_SUMMARY_KEYS = ("score", "total_goals", "half_full_time")
_MARKET_LEAGUE_MINIMUM = 30
_MARKET_BOOTSTRAP = {"unit": "utc_week", "replicates": 2_000, "seed": 3301}


def _market_weekly_interval(weekly_deltas):
    if not weekly_deltas:
        return []
    weeks = sorted(weekly_deltas)
    counts = np.asarray([len(weekly_deltas[week]) for week in weeks])
    sums = np.asarray(
        [[math.fsum(column) for column in zip(*weekly_deltas[week], strict=True)] for week in weeks]
    )
    # Draw entire UTC weeks and divide by the number of matches drawn.
    rng = np.random.default_rng(_MARKET_BOOTSTRAP["seed"])
    draws = rng.integers(len(weeks), size=(_MARKET_BOOTSTRAP["replicates"], len(weeks)))
    means = sums[draws].sum(axis=1) / counts[draws].sum(axis=1)[:, None]
    return np.quantile(means, [0.025, 0.975], axis=0).T.tolist()


def _market_group_summary(rows, market):
    decomposes = market in {"score", "half_full_time"}
    entries = [row[market] for row in rows]

    def mean(key):
        return fmean(entry[key] for entry in entries) if entries else None

    weekly_deltas = defaultdict(list)
    deltas = []
    for row, entry in zip(rows, entries, strict=True):
        day = instant(row["kickoff_utc"]).date()
        week = day - timedelta(days=day.weekday())
        delta = entry["model_log_loss"] - entry["baseline_log_loss"]
        loss = (delta,)
        if decomposes:
            outcome = entry["outcome_log_loss_difference"]
            loss = (delta, outcome, delta - outcome)
        weekly_deltas[week].append(loss)
        deltas.append(loss)

    differences = [fmean(column) for column in zip(*deltas, strict=True)]
    intervals = _market_weekly_interval(weekly_deltas)
    summary = {
        "n": len(entries),
        "model_log_loss": mean("model_log_loss"),
        "baseline_log_loss": mean("baseline_log_loss"),
        "difference": differences[0] if differences else None,
        "interval": intervals[0] if intervals else None,
        "model_accuracy": mean("model_hit"),
        "baseline_accuracy": mean("baseline_hit"),
        "weeks": len(weekly_deltas),
    }
    if market == "score":
        summary["top_five_accuracy"] = mean("top_five_hit")
    if market == "total_goals":
        summary["expected_goals"] = mean("expected_goals")
        summary["actual_goals"] = mean("actual_goals")
    if decomposes:
        summary["decomposition"] = {
            name: {
                "difference": differences[index] if differences else None,
                "interval": intervals[index] if intervals else None,
            }
            for index, name in enumerate(("outcome", "conditional"), start=1)
        }
    return summary


def summarize_markets(rows, *, missing_matrix):
    totals = {market: [] for market in _MARKET_SUMMARY_KEYS}
    leagues = defaultdict(lambda: defaultdict(list))
    for row in rows:
        for market in _MARKET_SUMMARY_KEYS:
            if row.get(market) is not None:
                totals[market].append(row)
                leagues[row["league"]][market].append(row)

    by_league = {}
    for league, markets in sorted(leagues.items()):
        active = {
            market: _market_group_summary(markets[market], market)
            for market in _MARKET_SUMMARY_KEYS
            if len(markets[market]) >= _MARKET_LEAGUE_MINIMUM
        }
        if active:
            by_league[league] = active

    return {
        "missing_matrix": missing_matrix,
        "total": {market: _market_group_summary(pairs, market) for market, pairs in totals.items()},
        "leagues": by_league,
        "bootstrap": dict(_MARKET_BOOTSTRAP),
    }


def summarize_formal_markets(market_rows, visible_scores, periods, *, missing_matrix=None):
    """Join legacy and current sidecars to exactly the official W/D/L scores in view."""
    names = {row["record_id"]: row["model_name"] for row in visible_scores}
    pairs = [row for row in market_rows if row["record_id"] in names]
    if GOAL_PRICING not in periods:
        missing = len(names) - len(pairs) if missing_matrix is None else missing_matrix
        return summarize_markets(pairs, missing_matrix=missing)
    groups = defaultdict(list)
    for row in pairs:
        groups[names[row["record_id"]]].append(row)
    counts = Counter(names.values())
    return {
        "by_formal_model": {
            name: summarize_markets(groups[name], missing_matrix=counts[name] - len(groups[name]))
            for name in periods
        }
    }
