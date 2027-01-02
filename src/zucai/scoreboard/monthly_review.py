"""Archive the owner's monthly review pages from frozen forecasts and finished ledgers.

The matches are exactly those of the monthly record (``monthly.build``). Odds are only a
comparison and nothing written here is read by a model.
"""

import logging

from zucai import daily_picks
from zucai.forecast_archive import _path
from zucai.predict.derive import crs, ttg
from zucai.predict.goal_pricing.evaluation import BUCKETS
from zucai.predict.hafu_share import HAFU_SELECTIONS
from zucai.scoreboard import monthly, monthly_review_render
from zucai.scoreboard.markets import (
    SCORE_BUCKETS,
    TOTAL_GOALS_BUCKETS,
    score_bucket,
    total_goals_bucket,
)
from zucai.scoreboard.score import OUTCOMES, instant
from zucai.scoreboard.weekly_metrics import read_odds
from zucai.sources.sporttery import BEIJING

LOG = logging.getLogger(__name__)


def quotes(database, scored):
    """Read the quotes while the restored database still exists. ``None`` skips this update."""
    try:
        # read_odds keeps one clock per match, so the last forecast before kickoff goes last.
        return read_odds(database, sorted(scored, key=lambda row: instant(row["generated_utc"])))
    except Exception:
        LOG.exception("每月复盘没读到赔率，这一班不更新，保留上一次的文件")
        return None


def _first_half(probabilities):
    halves = {side: sum(p for key, p in probabilities.items() if key[0] == side) for side in "hda"}
    return max(OUTCOMES, key=halves.__getitem__)


def _row(row, market, forecast, prices):
    odds = (row.get("market") or {}).get("probabilities")
    favourite, choice = row["favourite"], row["choice"]
    home_goals, away_goals = row["home_goals"], row["away_goals"]
    result = dict(
        kick=f"{row['kickoff']:%m-%d %H:%M}",
        league=row["league"],
        home=row["home"] or "主队",
        away=row["away"] or "客队",
        hg=home_goals,
        ag=away_goals,
        actual=row["actual"],
        pick=choice,
        p=row["confidence"],
        P=row["model_probabilities"],
        hit=row["hit"],
        fav=favourite,
        fp=odds[favourite] if odds else None,
        qp=odds[choice] if odds else None,
        fhit=row["market_hit"] if odds else None,
    )
    best = {pool: max(BUCKETS[pool], key=p.__getitem__) for pool, (_, p) in prices.items()}
    grid = forecast.get("score_matrix")
    for key, block, pool, classes, spread, actual in (
        ("score", "score", "crs", SCORE_BUCKETS, crs, score_bucket),
        ("goals", "total_goals", "ttg", TOTAL_GOALS_BUCKETS, ttg, total_goals_bucket),
    ):
        if (stored := market.get(block)) and stored.get("model_hit") is not None:
            real = actual(home_goals, away_goals)
            result[key], result[f"{key}_actual"] = stored["model_hit"], real
            if grid is not None:
                result[f"{key}_pick"] = max(classes, key=spread(grid).__getitem__)
            if pool in best:
                result[f"o_{key}"] = best[pool] == real
    if stored := market.get("score"):
        result["five"] = stored.get("top_five_hit")
    half = row.get("half_full_time") or {}
    # A scored half remains usable even if this batch predates the market ledger.
    if half.get("actual") and half.get("probabilities"):
        real, said = half["actual"], half["probabilities"]
        first = _first_half(said)
        result.update(hf_actual=real, half=first == real[0], half_pick=first)
        if "hafu" in best:
            result["o_half"] = _first_half(prices["hafu"][1]) == real[0]
        stored = market.get("half_full_time") or {}
        if stored.get("model_hit") is not None:
            result.update(
                hf=stored["model_hit"], hf_pick=max(HAFU_SELECTIONS, key=said.__getitem__)
            )
            if "hafu" in best:
                result["o_hf"] = best["hafu"] == real
    return result


def rows(matches, markets, forecasts, prices):
    """One flat record per match and month, in the names the page uses."""
    frozen = {(r["match_id"], r["batch_id"]): r for r in forecasts}
    return {
        month: [
            _row(
                row,
                markets.get(row["record_id"], {}),
                frozen.get((row["match_id"], row["batch_id"]), {}),
                prices.get(row["match_id"], {}),
            )
            for row in group
        ]
        for month, group in matches.items()
    }


def update(archive, forecasts, at, prices, *, changes=()):
    """Never stop the scoreboard; any failure keeps the pages of the last good run."""
    if prices is None:
        return
    try:
        doc, matches = monthly.build(archive, forecasts, at)
        markets = {r["record_id"]: r for r in monthly._read(archive, "markets", {})}
        pages = monthly_review_render.build(
            rows(matches, markets, forecasts, prices),
            doc["months"],
            instant(at).astimezone(BEIJING),
            changes=changes,
        )
        _path(archive, "scoreboard/monthly_review").mkdir(exist_ok=True)
        files = {
            _path(archive, f"scoreboard/monthly_review/{name}.md"): text.encode()
            for name, text in pages.items()
        }
        daily_picks._write(archive, files)
    except Exception:
        LOG.exception("每月复盘没写成，保留上一次的文件")
