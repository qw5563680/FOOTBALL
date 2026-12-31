"""Read-only, post-replay comparisons: upsets and picks (T257), draws and kinds (T274)."""

import argparse
import json
import math
import random
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from itertools import combinations, product
from pathlib import Path

from zucai import daily_picks
from zucai.predict.goal_pricing.same_level_form import competition_kind
from zucai.scoreboard.score import OUTCOMES, instant, outcome
from zucai.sources.sporttery import BEIJING

BASELINE = "t148-v1"
FINAL = "t164-v1"
MARKET = "market"
SEED, DRAWS = 3301, 2_000
VALUE = 1.05
# Fixed before the exam. Only DRAW_LINE gets a verdict, the others are printed for reference.
DRAW_LINES, DRAW_LINE = (0.27, 0.28, 0.29, 0.30), 0.29
KINDS = {
    "league": "联赛",
    "cup": "国内杯赛",
    "uefa": "欧战",
    "national": "国家队",
    "other": "别的",
}


@dataclass(frozen=True)
class Forecast:
    kickoff: date
    cutoff: datetime
    score: str
    result: str
    models: dict
    league: str


@dataclass(frozen=True)
class Game:
    match_id: str
    day: str
    odds: dict
    probabilities: dict
    result: str
    score: str = ""
    jc_match_id: int | None = None
    home: str = ""
    away: str = ""
    single_open: bool = False
    known: bool = False
    league: str = ""

    @property
    def favourite(self):
        # A short price on the draw never makes a team the favourite.
        return max("ha", key=self.probabilities[MARKET].__getitem__)

    def win_chance(self, source):
        return self.probabilities[source][self.favourite]


def _models(folder, model):
    selected = json.loads((folder / "summary.json").read_bytes())["selected"]
    if model == BASELINE:
        return (BASELINE,)
    parameters = folder / f"goal_pricing_{FINAL}.json"
    if (
        model != FINAL
        or not parameters.is_file()
        or parameters.is_symlink()
        or json.loads(parameters.read_bytes()).get("model_version") != FINAL
        or selected not in ("t164-a", "t164-b")
    ):
        raise ValueError(f"没有正式大考产物，只能算 {BASELINE}")
    return selected, BASELINE


def _beijing(value):
    return instant(value).astimezone(BEIJING).date()


def _forecasts(folder, models):
    forecasts = {}
    with (folder / "predictions.jsonl").open(encoding="utf-8") as stream:
        for row in map(json.loads, stream):
            key, actual = row["match_id"], row["actual"]
            if key in forecasts:
                raise ValueError(f"回放重复比赛 {key}")
            probabilities = {}
            for name in models:
                had = row["predictions"][name]["probabilities"]["had"]
                if (
                    set(had) != set(OUTCOMES)
                    or not all(0 <= p <= 1 for p in had.values())
                    or not math.isclose(sum(had.values()), 1, abs_tol=1e-8)
                ):
                    raise ValueError(f"{key} 的 {name} 胜平负概率无效")
                probabilities[name] = had
            forecasts[key] = Forecast(
                _beijing(row["kickoff_utc"]),
                instant(row["cutoff_utc"]),
                f"{actual['home_goals']}:{actual['away_goals']}",
                outcome(actual),
                probabilities,
                row.get("league", ""),
            )
    if not forecasts:
        raise ValueError("回放没有比赛")
    return forecasts


def _official(archive):
    root = archive / "state/catalogue"
    rows = {}
    found_page = False
    for path in sorted(root.glob("*/jc/**/*-p*.json")):
        if path.name.endswith(".meta.json") or "superseded" in path.relative_to(root).parts:
            continue
        found_page = True
        for row in json.loads(path.read_bytes())["value"]["matchResult"]:
            key = int(row["matchId"])
            if key in rows and rows[key] != row:
                raise ValueError(f"竞彩赛果页同一场内容不一致 {key}")
            rows[key] = row
    if not found_page:
        raise ValueError("数据存档中没有竞彩赛果页")
    return rows.values()


def _sale_day(day, number):
    weekday = "一二三四五六日".index(number[1])
    return (day - timedelta(days=(day.weekday() - weekday) % 7)).isoformat()


def _market(odds):
    inverse = {side: 1 / odds[side] for side in OUTCOMES}
    total = sum(inverse.values())
    return {side: value / total for side, value in inverse.items()}


