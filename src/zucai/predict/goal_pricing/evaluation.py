"""T142 held-out evaluation, including the isolated bookmaker comparison."""

from calendar import monthrange
from collections import Counter, defaultdict
from datetime import timedelta
from math import fsum, isclose, isfinite, log
from numbers import Integral

import numpy as np
from sqlalchemy import select

from zucai.league_registry import load_registry
from zucai.models import Match, Odds, Result
from zucai.predict.base import utc
from zucai.predict.derive import crs, ttg
from zucai.predict.hafu_share import HAFU_SELECTIONS, ht_outcome_from_scores
from zucai.sources.sporttery import OTHER_SCORES

BUCKETS = {
    "had": tuple("hda"),
    "crs": tuple(crs([[1.0]])),
    "ttg": tuple(ttg([[1.0]])),
    "hafu": HAFU_SELECTIONS,
}
MODELS = ("model", "team", "shots", "blind", "market", "score_only", "three_hours")
BOOTSTRAP = dict(unit="utc_week", replicates=2_000, seed=3301)
_OTHER_SCORE = {"h": "胜其他", "d": "平其他", "a": "负其他"}
_STORED_CRS_ALIASES = {
    _archived: _OTHER_SCORE[option[-1]] for option, _archived in OTHER_SCORES.items()
}


def actual_buckets(row):
    """Regular-time outcome bins, preserving absent or invalid half-time evidence."""
    actual = row.get("actual", row)
    if actual is None:
        return {}
    home, away = actual.get("home_goals"), actual.get("away_goals")
    if any(isinstance(n, bool) or not isinstance(n, Integral) or n < 0 for n in (home, away)):
        return {}
    result = "h" if home > away else "a" if home < away else "d"
    score = f"{home}:{away}"
    buckets = dict(
        had=result,
        crs=score if score in BUCKETS["crs"] else _OTHER_SCORE[result],
        ttg=str(home + away) if home + away < 7 else "7+",
    )
    half_home, half_away = actual.get("ht_home_goals"), actual.get("ht_away_goals")
    half = ht_outcome_from_scores(half_home, half_away)
    if half is not None and float(half_home) <= home and float(half_away) <= away:
        buckets["hafu"] = half + result
    return buckets


def _fd_baseline_routes():
    # T134 uses the same approved pairs from the competition register.
    domestic = {"欧洲联赛及升降级", "欧洲以外联赛及升降级"}
    return {
        (mapping["code"], row["project_name"])
        for row in load_registry()["competitions"]
        if row["master_fields"]["赛事类型"] in domestic
        for mapping in row["mappings"]
        if mapping["provider"] == "fd" and mapping["status"] == "verified"
    }


class Comparisons:
    def __init__(self, session):
        self.session = session
        self._fd = self._fd_results()
        self._blind = {}

    def _fd_results(self):
        routes = _fd_baseline_routes()
        query = (
            select(
                Match.match_id,
                Match.league,
                Match.kickoff_utc,
                Result.available_utc,
                Result.home_goals,
                Result.away_goals,
                Result.ht_home_goals,
                Result.ht_away_goals,
            )
            .join(Result, Result.match_id == Match.match_id)
            .where(
                Match.source == "fd",
                Match.status == "finished",
                (Match.result_provider == "fd") | Match.result_provider.is_(None),
                Result.available_source.in_(("assumed", "captured", "published")),
                Result.available_utc.is_not(None),
            )
        )
        results = []
        for row in self.session.execute(query).mappings():
            parts = row["match_id"].split(":", 2)
            if (
                len(parts) != 3
                or parts[0] != "fd"
                or not parts[2]
                or (parts[1], row["league"]) not in routes
            ):
                continue
            try:
                kickoff, known = utc(row["kickoff_utc"]), utc(row["available_utc"])
            except (TypeError, ValueError, OverflowError):
                continue
            if known > kickoff and (buckets := actual_buckets(row)):
                results.append((kickoff, known, buckets))
        return results

    def blind(self, cutoff):
        """Verified domestic FD match frequencies in the preceding three calendar years."""
        end = utc(cutoff)
        if end not in self._blind:
            year = end.year - 3
            start = end.replace(year=year, day=min(end.day, monthrange(year, end.month)[1]))
            counts = {pool: Counter() for pool in BUCKETS}
            for kickoff, known, buckets in self._fd:
                if start <= kickoff < end and known <= end:
                    for pool, realized in buckets.items():
                        counts[pool][realized] += 1
            probabilities = {}
            for pool, choices in BUCKETS.items():
                total = counts[pool].total() + len(choices)
                probabilities[pool] = {
                    choice: (counts[pool][choice] + 1) / total for choice in choices
                }
            self._blind[end] = probabilities
        return self._blind[end]

    def markets(self, fixtures):
        """Use the last complete pre-kickoff JC snapshot per market, all comparison only."""
        links = {}
        for fixture in fixtures:
            key = fixture["match_id"]
            canonical = (key, utc(fixture["kickoff_utc"]))
            for member in fixture.get("member_ids", (key,)):
                if member.startswith("jc:") and links.setdefault(member, canonical) != canonical:
                    raise ValueError(f"竞彩对照场次关联不唯一：{member}")
        ids = sorted(links)
        snapshots = defaultdict(dict)
        clocks = {}

        def parsed(value):
            if value not in clocks:
                clocks[value] = utc(value)
            return clocks[value]

        for start in range(0, len(ids), 500):
            query = (
                select(
                    Odds.match_id,
                    Odds.pool,
                    Odds.snapshot_utc,
                    Odds.selection,
                    Odds.price,
                    Match.kickoff_utc,
                )
                .join(Match, Match.match_id == Odds.match_id)
                .where(
                    Match.source == "jc",
                    Odds.match_id.in_(ids[start : start + 500]),
                    Odds.pool.in_(tuple(BUCKETS)),
                    Odds.line == 0,
                )
            )
            for member, pool, clock, selection, price, actual_kickoff in self.session.execute(
                query
            ):
                canonical, kickoff = links[member]
                try:
                    stamp = parsed(clock)
                    if stamp >= min(kickoff, parsed(actual_kickoff)):
                        continue
                except (TypeError, ValueError, OverflowError):
                    continue
                if pool == "crs":
                    selection = _STORED_CRS_ALIASES.get(selection, selection)
                snapshot = snapshots[canonical, pool, stamp, member]
                if selection in snapshot and snapshot[selection] != price:
                    snapshot[selection] = None
                else:
                    snapshot[selection] = price

        complete = defaultdict(list)
        for (canonical, pool, stamp, _), snapshot in snapshots.items():
            choices = BUCKETS[pool]
            if set(snapshot) != set(choices) or any(
                value is None or not isfinite(value) or value <= 1 for value in snapshot.values()
            ):
                continue
            inverse = {choice: 1 / snapshot[choice] for choice in choices}
            total = fsum(inverse.values())
            complete[canonical, pool, stamp].append(
                {choice: p / total for choice, p in inverse.items()}
            )
        output = defaultdict(dict)
        for (canonical, pool, _stamp), quotes in sorted(complete.items(), reverse=True):
            if all(quote == quotes[0] for quote in quotes[1:]):
                output[canonical].setdefault(pool, quotes[0])
        return dict(output)


