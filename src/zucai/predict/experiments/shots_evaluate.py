"""Paired weekly evaluation for the offline T130 replay."""

import math
from collections import Counter, defaultdict

import numpy as np

from zucai.predict.base import utc
from zucai.predict.derive import crs, ttg
from zucai.predict.experiments.metrics import paired, summarize
from zucai.predict.experiments.parallel import SOT_LEAGUES

SEASONS = ("2324", "2425", "2526")
HOLDOUT = SEASONS[:2]
POLICIES = ("conservative", "three_hours")
MODELS = ("baseline", "candidate")
BOOTSTRAP = {"replicates": 2000, "seed": 3301}
ADDITIONAL_MARKETS = ("total_goals", "score")


def additional_log_loss(row):
    """Score the realized 竞彩 buckets from paired normalized score matrices."""
    home, away = row.get("home_goals"), row.get("away_goals")
    baseline, candidate = row.get("baseline_score_matrix"), row.get("candidate_score_matrix")
    if home is None or away is None or baseline is None or candidate is None:
        return None
    baseline_scores, candidate_scores = crs(baseline), crs(candidate)
    score = f"{home}:{away}"
    if score not in baseline_scores:
        score = "胜其他" if home > away else "负其他" if home < away else "平其他"
    goals = str(home + away) if home + away < 7 else "7+"
    probabilities = {
        "total_goals": (goals, ttg(baseline)[goals], ttg(candidate)[goals]),
        "score": (score, baseline_scores[score], candidate_scores[score]),
    }
    return {
        name: {
            "outcome": outcome,
            "difference": math.log(before) - math.log(after) if before and after else None,
            "reason": None if before and after else "nonfinite_loss",
        }
        for name, (outcome, before, after) in probabilities.items()
    }


def _additional_summary(rows):
    blocks = defaultdict(list)
    for row in rows:
        if scores := row["additional_log_loss"]:
            kickoff = utc(row["kickoff_utc"]).normalize()
            week = kickoff - np.timedelta64(kickoff.day_of_week, "D")
            blocks[week].append([scores[name]["difference"] for name in ADDITIONAL_MARKETS])

    weeks = sorted(blocks)
    counts = np.array([len(blocks[week]) for week in weeks])
    n = int(counts.sum())
    metadata = dict(n=n, blocks=len(weeks), unit="utc_week", **BOOTSTRAP)
    if not n:
        return {
            name: dict(metadata, difference=None, interval=None, reason="no_paired_observations")
            for name in ADDITIONAL_MARKETS
        }

    totals = np.array([np.array(blocks[week], dtype=float).sum(axis=0) for week in weeks])
    picks = np.random.default_rng(BOOTSTRAP["seed"]).integers(
        len(weeks), size=(BOOTSTRAP["replicates"], len(weeks))
    )
    draws = counts[picks].sum(axis=1)
    output = {}
    for name, values in zip(ADDITIONAL_MARKETS, totals.T, strict=True):
        if not np.isfinite(values).all():
            output[name] = dict(metadata, difference=None, interval=None, reason="nonfinite_loss")
        else:
            interval = (
                np.quantile(values[picks].sum(axis=1) / draws, [0.025, 0.975]).tolist()
                if len(weeks) >= 2
                else None
            )
            output[name] = dict(
                metadata,
                difference=float(values.sum() / n),
                interval=interval,
                reason=None if interval is not None else "insufficient_blocks",
            )
    return output


def _group(rows):
    common, excluded = [], Counter()
    for row in rows:
        if row["actual"] is None or not all(row["variants"].values()):
            excluded[row["reason"]] += 1
        else:
            common.append(row)
    denominator = len(rows)
    known = sum(row["has_sot"] for row in rows)
    models = {}
    for name in MODELS:
        scored = summarize(common, name)
        # A zero probability on the realized result leaves the Log Loss unbounded.
        models[name] = {
            key: value if value is None or math.isfinite(value) else None
            for key, value in scored.items()
            if key in ("log_loss", "brier", "top_accuracy")
        }
    return {
        "models": models,
        "paired": paired(common, "candidate", "baseline", **BOOTSTRAP),
        "additional_log_loss": _additional_summary(common),
        "prediction_coverage": len(common) / denominator if denominator else 0.0,
        "shot_coverage": {
            "matches": known,
            "total": denominator,
            "share": known / denominator if denominator else 0.0,
        },
        "excluded": dict(sorted(excluded.items())),
    }