def _odds(values):
    if not all(values):
        return None
    prices = dict(zip(OUTCOMES, map(float, values), strict=True))
    return prices if all(math.isfinite(v) and v > 0 for v in prices.values()) else None


def _first_results(db):
    first = {}
    for home, away, stamp in db.execute(
        "SELECT home_team_id, away_team_id, available_utc FROM matches "
        "JOIN results USING (match_id) WHERE available_utc IS NOT NULL"
    ):
        seen = datetime.fromisoformat(stamp)
        if seen.tzinfo is None:
            seen = seen.replace(tzinfo=UTC)
        for team in (home, away):
            first[team] = min(seen, first.get(team, seen))
    return first


def _match_index(db, forecasts):
    fixtures, pairs, twins = {}, defaultdict(list), defaultdict(set)
    for key, home, away, stamp, twin in db.execute(
        "SELECT match_id, home_team_id, away_team_id, kickoff_utc, counterpart_id FROM matches"
    ):
        if key in forecasts:
            fixtures[key] = home, away, _beijing(stamp)
            pairs[home, away].append(key)
        if twin and (key in forecasts or twin in forecasts):
            twins[key].add(twin)
            twins[twin].add(key)
    return fixtures, pairs, twins


def _jc_games(db, forecasts, fixtures, pairs, official):
    names, aliases = {}, defaultdict(set)
    for team, name, others in db.execute("SELECT id, name, aliases FROM teams"):
        names[team] = name
        for alias in [name, *json.loads(others or "[]")]:
            if alias:
                aliases[alias].add(team)
    first = _first_results(db)
    start = min(g.kickoff for g in forecasts.values())
    end = max(g.kickoff for g in forecasts.values())
    counts = dict.fromkeys(
        ("official", "not_paid", "no_odds", "unmatched", "ambiguous", "score_mismatch"), 0
    )
    leagues, games = Counter(), {}
    for row in official:
        day = date.fromisoformat(row["matchDate"])
        if not start <= day <= end:
            continue
        counts["official"] += 1
        if row["poolStatus"] != "Payout" or row.get("winFlag") not in ("H", "D", "A"):
            counts["not_paid"] += 1
            continue
        odds = _odds([row.get(side) for side in OUTCOMES])
        if not odds:
            counts["no_odds"] += 1
            continue
        home = aliases[row.get("allHomeTeam")] | aliases[row.get("homeTeam")]
        away = aliases[row.get("allAwayTeam")] | aliases[row.get("awayTeam")]
        # Never break an identity tie using the result.
        candidates = {
            key
            for pair in product(home, away)
            for key in pairs.get(pair, ())
            if abs((fixtures[key][2] - day).days) <= 2
        }
        if len(candidates) != 1:
            counts["ambiguous" if candidates else "unmatched"] += 1
            leagues[row["leagueNameAbbr"]] += 1
            continue
        key = candidates.pop()
        g = forecasts[key]
        if row.get("sectionsNo999") != g.score or row["winFlag"].lower() != g.result:
            counts["score_mismatch"] += 1
            leagues[row["leagueNameAbbr"]] += 1
            continue
        if key in games:
            raise ValueError(f"多条竞彩赛果对到同一场回放 {key}")
        h, a, _ = fixtures[key]
        games[key] = Game(
            match_id=key,
            jc_match_id=row["matchId"],
            day=_sale_day(day, row["matchNumStr"]),
            home=names[h],
            away=names[a],
            score=g.score,
            result=g.result,
            odds=odds,
            probabilities={**g.models, MARKET: _market(odds)},
            single_open=str(row.get("bettingSingle")) == "1",
            known=all(t in first and first[t] < g.cutoff for t in (h, a)),
            league=g.league,
        )
    games = sorted(games.values(), key=lambda g: (g.day, g.match_id))
    coverage = dict(
        **counts,
        start=start.isoformat(),
        end=end.isoformat(),
        forecasts=len(forecasts),
        matched=len(games),
        unmatched_by_league=dict(leagues),
        days=len({g.day for g in games}),
        single_open=sum(g.single_open for g in games),
        unknown=sum(not g.known for g in games),
        mean_return=_mean_return(games),
    )
    return games, coverage


