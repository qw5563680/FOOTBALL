"""Metrics for the read-only weekly report. Bookmaker quotes stay in this module."""

import math
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from statistics import fmean

import numpy as np

from zucai.predict.derive import crs, had, hafu, ttg
from zucai.predict.goal_pricing.evaluation import _STORED_CRS_ALIASES, BUCKETS, actual_buckets
from zucai.scoreboard.score import instant
from zucai.sources.sporttery import BEIJING

POOLS = dict(had="胜平负", crs="比分（31 档）", ttg="总进球（8 档）", hafu="半全场（9 档）")
MODELS = {
    "formal": "正式模型",
    "odds": "竞彩赔率（只作对照）",
    "blind": "闭眼基线",
    "shadow": "旧模型（后台）",
    "fallback": "旧模型顶班",
    "old_formal": "旧模型正式",
}
COMPARISONS = {
    "formal_odds": ("formal", "odds", "正式模型 − 竞彩赔率"),
    "formal_blind": ("formal", "blind", "正式模型 − 闭眼基线"),
    "formal_shadow": ("formal", "shadow", "新旧同场"),
    "absence": ("with_absences", "without_absences", "带伤停 − 不带伤停"),
}
BOOTSTRAP = dict(unit="beijing_kickoff_day", replicates=2000, seed=3301, minimum_matches=30)
MARKET_FIELDS = dict(crs="score", ttg="total_goals", hafu="half_full_time")


def read_odds(database, rows):
    """Use one complete JC quote per pool at or before the formal generation time."""
    clocks = {
        r["match_id"]: instant(r["generated_utc"])
        for r in rows
        if r.get("jc_sale_status") != "not_yet_on_sale"
    }
    snapshots = defaultdict(dict)
    uri = Path(database).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        ids = sorted(clocks)
        for start in range(0, len(ids), 500):
            group = ids[start : start + 500]
            placeholders = ",".join("?" for _ in group)
            for key, pool, raw_stamp, label, price in db.execute(
                "SELECT o.match_id,o.pool,o.snapshot_utc,o.selection,o.price "
                "FROM odds o JOIN matches m USING(match_id) WHERE m.source='jc' "
                "AND o.line=0 AND o.pool IN ('had','crs','ttg','hafu') "
                f"AND o.match_id IN ({placeholders})",
                group,
            ):
                try:
                    stamp = instant(raw_stamp)
                except (ValueError, TypeError, OverflowError):
                    continue
                if stamp > clocks[key]:
                    continue
                if pool == "crs":
                    label = _STORED_CRS_ALIASES.get(label, label)
                prices = snapshots[key, pool, stamp]
                prices[label] = None if label in prices and prices[label] != price else price
    result = defaultdict(dict)
    for (match_id, pool, stamp), prices in sorted(snapshots.items(), reverse=True):
        if pool in result[match_id] or set(prices) != set(BUCKETS[pool]):
            continue
        if any(
            price is None or not math.isfinite(price) or price <= 1 for price in prices.values()
        ):
            continue
        weights = {label: 1 / prices[label] for label in BUCKETS[pool]}
        total = math.fsum(weights.values())
        result[match_id][pool] = (
            stamp.isoformat(),
            {key: weight / total for key, weight in weights.items()},
        )
    return result


def probability_scores(probabilities, result):
    scores = {}
    for pool, actual in actual_buckets(result).items():
        if distribution := probabilities.get(pool):
            choices = BUCKETS[pool]
            scores[pool] = {
                "log_loss": -math.log(max(distribution[actual], 1e-15)),
                "hit": max(choices, key=distribution.__getitem__) == actual,
            }
    return scores


def _top_five(grid, result):
    scores = sorted((-p, h, a) for h, row in enumerate(grid) for a, p in enumerate(row))[:5]
    actual = result["home_goals"], result["away_goals"]
    return any((h, a) == actual for _, h, a in scores)


def _actual_goals(result):
    return result["home_goals"] + result["away_goals"]


def shadow_scores(row, result):
    if not row or row["status"] != "predicted" or row.get("score_matrix") is None:
        return {}
    grid = row["score_matrix"]
    half = row.get("half_full_time") or {}
    scores = probability_scores(
        {
            "had": had(grid),
            "crs": crs(grid),
            "ttg": ttg(grid),
            "hafu": hafu(grid, half["share"]) if half.get("status") == "experimental" else None,
        },
        result,
    )
    scores["crs"]["top_five_hit"] = _top_five(grid, result)
    scores["ttg"].update(
        expected_goals=math.fsum(
            (h + a) * p for h, row in enumerate(grid) for a, p in enumerate(row)
        ),
        actual_goals=_actual_goals(result),
    )
    return scores