def _score(rows):
    """Compute loss and hit once per match and pool for all report scopes."""
    scored = []
    seen = set()
    for row in sorted(rows, key=lambda item: (item["kickoff_utc"], item["match_id"])):
        key = row["match_id"]
        if key in seen:
            raise ValueError(f"留出窗口重复比赛：{key}")
        seen.add(key)
        stamp = utc(row["kickoff_utc"]).date()
        week = stamp - timedelta(days=stamp.weekday())
        buckets = actual_buckets(row)
        marks = defaultdict(dict)
        for pool, outcome in buckets.items():
            choices = BUCKETS[pool]
            for name in MODELS:
                model = row["probabilities"].get(name) or {}
                if (probabilities := model.get(pool)) is None:
                    continue
                if (
                    set(probabilities) != set(choices)
                    or any(
                        not isfinite(value) or value < 0 or value > 1
                        for value in probabilities.values()
                    )
                    or not isclose(fsum(probabilities.values()), 1, abs_tol=1e-8)
                ):
                    raise ValueError(f"{key} {name} {pool} 不是完整的归一化概率")
                pick = max(choices, key=probabilities.__getitem__)
                marks[pool][name] = (-log(max(probabilities[outcome], 1e-15)), pick == outcome)
        scored.append((row, week, buckets, marks))
    return scored


def _average(numbers):
    return fsum(numbers) / len(numbers) if numbers else None


def _paired(observations, comparator, *, intervals):
    blocks = defaultdict(list)
    for week, scores in observations:
        if "model" in scores and comparator in scores:
            blocks[week].append(scores["model"][0] - scores[comparator][0])
    counts = np.asarray([len(blocks[week]) for week in sorted(blocks)])
    sums = np.asarray([fsum(blocks[week]) for week in sorted(blocks)])
    n = int(counts.sum())
    interval = None
    if intervals and len(counts) >= 2:
        picks = np.random.default_rng(BOOTSTRAP["seed"]).integers(
            len(counts), size=(BOOTSTRAP["replicates"], len(counts))
        )
        samples = sums[picks].sum(axis=1) / counts[picks].sum(axis=1)
        interval = np.quantile(samples, (0.025, 0.975)).tolist()
    return dict(
        n=n,
        blocks=len(blocks),
        difference=float(sums.sum() / n) if n else None,
        interval=interval,
    )


def _summarize(scored, *, intervals=False):
    markets = {}
    for pool in BUCKETS:
        observations = [
            (week, scores[pool]) for _, week, actual, scores in scored if pool in actual
        ]
        values = {name: [] for name in MODELS}
        for _, scores in observations:
            for name, pair in scores.items():
                values[name].append(pair)
        markets[pool] = dict(
            eligible=len(observations),
            models={
                name: dict(
                    n=len(scores),
                    log_loss=_average([loss for loss, _ in scores]),
                    top_accuracy=_average([hit for _, hit in scores]),
                )
                for name, scores in values.items()
            },
            paired={
                name: _paired(observations, name, intervals=intervals)
                for name in MODELS
                if name != "model"
            },
        )
    return markets