def _closing_games(db, forecasts, fixtures, twins):
    # This reference covers the entire replay, including games not offered by JC.
    prices = {
        key: _odds([h, d, a])
        for key, h, d, a in db.execute(
            "SELECT match_id, h, d, a FROM closing_odds WHERE bookmaker='Avg' AND pool='had'"
        )
    }
    for key, (_, _, kickoff) in fixtures.items():
        for other in (key, *sorted(twins.get(key, ()))):
            if odds := prices.get(other):
                g = forecasts[key]
                yield Game(
                    key,
                    kickoff.isoformat(),
                    odds,
                    {**g.models, MARKET: _market(odds)},
                    g.result,
                    g.score,
                )
                break


def _threshold(chances):
    """First count whose inclusive Poisson-binomial upper tail is strictly below 5%."""
    if not chances:
        return None
    mass = [1.0]
    for p in chances:
        mass.append(0.0)
        for k in range(len(mass) - 1, 0, -1):
            mass[k] = mass[k] * (1 - p) + mass[k - 1] * p
        mass[0] *= 1 - p
    tail = 0.0
    for k in reversed(range(len(mass))):
        tail += mass[k]
        if tail >= 0.05:
            return k + 1


def _interval(by_day, statistic):
    """Resample complete days, keeping both picks and their outcomes fixed."""
    if not by_day:
        return None
    cells = [by_day[day] for day in sorted(by_day)]
    rng = random.Random(SEED)
    draws = sorted(statistic([rng.choice(cells) for _ in cells]) for _ in range(DRAWS))
    return [draws[DRAWS // 40], draws[-1 - DRAWS // 40]]


def _skill(hits, chances, expected_model):
    expected = math.fsum(chances)
    threshold = _threshold(chances)
    if not chances:
        verdict = "没有样本"
    elif hits >= threshold:
        verdict = "看得出本事"
    elif hits > expected:
        verdict = "多中了一些，仍看不出本事"
    else:
        verdict = "不如赔率"
    return dict(
        expected_model=expected_model, expected_market=expected, threshold=threshold, skill=verdict
    )


def _tally(games):
    return dict(
        hits=sum(g.result != g.favourite for g in games),
        big=sum(g.result not in (g.favourite, "d") for g in games),
    )


def _upset(game):
    return game.result != game.favourite


def _drawn(game):
    return game.result == "d"


def _compare(hot, picks, left, right, caught=_upset):
    by_day = dict.fromkeys((g.day for g in hot), 0)
    for source, sign in ((left, 1), (right, -1)):
        for g in picks[source]:
            by_day[g.day] += sign * caught(g)
    overlap = {g.match_id for g in picks[left]} & {g.match_id for g in picks[right]}
    interval = _interval(by_day, sum) if picks[left] else None
    rival = "赔率" if right == MARKET else right
    if interval is None:
        verdict = "没有样本"
    elif interval[0] > 0:
        verdict = f"比{rival}会抓"
    elif interval[1] < 0:
        verdict = f"不如{rival}"
    else:
        verdict = "分不出谁强"
    return dict(
        left=left,
        right=right,
        overlap=len(overlap),
        difference=sum(by_day.values()),
        interval=interval,
        verdict=verdict,
    )


def _upsets(games, models):
    hot = [g for g in games if g.win_chance(MARKET) > 0.5]
    count = round(len(hot) / 5)
    sources = (*models, MARKET)
    picks = {
        name: sorted(hot, key=lambda g: (g.win_chance(name), g.match_id))[:count]
        for name in sources
    }
    second = {}
    for name in models:
        least = sorted(hot, key=lambda g: (g.win_chance(name) - g.win_chance(MARKET), g.match_id))[
            :count
        ]
        tally = _tally(least)
        chances = [1 - g.win_chance(MARKET) for g in least]
        estimate = math.fsum(1 - g.win_chance(name) for g in least)
        second[name] = {**tally, **_skill(tally["hits"], chances, estimate)}
    total = _tally(hot)
    return dict(
        matches=len(games),
        one_sided=len(hot),
        days=len({g.day for g in hot}),
        upsets=total["hits"],
        big=total["big"],
        count=count,
        expected_market=math.fsum(1 - g.win_chance(MARKET) for g in hot),
        blind=count * total["hits"] / len(hot) if hot else None,
        first={name: _tally(picked) for name, picked in picks.items()},
        comparisons=[_compare(hot, picks, a, b) for a, b in combinations(sources, 2)],
        second=second,
    )


def _first_choice(scores, result):
    """Equal first choices share one hit, as in the single-pick table (T247)."""
    best = max(scores.values())
    return (scores[result] == best) / sum(x == best for x in scores.values())


def _called(games, source, way):
    """One row: were the games this source called likeliest to be drawn really drawn?"""
    return dict(
        source=source,
        way=way,
        matches=len(games),
        draws=sum(map(_drawn, games)),
        expected_own=math.fsum(g.probabilities[source]["d"] for g in games),
        expected_market=math.fsum(g.probabilities[MARKET]["d"] for g in games),
        first_choice=math.fsum(_first_choice(g.probabilities[source], g.result) for g in games),
    )


def _draws(games, models):
    sources = (*models, MARKET)
    lines = []
    for line in DRAW_LINES:
        for name in sources:
            over = [g for g in games if round(g.probabilities[name]["d"], 15) >= line]
            row = _called(over, name, line)
            if line == DRAW_LINE and name != MARKET:
                chances = [g.probabilities[MARKET]["d"] for g in over]
                row.update(_skill(row["draws"], chances, row["expected_own"]))
            lines.append(row)
    count = round(len(games) / 20)
    picks = {
        name: sorted(games, key=lambda g: (-g.probabilities[name]["d"], g.match_id))[:count]
        for name in sources
    }
    return dict(
        matches=len(games),
        days=len({g.day for g in games}),
        draws=sum(map(_drawn, games)),
        lines=lines,
        equal=[_called(picks[name], name, "equal") for name in sources],
        comparisons=[_compare(games, picks, a, b, _drawn) for a, b in combinations(sources, 2)],
    )


def _pairs(forecasts, games, models):
    """The daily model on every replayed game, the odds where a last official price exists."""
    if len(models) > 1:
        yield (
            models[0],
            BASELINE,
            [
                (g.league, g.kickoff, g.models[models[0]], g.models[BASELINE], g.result)
                for _, g in sorted(forecasts.items())
            ],
        )
    for name in models:
        yield (
            name,
            MARKET,
            [
                (g.league, g.day, g.probabilities[name], g.probabilities[MARKET], g.result)
                for g in games
            ],
        )


def _loss_gap(rows):
    """Left minus right log loss per 100 games, resampled by complete days."""
    days = defaultdict(list)
    for day, left, right, result in rows:
        gap = math.log(max(right[result], 1e-15)) - math.log(max(left[result], 1e-15))
        days[day].append(gap)
    totals = {day: (math.fsum(gaps), len(gaps)) for day, gaps in days.items()}
    return dict(
        matches=len(rows),
        difference=_per_100(totals.values()) if rows else None,
        interval=_interval(totals, _per_100),
    )


def _drawn_or_not(scores):
    return {True: scores["d"], False: scores["h"] + scores["a"]}


def _by_pair(forecasts, games, models):
    """Who tells draws from the rest better, then every kind of competition on its own."""
    senses, kinds = [], []
    for left, right, rows in _pairs(forecasts, games, models):
        two_way = [
            (day, _drawn_or_not(a), _drawn_or_not(b), result == "d")
            for _, day, a, b, result in rows
        ]
        senses.append(
            dict(
                left=left,
                right=right,
                draws=sum(row[3] for row in two_way),
                expected=[math.fsum(row[side][True] for row in two_way) for side in (1, 2)],
                **_loss_gap(two_way),
            )
        )
        split = defaultdict(list)
        for league, *row in rows:
            split[competition_kind(league)].append(row)
        for kind in KINDS:
            part = split[kind]
            kinds.append(
                dict(
                    kind=kind,
                    left=left,
                    right=right,
                    hits=[
                        math.fsum(_first_choice(row[side], row[3]) for row in part)
                        for side in (1, 2)
                    ],
                    draws=sum(row[3] == "d" for row in part),
                    expected=[math.fsum(row[side]["d"] for row in part) for side in (1, 2)],
                    **_loss_gap(part),
                )
            )
    return senses, kinds


def _mean_return(games):
    if not games:
        return None
    return math.fsum(1 / sum(1 / v for v in g.odds.values()) for g in games) / len(games)


def _blind(games):
    mean = _mean_return(games)
    single = _mean_return([g for g in games if g.single_open])
    return dict(
        single=None if mean is None else 100 * mean,
        open=None if single is None else 100 * single,
        double=None if mean is None else 100 * mean**2,
    )


def _payout(game, scores):
    """One unit total across all equal first choices, even when used in a pair."""
    best = max(scores.values())
    if scores[game.result] != best:
        return 0.0
    return game.odds[game.result] / sum(x == best for x in scores.values())


def _per_100(cells):
    return 100 * math.fsum(total for total, _ in cells) / sum(n for _, n in cells)


def _settle(bets):
    days = defaultdict(list)
    for day, paid in bets:
        days[day].append(paid)
    totals = {day: (math.fsum(values), len(values)) for day, values in days.items()}
    return dict(
        bets=len(bets),
        hits=sum(paid > 0 for _, paid in bets),
        days=len(days),
        return_per_100=_per_100(totals.values()) if bets else None,
        interval=_interval(totals, _per_100),
    )


def _legs(games, name):
    legs = []
    for g in games:
        model = g.probabilities[name]
        side = daily_picks._favourite(model)
        if not g.known or side is None:
            continue
        price = g.probabilities[MARKET][side]
        if round(model[side] - price, 15) < daily_picks.AHEAD:
            continue
        legs.append(
            dict(
                match_id=g.match_id,
                home=g.home,
                away=g.away,
                selection=side,
                model_probability=model[side],
                price_probability=price,
                single_open=g.single_open,
                parlay_open=True,
            )
        )
    return sorted(legs, key=lambda leg: (-leg["model_probability"], leg["match_id"]))


COMMON = ("all", "open", "best_pair", "pairs")
RULES = {
    "all": "① 每场买首选",
    "open": "① 只算开单关的",
    "value": "② 觉得划算才买",
    "value_open": "② 只算开单关的",
    "best_pair": "③ 每天最有把握的两场",
    "pairs": "③ 当天两两全串",
    "daily_single": "④ 日报单关",
    "daily_double": "④ 日报二串一",
    "eligible": "⑤ 够格的每一场",
}


def _picks(games, name):
    bets = {rule: [] for rule in (COMMON if name == MARKET else RULES)}
    days = defaultdict(list)
    for game in games:
        days[game.day].append(game)
    eligible = []
    for day, group in sorted(days.items()):
        ordered = sorted(group, key=lambda g: (-max(g.probabilities[name].values()), g.match_id))
        payouts = []
        for g in ordered:
            probs = g.probabilities[name]
            paid = _payout(g, probs)
            payouts.append(paid)
            bets["all"].append((day, paid))
            if g.single_open:
                bets["open"].append((day, paid))
            if name != MARKET:
                values = {side: probs[side] * g.odds[side] for side in OUTCOMES}
                if max(values.values()) > VALUE:
                    value = _payout(g, values)
                    bets["value"].append((day, value))
                    if g.single_open:
                        bets["value_open"].append((day, value))
        if len(payouts) >= 2:
            bets["best_pair"].append((day, payouts[0] * payouts[1]))
            bets["pairs"].extend((day, a * b) for a, b in combinations(payouts, 2))
        if name != MARKET:
            legs = _legs(group, name)
            chosen = daily_picks.choose(legs)
            eligible.extend(legs)
            paid_by_id = dict(zip((g.match_id for g in ordered), payouts, strict=True))
            bets["eligible"].extend((day, paid_by_id[leg["match_id"]]) for leg in legs)
            for kind, picked in chosen.items():
                if picked:
                    paid = math.prod(paid_by_id[leg["match_id"]] for leg in picked)
                    bets[f"daily_{kind}"].append((day, paid))
    rows = {key: _settle(tickets) for key, tickets in bets.items()}
    if name != MARKET:
        row = rows["eligible"]
        row.update(
            _skill(
                row["hits"],
                [leg["price_probability"] for leg in eligible],
                math.fsum(leg["model_probability"] for leg in eligible),
            )
        )
    return rows


def _return_verdict(row, blind):
    paid = row["return_per_100"]
    if paid is None:
        return "没有样本"
    if row["interval"][0] > 100:
        return "这批看得出能赚"
    if paid >= 100:
        return "看不出能不能赚"
    return "强一点，还是赔" if paid > blind else "不如闭着眼"


def _report(games, coverage, reference, models, forecasts):
    blind = _blind(games)
    picks = {name: _picks(games, name) for name in (*models, MARKET)}
    for rows in picks.values():
        for key, row in rows.items():
            if key in ("best_pair", "pairs", "daily_double"):
                baseline = "double"
            elif key in ("open", "value_open", "daily_single"):
                baseline = "open"
            else:
                baseline = "single"
            row["verdict"] = _return_verdict(row, blind[baseline])
    senses, kinds = _by_pair(forecasts, games, models)
    return dict(
        models=models,
        coverage=coverage,
        bootstrap=dict(draws=DRAWS, seed=SEED),
        ahead=daily_picks.AHEAD,
        value=VALUE,
        upsets=dict(jc=_upsets(games, models), closing=_upsets(reference, models)),
        blind=blind,
        picks=picks,
        draws=dict(jc=_draws(games, models), closing=_draws(reference, models), senses=senses),
        kinds=kinds,
    )


def _label(source):
    return "赔率" if source == MARKET else source


def _number(n):
    return "—" if n is None else f"{n:.1f}"


def _span(bounds):
    return "—" if bounds is None else f"{bounds[0]:.0f} 到 {bounds[1]:.0f}"


def _upset_lines(report):
    yield "## 抓冷门"
    yield ""
    yield "只看一队赢面过半的比赛。热门没赢算冷，输掉算大冷。以竞彩停售前最后的赔率为准。"
    yield "第一样各挑热门赢面最低的两成。第二样挑模型给的热门赢面比赔率低得最多的两成。"
    yield "明显线按赔率逐场算，靠运气达到或超过这个数的机会不到 5%。"
    yield ""
    yield (
        "| 尺子 | 考法 | 来源或比较 | 场数 | 冷（大冷） | 赔率预计 | 模型预计 |"
        " 同报 | 多抓（运气范围） | 明显线 | 怎么看 |"
    )
    yield "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | --- |"
    for key, title in (("jc", "竞彩"), ("closing", "收盘平均价（参考）")):
        a = report["upsets"][key]
        yield (
            f"| {title} | 一边倒 | 共 {a['matches']} 场 | {a['one_sided']} | "
            f"{a['upsets']}（{a['big']}） | {_number(a['expected_market'])} | — | — | — | — | "
            f"有一边倒的 {a['days']} 天 |"
        )
        n = a["count"]
        for source, row in a["first"].items():
            yield (
                f"| {title} | 第一样 | {_label(source)} | {n} | {row['hits']}（{row['big']}） |"
                f" — | — | — | — | — | 闭着眼约 {_number(a['blind'])} 场 |"
            )
        for pair in a["comparisons"]:
            yield (
                f"| {title} | 第一样 | {pair['left']} 减 {_label(pair['right'])} | {n} | — | — |"
                f" — | {pair['overlap']} | {pair['difference']}（{_span(pair['interval'])}）"
                f" | — | {pair['verdict']} |"
            )
        for source, row in a["second"].items():
            yield (
                f"| {title} | 第二样 | {source} | {n} | {row['hits']}（{row['big']}） | "
                f"{_number(row['expected_market'])} | {_number(row['expected_model'])} | — | — | "
                f"{row['threshold'] or '—'} | {row['skill']} |"
            )
    yield ""
    yield "场数少，小差别看不出来。按考前估计，到 2027 年 1 月中约有 1,200 场一边倒，挑 240 场，"
    yield "要比赔率预计多抓 12、13 场才到线。即使有 5 个百分点的优势，也只有一半左右的机会看出来。"


def _pick_lines(report):
    yield "## 单关、二串一"
    yield ""
    yield "只用竞彩停售前最后的胜平负赔率。每注按 100 算，首选并列就平分，串关每一场也一样。"
    yield f"② 只挑概率乘赔率最大且超过 {report['value']} 的结果。"
    yield f"④ 和 ⑤ 要求唯一首选、两队都认识、赢面比赔率至少高 {100 * report['ahead']:g} 个百分点。"
    yield "④ 每天至多挑一场单关、一组四队各异的二串一。⑤ 统计所有够格的场次，明显线同上。"
    yield "官方页没写能不能串，统一按能串算。只有开单关的场次才能单买。"
    b = report["blind"]
    yield (
        f"闭着眼买每 100 约收回单关 {_number(b['single'])}，只算开单关的 {_number(b['open'])}，"
        f"二串一 {_number(b['double'])}。"
    )
    yield ""
    yield (
        "| 挑法 | 来源 | 注数 | 中几注 | 每 100 收回 | 运气范围 | 有注的天数 |"
        " 模型预计中 | 赔率预计中 | 明显线 | 怎么看 |"
    )
    yield "| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- |"
    for key, title in RULES.items():
        for name, bets in report["picks"].items():
            if key not in bets:
                continue
            row = bets[key]
            note = row["verdict"]
            if key == "eligible":
                note += f"。按命中数看，{row['skill']}"
            yield (
                f"| {title} | {_label(name)} | {row['bets']} | {row['hits']} | "
                f"{_number(row['return_per_100'])} | {_span(row['interval'])} | {row['days']} | "
                f"{_number(row.get('expected_model'))} | {_number(row.get('expected_market'))} | "
                f"{row.get('threshold') or '—'} | {note} |"
            )


def _gap(row):
    """The loss gap with its range, and the reading fixed before the exam."""
    if not row["matches"]:
        return "—", "没有样本"
    low, high = row["interval"]
    left, right = _label(row["left"]), _label(row["right"])
    verdict = f"{left}更准" if high < 0 else f"{right}更准" if low > 0 else "分不出"
    return f"{row['difference']:+.1f}（{low:+.1f} 到 {high:+.1f}）", verdict


def _draw_lines(report):
    yield "## 平局"
    yield ""
    yield "先看谁更会认平局。每场只问平不平，按各家报的机会扣分，报得越离谱扣得越多。"
    yield "差是前一家减后一家，按一百场算，负数是前一家更准。"
    yield "和现在的模型比，用回放的全部比赛。和赔率比，只用有竞彩停售前赔率的比赛。"
    yield ""
    yield (
        "| 前一家 | 后一家 | 场数 | 真平 | 前一家预计 | 后一家预计 |"
        " 每百场扣分差（运气范围） | 怎么看 |"
    )
    yield "| --- | --- | ---: | ---: | ---: | ---: | --- | --- |"
    for row in report["draws"]["senses"]:
        gap, verdict = _gap(row)
        yield (
            f"| {_label(row['left'])} | {_label(row['right'])} | {row['matches']} | "
            f"{row['draws']} | {_number(row['expected'][0])} | {_number(row['expected'][1])} | "
            f"{gap} | {verdict} |"
        )
    yield ""
    yield "再看挑出来的场次。过线，指这一家自己报的平局机会到了这个数。"
    yield "一样多场，指每家各挑自己最看平的二十分之一，挑中的场数相减，看谁多。"
    yield "首选猜中，指同样这些场照它最看好的那一样猜，并列就平分。明显线同上。"
    yield f"只有过 {100 * DRAW_LINE:.0f} 那一行下结论，别的线只供参考。"
    yield ""
    yield (
        "| 尺子 | 挑法 | 来源 | 场数 | 真平 | 自己预计 | 赔率预计 | 首选猜中 | 明显线 | 怎么看 |"
    )
    yield "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |"
    for key, title in (("jc", "竞彩"), ("closing", "收盘平均价（参考）")):
        a = report["draws"][key]
        yield (
            f"| {title} | 全部 | — | {a['matches']} | {a['draws']} | — | — | — | — |"
            f" 共 {a['days']} 天 |"
        )
        for row in a["lines"]:
            yield (
                f"| {title} | 过 {100 * row['way']:.0f} | {_label(row['source'])} | "
                f"{row['matches']} | {row['draws']} | {_number(row['expected_own'])} | "
                f"{_number(row['expected_market'])} | {_number(row['first_choice'])} | "
                f"{row.get('threshold') or '—'} | {row.get('skill', '只供参考')} |"
            )
        for row in a["equal"]:
            notes = [
                f"减{_label(pair['right'])} {pair['difference']}"
                f"（{_span(pair['interval'])}），{pair['verdict']}"
                for pair in a["comparisons"]
                if pair["left"] == row["source"]
            ]
            yield (
                f"| {title} | 一样多场 | {_label(row['source'])} | {row['matches']} | "
                f"{row['draws']} | {_number(row['expected_own'])} | "
                f"{_number(row['expected_market'])} | {_number(row['first_choice'])} | — | "
                f"{'。'.join(notes) or '—'} |"
            )


def _kind_lines(report):
    yield "## 分开看各类赛事"
    yield ""
    yield "每场按胜平负的赛果扣分，差的读法和上面一样。首选并列就平分。"
    yield "这里行数多，碰巧有一行过线不稀奇。场数少的多半分不出。只当线索，不算过没过。"
    yield ""
    yield (
        "| 赛事 | 前一家 | 后一家 | 场数 | 前一家首选猜中 | 后一家首选猜中 |"
        " 真平 | 前一家预计平 | 后一家预计平 | 每百场扣分差（运气范围） | 怎么看 |"
    )
    yield "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |"
    for row in report["kinds"]:
        gap, verdict = _gap(row)
        yield (
            f"| {KINDS[row['kind']]} | {_label(row['left'])} | {_label(row['right'])} | "
            f"{row['matches']} | {_number(row['hits'][0])} | {_number(row['hits'][1])} | "
            f"{row['draws']} | {_number(row['expected'][0])} | {_number(row['expected'][1])} | "
            f"{gap} | {verdict} |"
        )


def _render(report):
    c = report["coverage"]
    mean = "—" if c["mean_return"] is None else f"{c['mean_return']:.4f}"
    missing = "、".join(
        f"{k} {n} 场"
        for k, n in sorted(c["unmatched_by_league"].items(), key=lambda item: (-item[1], item[0]))
    )
    return "\n".join(
        [
            "# 大考补充成绩（只作赛后对照，不下注）",
            "",
            f"北京时间 {c['start']} 到 {c['end']}，回放 {c['forecasts']} 场。"
            f"官方 {c['official']} 场，未开奖或退票 {c['not_paid']} 场，缺赔率 {c['no_odds']} 场，"
            f"找不到 {c['unmatched']} 场，对上多场 {c['ambiguous']} 场，"
            f"比分不符 {c['score_mismatch']} 场。",
            f"未对上的比赛按赛事分为{missing}。" if missing else "没有未对上的比赛。",
            f"对上 {c['matched']} 场，分属 {c['days']} 个竞彩日。开单关 {c['single_open']} 场，"
            f"有不认识的队 {c['unknown']} 场。平均返还率 {mean}。",
            "运气范围按天整块重抽 2,000 次，取中间 95%。竞彩按竞彩日，收盘平均价按开球的北京日期。",
            "",
            *_upset_lines(report),
            "",
            *_pick_lines(report),
            *_draw_lines(report),
            "",
            *_kind_lines(report),
            "",
        ]
    )


def _json(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="大考赛后对照，抓冷门、单关和二串一、平局、各类赛事"
    )
    parser.add_argument("folder", type=Path)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--model",
        default=BASELINE,
        choices=(BASELINE, FINAL),
        help="默认只算 t148-v1，正式大考结束后才能加上所选候选",
    )
    args = parser.parse_args(argv)
    out = args.out.resolve()
    if any(out.is_relative_to(root.resolve()) for root in (args.folder, args.archive)):
        raise ValueError("输出目录须在回放产物和数据存档以外")
    if out.exists() or args.out.is_symlink():
        raise FileExistsError(out)
    models = _models(args.folder, args.model)
    forecasts = _forecasts(args.folder, models)
    uri = args.database.resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        fixtures, pairs, twins = _match_index(db, forecasts)
        games, coverage = _jc_games(db, forecasts, fixtures, pairs, _official(args.archive))
        reference = list(_closing_games(db, forecasts, fixtures, twins))
    report = _report(games, coverage, reference, models, forecasts)
    out.mkdir(parents=True)
    (out / "exam_extras.json").write_text(_json(report), encoding="utf-8", newline="\n")
    (out / "exam_extras.md").write_text(_render(report), encoding="utf-8", newline="\n")
    with (out / "matches.jsonl").open("w", encoding="utf-8", newline="\n") as stream:
        for game in games:
            stream.write(_json(asdict(game)))


if __name__ == "__main__":
    main()