def odds_scores(quotes, result):
    scores = probability_scores({pool: prices for pool, (_, prices) in quotes.items()}, result)
    actual = actual_buckets(result)
    for pool, block in scores.items():
        stamp, probabilities = quotes[pool]
        block["snapshot_utc"] = stamp
        if pool == "crs":
            order = sorted(BUCKETS[pool], key=probabilities.__getitem__, reverse=True)
            block["top_five_hit"] = actual[pool] in order[:5]
        if pool == "ttg":
            block.update(
                expected_goals_lower_bound=math.fsum(
                    n * probabilities[label] for n, label in enumerate(BUCKETS[pool])
                ),
                actual_goals=_actual_goals(result),
            )
    return scores


def archived_scores(score, market, result):
    """Use the recorded model and blind scores. Do not regenerate a blind prior."""
    model, blind = {}, {}
    actual = actual_buckets(result)
    forecast = score["model"]
    model["had"] = dict(
        log_loss=forecast["log_loss"],
        hit=max(BUCKETS["had"], key=forecast["probabilities"].__getitem__) == score["actual"],
    )
    for pool, field in MARKET_FIELDS.items():
        if (block := market.get(field)) and block["actual"] == actual.get(pool):
            model[pool] = dict(log_loss=block["model_log_loss"], hit=block["model_hit"])
            blind[pool] = dict(log_loss=block["baseline_log_loss"], hit=block["baseline_hit"])
            for key in ("top_five_hit", "expected_goals", "actual_goals"):
                if key in block:
                    model[pool][key] = block[key]
            if pool == "crs" and (delta := block.get("outcome_log_loss_difference")) is not None:
                # The score sidecar froze model loss minus the three-year outcome prior.
                blind["had"] = dict(
                    log_loss=forecast["log_loss"] - delta, hit=score["actual"] == "h"
                )
            if pool == "ttg":
                blind[pool]["actual_goals"] = block["actual_goals"]
    half = score.get("half_full_time") or {}
    if (
        "hafu" not in model
        and half.get("status") == "scored"
        and half["actual"] == actual.get("hafu")
    ):
        model["hafu"] = dict(
            log_loss=half["log_loss"],
            hit=max(BUCKETS["hafu"], key=half["probabilities"].__getitem__) == half["actual"],
        )
    return model, blind


def _average(rows):
    def mean(key):
        values = [row[key] for row in rows if key in row]
        return fmean(values) if values else None

    return {
        "n": len(rows),
        "log_loss": mean("log_loss"),
        "hit_rate": mean("hit"),
        "top_five_hit_rate": mean("top_five_hit"),
        "expected_goals": mean("expected_goals"),
        "expected_goals_lower_bound": mean("expected_goals_lower_bound"),
        "actual_goals": mean("actual_goals"),
    }


def _pair(rows, pool, first, second):
    days = defaultdict(list)
    for row in rows:
        a, b = (row["scores"].get(name, {}).get(pool) for name in (first, second))
        if a is not None and b is not None:
            day = instant(row["kickoff_utc"]).astimezone(BEIJING).date()
            days[day].append(a["log_loss"] - b["log_loss"])
    n = sum(map(len, days.values()))
    if n < BOOTSTRAP["minimum_matches"]:
        return dict(n=n, status="too_few_matches", difference=None, ci95=None)
    counts = np.array([len(days[day]) for day in sorted(days)])
    sums = np.array([math.fsum(days[day]) for day in sorted(days)])
    rng = np.random.default_rng(BOOTSTRAP["seed"])
    draws = rng.integers(len(days), size=(BOOTSTRAP["replicates"], len(days)))
    averages = sums[draws].sum(axis=1) / counts[draws].sum(axis=1)
    return dict(
        n=n,
        status="measured",
        difference=float(sums.sum() / n),
        ci95=np.quantile(averages, [0.025, 0.975]).tolist(),
    )


def summarize(rows):
    return {
        pool: {
            "models": {
                name: _average(
                    [
                        block
                        for r in rows
                        if (block := r["scores"].get(name, {}).get(pool)) is not None
                    ]
                )
                for name in MODELS
            },
            "comparisons": {
                key: _pair(rows, pool, first, second)
                for key, (first, second, _label) in COMPARISONS.items()
            },
        }
        for pool in POOLS
    }