def _input_by_policy(rows, leagues):
    grouped = {policy: {} for policy in POLICIES}
    for row in rows:
        item = grouped[row["policy"]]
        match_id = row["match_id"]
        season = str(row["season"])
        if match_id in item:
            raise ValueError(f"同一可知口径下比赛编号重复 {match_id}")
        if row["league"] not in leagues or season not in SEASONS:
            raise ValueError(f"比赛超出射正回放的联赛与赛季范围 {match_id}")
        actual = row["actual"]
        if actual is not None and (type(actual) is not int or not 0 <= actual <= 2):
            raise ValueError(f"实际赛果须为胜平负结算编号 {match_id}")
        item[match_id] = {
            **row,
            "season": season,
            "reason": row.get("reason") or "prediction_missing",
            "variants": {
                name: None if row[name] is None else {"probabilities": row[name]} for name in MODELS
            },
            "additional_log_loss": (
                row["additional_log_loss"]
                if "additional_log_loss" in row
                else additional_log_loss(row)
            ),
        }
    primary, sensitivity = (grouped[policy] for policy in POLICIES)
    fields = (
        "league",
        "season",
        "kickoff_utc",
        "actual",
        "has_sot",
        "baseline",
        "home_goals",
        "away_goals",
        "baseline_score_matrix",
    )
    if primary.keys() != sensitivity.keys() or any(
        any(row.get(key) != sensitivity[match_id].get(key) for key in fields)
        for match_id, row in primary.items()
    ):
        raise ValueError("两种可知口径必须使用同一场比赛、结算与正式预测")
    return {
        policy: sorted(items.values(), key=lambda row: (row["kickoff_utc"], row["match_id"]))
        for policy, items in grouped.items()
    }


def _policy_summary(rows, leagues):
    return {
        "overall": _group(rows),
        "by_season": {
            season: _group([row for row in rows if row["season"] == season]) for season in SEASONS
        },
        "by_league": {
            league: _group([row for row in rows if row["league"] == league]) for league in leagues
        },
    }


def _adoption_gate(rows, summary, leagues, full_span):
    holdout = paired(
        [row for row in rows if row["season"] in HOLDOUT], "candidate", "baseline", **BOOTSTRAP
    )
    intervals = {
        league: (group["paired"]["log_loss"] or {}).get("interval")
        for league, group in summary["by_league"].items()
    }
    interval = (holdout["log_loss"] or {}).get("interval")
    harmed = [league for league, bounds in intervals.items() if bounds and bounds[0] > 0]
    represented = {
        (row["season"], row["league"])
        for row in rows
        if row["actual"] is not None and all(row["variants"].values())
    }
    complete = (
        full_span
        and set(leagues) == set(SOT_LEAGUES)
        and represented == {(season, league) for season in SEASONS for league in SOT_LEAGUES}
        and interval is not None
        and all(bounds is not None for bounds in intervals.values())
    )
    status = "insufficient_evidence"
    if complete:
        status = "pass" if interval[1] < 0 and not harmed else "fail"
    return {
        "status": status,
        "holdout_seasons": list(HOLDOUT),
        "holdout": holdout,
        "harmed_leagues": harmed,
    }


def evaluate_shots(rows, *, leagues, full_span=False):
    """Use the conservative policy for the preregistered adoption gate."""
    grouped = _input_by_policy(rows, leagues)
    policies = {policy: _policy_summary(items, leagues) for policy, items in grouped.items()}
    gate = _adoption_gate(grouped["conservative"], policies["conservative"], leagues, full_span)
    return {"policies": policies, "gate": gate}