def _mean_goals(pairs):
    expected = _average([entry[0] for entry in pairs])
    observed = _average([entry[1] for entry in pairs])
    return dict(
        n=len(pairs),
        expected=expected,
        observed=observed,
        absolute_gap=abs(expected - observed) if expected is not None else None,
    )


def _calibration(scored):
    pairs, one_one = [], []
    predicted_one_one = hit_one_one = 0
    for row, _, _, marks in scored:
        if "model" not in marks.get("crs", {}) or (grid := row.get("score_matrix")) is None:
            continue
        actual = row["actual"]
        goal_prediction = row["expected_home_goals"] + row["expected_away_goals"]
        goal_actual = actual["home_goals"] + actual["away_goals"]
        pairs.append((goal_prediction, goal_actual))
        is_one_one = actual["home_goals"] == actual["away_goals"] == 1
        one_one.append((grid[1][1], is_one_one))
        best = max(
            (probability, -home, -away)
            for home, line in enumerate(grid)
            for away, probability in enumerate(line)
        )
        if best[1:] == (-1, -1):
            predicted_one_one += 1
            hit_one_one += is_one_one
    order = sorted(range(len(pairs)), key=lambda index: pairs[index][0])
    groups = np.array_split(np.asarray(order, dtype=int), 3)
    return dict(
        mean_goals=_mean_goals(pairs),
        goal_tertiles=[_mean_goals([pairs[index] for index in group]) for group in groups],
        draw_1_1=dict(
            **_mean_goals(one_one),
            first_choice_n=predicted_one_one,
            first_choice_hits=hit_one_one,
        ),
    )


def _comparison_gate(markets, name):
    by_market = {}
    for pool, market in markets.items():
        comparison = market["paired"][name]
        upper = comparison["interval"][1] if comparison["interval"] else None
        threshold = 0.005 if pool == "had" and name in ("team", "shots") else 0.0
        within = upper is not None and (upper <= threshold if threshold else upper < 0)
        complete = name != "blind" or comparison["n"] == market["eligible"]
        by_market[pool] = dict(
            n=comparison["n"],
            eligible=market["eligible"],
            interval_upper=upper,
            threshold=threshold,
            passed=within and complete,
        )
    return dict(passed=all(rule["passed"] for rule in by_market.values()), by_market=by_market)


def _calibration_gate(calibration):
    def within(name, measures, threshold):
        gaps = [metric["absolute_gap"] for metric in measures]
        return name, dict(
            threshold=threshold,
            absolute_gaps=gaps,
            passed=all(gap is not None and gap <= threshold for gap in gaps),
        )

    checks = dict(
        [
            within("mean_goals", [calibration["mean_goals"]], 0.05),
            within("goal_tertiles", calibration["goal_tertiles"], 0.12),
            within("draw_1_1", [calibration["draw_1_1"]], 0.015),
        ]
    )
    return dict(passed=all(rule["passed"] for rule in checks.values()), checks=checks)


def evaluate(rows, *, leakage):
    """Report held-out comparisons. Odds and sensitivity variants never enter the gates."""
    scored = _score(rows)
    markets = _summarize(scored, intervals=True)
    league_groups, tier_groups = defaultdict(list), defaultdict(list)
    statistics_groups = dict(available=[], missing=[])
    available = Counter()
    for entry in scored:
        row = entry[0]
        league, tier = row["league"], row.get("stat_tier") or "none"
        league_groups[league].append(entry)
        tier_groups[tier].append(entry)
        statistics_groups["missing" if tier == "none" else "available"].append(entry)
        available[league] += tier != "none"
    calibration = _calibration(scored)
    gates = {name: _comparison_gate(markets, name) for name in ("team", "shots", "blind")}
    gates["calibration"] = _calibration_gate(calibration)
    checked = leakage.get("checked")
    used = leakage.get("used_after_cutoff")
    gates["leakage"] = dict(
        leakage,
        required_matches=200,
        passed=(
            type(checked) is int
            and checked >= 200
            and leakage.get("identical") is True
            and type(used) is int
            and used == 0
        ),
    )
    return dict(
        n=len(scored),
        bootstrap=dict(BOOTSTRAP),
        markets=markets,
        by_league={league: _summarize(group) for league, group in sorted(league_groups.items())},
        by_stat_tier={tier: _summarize(group) for tier, group in sorted(tier_groups.items())},
        by_statistics={name: _summarize(group) for name, group in statistics_groups.items()},
        league_statistics_coverage={
            league: dict(
                n=len(rows), with_statistics=available[league], share=available[league] / len(rows)
            )
            for league, rows in sorted(league_groups.items())
        },
        calibration=calibration,
        gates=gates,
        passed=all(gate["passed"] for gate in gates.values()),
    )
