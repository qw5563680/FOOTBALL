"""T270. Read-only post-exam comparison of Asian handicaps against frozen scores."""

import argparse
import csv
import io
import json
import math
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import timedelta
from pathlib import Path

from zucai.predict.goal_pricing.exam_extras import _interval, _models
from zucai.scoreboard.score import instant
from zucai.sources.fd_ingest import fd_match_id
from zucai.sources.fd_stats import DIVISIONS
from zucai.sources.football_data import FootballDataCoUk
from zucai.sources.sporttery import BEIJING

VALUE = 1.05


def _margins(grid):
    """Project a score matrix onto home goals minus away goals."""
    masses = defaultdict(list)
    for h, row in enumerate(grid):
        for a, p in enumerate(row):
            if p:
                masses[h - a].append(p)
    return {d: math.fsum(values) for d, values in masses.items()}


def _forecasts(folder, models):
    forecasts = {}
    with (folder / "predictions.jsonl").open(encoding="utf-8") as stream:
        for row in map(json.loads, stream):
            key, actual = row["match_id"], row["actual"]
            if key in forecasts:
                raise ValueError(f"回放重复比赛 {key}")
            margins = {}
            for name in models:
                grid = row["predictions"][name]["score_matrix"]
                if (
                    not grid
                    or any(len(line) != len(grid) for line in grid)
                    or not all(0 <= p <= 1 for line in grid for p in line)
                    or not math.isclose(math.fsum(map(math.fsum, grid)), 1, abs_tol=1e-8)
                ):
                    raise ValueError(f"{key} 的 {name} 比分表无效")
                margins[name] = _margins(grid)
            day = instant(row["kickoff_utc"]).astimezone(BEIJING).date().isoformat()
            forecasts[key] = day, (actual["home_goals"], actual["away_goals"]), margins
    if not forecasts:
        raise ValueError("回放没有比赛")
    return forecasts


def _tables(folder):
    for path in sorted(folder.iterdir()):
        if not path.is_file() or path.suffix.lower() != ".csv":
            continue
        code = re.split(r"[-_.]", path.name)[0]
        if code not in DIVISIONS:
            continue
        # Bare publisher files (E0.csv etc.) omit the season. For Div tables
        # parse() only checks URL syntax; no season enters the key or report.
        season = re.search(r"[-_](\d{4})(?!\d)", path.stem)
        source = FootballDataCoUk(div_code=code, season=season[1] if season else "0001")
        raw = path.read_bytes()
        games = source.parse(raw)
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252")
        rows = list(csv.DictReader(io.StringIO(text, newline=""), strict=True))
        for game in games:
            if game.full is not None:
                yield source.leagues[code]["league"], game, rows[game.row_number - 2]


class _Index:
    def __init__(self, db):
        self.ids = set()
        self.twins = defaultdict(set)
        self.prices = defaultdict(dict)
        self.by_day = defaultdict(list)
        self.last = None
        for key, book, h, d, a in db.execute(
            "SELECT match_id, bookmaker, h, d, a FROM closing_odds WHERE pool='had'"
        ):
            if book in {"PS", "B365", "Avg", "Max"}:
                self.prices[key][book] = h, d, a
        for key, league, kickoff, twin in db.execute(
            "SELECT match_id, league, kickoff_utc, counterpart_id FROM matches"
        ):
            self.ids.add(key)
            if twin:
                self.twins[key].add(twin)
                self.twins[twin].add(key)
            if key in self.prices:
                day = instant(kickoff).date()
                self.by_day[league, day].append(key)
                if self.last is None or day > self.last:
                    self.last = day

    def lookup(self, league, game, forecasts, counts):
        key = fd_match_id(game)
        if key in self.ids:
            counts["direct"] += 1
        elif not game.closing:
            counts["no_prices"] += 1
            return None
        else:
            day = game.kickoff_utc.date()
            candidates = [
                key
                for shift in (-1, 0, 1)
                for key in self.by_day.get((league, day + timedelta(days=shift)), ())
                if self.prices[key].items() <= game.closing.items()
            ]
            if not candidates:
                counts["unmatched"] += 1
                late = self.last is not None and day > self.last
                counts["after_cutoff" if late else "through_cutoff"] += 1
                return None
            if len(candidates) != 1:
                counts["ambiguous"] += 1
                return None
            key = candidates[0]
            counts["by_price"] += 1
        options = {fid for fid in (key, *self.twins.get(key, ())) if fid in forecasts}
        if len(options) != 1:
            counts["multiple_predictions" if options else "no_prediction"] += 1
            return None
        forecast_id = options.pop()
        if forecasts[forecast_id][1] != game.full:
            counts["score_mismatch"] += 1
            return None
        return key, forecast_id


def _prices(row, first, second):
    try:
        values = float(row[first]), float(row[second])
    except (KeyError, TypeError, ValueError):
        return None
    if all(math.isfinite(v) and v > 1 for v in values):
        return values
    return None


def _quote(row, column, first, second):
    try:
        line = float(row[column])
    except (KeyError, TypeError, ValueError):
        return None
    prices = _prices(row, first, second)
    if prices and (line * 4).is_integer():
        return dict(line=line, prices=prices)
    return None


def _shares(margins, line):
    """Home wins, away wins, pushes. Each part gets half the stake on quarter lines."""
    parts = (line - 0.25, line + 0.25) if (line * 4) % 2 else (line,)
    home = math.fsum(p for x in parts for d, p in margins.items() if d + x > 0)
    away = math.fsum(p for x in parts for d, p in margins.items() if d + x < 0)
    push = math.fsum(margins.get(-x, 0) for x in parts)
    return home / len(parts), away / len(parts), push / len(parts)


def _returns(shares, prices):
    h, a, push = shares
    return h * prices[0] + push, a * prices[1] + push


def _solve(gap, low, high):
    if gap(low) > 0 or gap(high) < 0:
        return None
    for _ in range(50):
        mid = (low + high) / 2
        if gap(mid) > 0:
            high = mid
        else:
            low = mid
    return (low + high) / 2


def _poisson(mean):
    terms = [math.exp(-mean)]
    for k in range(1, 16):
        terms.append(terms[-1] * mean / k)
    total = math.fsum(terms)
    return [p / total for p in terms]


def _fair(quote, totals):
    """Fit the total to over 2.5, then the goal split to the closing handicap."""
    over, under = totals
    target = under / (over + under)
    total = _solve(lambda t: 1 - math.exp(-t) * (1 + t + t * t / 2) - target, 0.3, 8)
    if total is None:
        return None
    h, a = quote["prices"]

    def distribution(home):
        away_p = _poisson(total - home)
        return _margins([[x * y for y in away_p] for x in _poisson(home)])

    def gap(home):
        # Both sides push on the same mass. A common multiplier makes both
        # fair iff their priced winning shares are equal.
        wh, wa, _ = _shares(distribution(home), quote["line"])
        return h * wh - a * wa

    root = _solve(gap, 0.01, total - 0.01)
    return distribution(root) if root is not None else None


def _pick(margins, quote, paid, fair=None):
    expected = _returns(_shares(margins, quote["line"]), quote["prices"])
    side = 0 if expected[0] >= expected[1] else 1
    return dict(
        side="home" if side == 0 else "away",
        expected=expected[side],
        picked=expected[side] > VALUE,
        paid=paid[side],
        closing_value=fair[side] if fair else None,
    )


def _loss(margins, quote, margin):
    line = quote["line"]
    h, a = quote["prices"]
    p = min(1 - 1e-12, max(1e-12, _shares(margins, line)[0]))
    q = a / (h + a)
    if margin + line < 0:
        p, q = 1 - p, 1 - q
    return -math.log(p), -math.log(q)


def _record(key, forecast_id, forecast, league, row):
    day, score, models = forecast
    margin = score[0] - score[1]
    early = _quote(row, "AHh", "AvgAHH", "AvgAHA")
    close = _quote(row, "AHCh", "AvgCAHH", "AvgCAHA")
    high = _prices(row, "MaxAHH", "MaxAHA")
    totals = _prices(row, "AvgC>2.5", "AvgC<2.5")
    bets = {name: {} for name in models}
    for label, quote in (("early", early), ("closing", close)):
        if not quote:
            continue
        settled = _shares({margin: 1.0}, quote["line"])
        quote["paid"] = _returns(settled, quote["prices"])
        if label == "early":
            fair = _fair(close, totals) if close and totals else None
            if fair:
                # Preserve the line bought early, even if it moved before closing.
                valued = _shares(fair, quote["line"])
                quote["values"] = _returns(valued, quote["prices"])
            if high:
                quote["max_paid"] = _returns(settled, high)
                if fair:
                    quote["max_values"] = _returns(valued, high)
        for name, margins in models.items():
            pick = _pick(margins, quote, quote["paid"], quote.get("values"))
            bets[name][label] = pick
            if label == "early" and high:
                side = int(pick["side"] == "away")
                pick["max_paid"] = quote["max_paid"][side]
                if "max_values" in quote:
                    pick["max_closing_value"] = quote["max_values"][side]
            if label == "closing" and quote["line"] % 1 == 0.5:
                pick["loss"] = _loss(margins, quote, margin)
    return dict(
        match_id=key,
        prediction_id=forecast_id,
        league=league,
        day=day,
        score=score,
        early=early,
        closing=close,
        max_prices=high,
        totals=totals,
        models=bets,
    )


def _series(pairs, scale=100):
    by_day = defaultdict(list)
    for day, value in pairs:
        by_day[day].append(value)
    cells = {d: (math.fsum(values), len(values)) for d, values in by_day.items()}

    def average(sample):
        return scale * math.fsum(v for v, _ in sample) / sum(n for _, n in sample)

    return dict(
        bets=sum(n for _, n in cells.values()),
        days=len(cells),
        mean=average(cells.values()) if cells else None,
        interval=_interval(cells, average),
    )


def _payout(prices):
    return 100 / (1 / prices[0] + 1 / prices[1])


def _average(values):
    return math.fsum(values) / len(values) if values else None


def _settlement(games, name, label):
    rows = [(g["day"], g[label], g["models"][name][label]) for g in games if g[label]]
    return dict(
        payout=_average([_payout(quote["prices"]) for _, quote, _ in rows]),
        home=_series((d, q["paid"][0]) for d, q, _ in rows),
        away=_series((d, q["paid"][1]) for d, q, _ in rows),
        preferred=_series((d, p["paid"]) for d, _, p in rows),
        selected=_series((d, p["paid"]) for d, _, p in rows if p["picked"]),
    )


def _accuracy(games, name):
    rows = [
        (g["day"], *loss)
        for g in games
        if (loss := g["models"][name].get("closing", {}).get("loss"))
    ]
    return dict(
        model=_average([m for _, m, _ in rows]),
        market=_average([q for _, _, q in rows]),
        coin=math.log(2) if rows else None,
        gap=_series(((d, m - q) for d, m, q in rows), scale=1),
    )


def _conclusions(early, values, gap, maximum):
    paid, blind = early["selected"], values["blind"]["mean"]
    interval = values["selected"]["interval"]
    worth = interval and interval[0] > 100
    stronger = interval and interval[0] > blind
    if paid["interval"] and paid["interval"][0] > 100:
        first = "这批看得出能赚"
    elif paid["bets"] and paid["mean"] >= 100:
        first = "看不出能不能赚"
    elif paid["bets"] and paid["mean"] > early["payout"]:
        first = "强一点，还是赔" if stronger else "还是赔"
    else:
        first = "不如闭着眼"
    second = "和闭着眼分不出"
    if worth:
        second = "照收盘看，押的价是值的"
    elif stronger:
        second = "比闭着眼强，还不到不赔"
    third = "分不出"
    if gap and gap[1] < 0:
        third = "比盘口估得准"
    elif gap and gap[0] > 0:
        third = "不如盘口"
    if worth and paid["mean"] >= 100:
        verdict = "过"
    else:
        verdict = "没过，继续只记账"
        top = maximum["value"]["interval"]
        if top and top[0] > 100 and maximum["paid"]["mean"] >= 100:
            verdict += "。要挑到好价才可能赚"
    return dict(paid=first, value=second, loss=third, verdict=verdict)


def _report(games, name):
    early = _settlement(games, name, "early")
    closing = _settlement(games, name, "closing")
    rows = [(g["day"], g["early"], g["models"][name]["early"]) for g in games if g["early"]]
    valued = [(d, q, p) for d, q, p in rows if "values" in q]
    values = dict(
        missing=len(rows) - len(valued),
        blind=_series((d, sum(q["values"]) / 2) for d, q, _ in valued),
        selected=_series((d, p["closing_value"]) for d, _, p in valued if p["picked"]),
    )
    top = [(d, q, p) for d, q, p in rows if "max_paid" in q]
    top_valued = [(d, q, p) for d, q, p in top if "max_values" in q]
    maximum = dict(
        available=len(top),
        missing=len(rows) - len(top),
        payout=_average(
            [_payout(g["max_prices"]) for g in games if g["early"] and g["max_prices"]]
        ),
        paid=_series((d, p["max_paid"]) for d, _, p in top if p["picked"]),
        blind=_series((d, sum(q["max_values"]) / 2) for d, q, _ in top_valued),
        value=_series((d, p["max_closing_value"]) for d, _, p in top_valued if p["picked"]),
    )
    accuracy = _accuracy(games, name)
    return dict(
        early=early,
        closing=closing,
        values=values,
        maximum=maximum,
        accuracy=accuracy,
        conclusions=_conclusions(early, values, accuracy["gap"]["interval"], maximum),
    )


def _compare(db, tables, forecasts):
    index = _Index(db)
    games, used = [], set()
    counts = Counter(
        dict.fromkeys(
            (
                "finished",
                "direct",
                "by_price",
                "no_prices",
                "unmatched",
                "after_cutoff",
                "through_cutoff",
                "ambiguous",
                "no_prediction",
                "multiple_predictions",
                "score_mismatch",
            ),
            0,
        )
    )
    for league, game, row in _tables(tables):
        counts["finished"] += 1
        pair = index.lookup(league, game, forecasts, counts)
        if pair is None:
            continue
        key, fid = pair
        if fid in used:
            raise ValueError(f"多行联赛表对上同一场 {fid}，请核对输入表")
        used.add(fid)
        games.append(_record(key, fid, forecasts[fid], league, row))
    days = [g["day"] for g in games]
    coverage = dict(
        counts,
        missing_early=sum(g["early"] is None for g in games),
        missing_closing=sum(g["closing"] is None for g in games),
        matched=len(games),
        leagues=Counter(g["league"] for g in games),
        last_closing_day=index.last.isoformat() if index.last else None,
        first_day=min(days, default=None),
        last_day=max(days, default=None),
    )
    return games, coverage


def _number(value, precision=1):
    return "—" if value is None else f"{value:.{precision}f}"


def _line(title, series, precision=1):
    span = series["interval"]
    bounds = " 到 ".join(_number(x, precision) for x in span) if span else "—"
    note = "（注数太少）" if precision == 1 and series["bets"] < 100 else ""
    return (
        f"| {title}{note} | {series['bets']} | {series['days']} | "
        f"{_number(series['mean'], precision)} | {bounds} |"
    )


def _few(series):
    return "。注数太少" if series["bets"] < 100 else ""


def _render(report):
    c = report["coverage"]
    lines = [
        "# 大考让球盘对照",
        "",
        "每投 100 记一次收回，按开球的北京日期整天重抽 2,000 次。"
        "按早一点的平均价挑一边，预计每投 1 收回大于 1.05 才记账。"
        "最高价只换价，收盘平均价只作对照，下注仍禁用。",
        "",
        f"联赛表踢完 {c['finished']} 场，对上 {c['matched']} 场。"
        f"表里没收盘价 {c['no_prices']} 场，库里零场 {c['unmatched']} 行"
        f"（收盘价截止以后 {c['after_cutoff']}，截至当天 {c['through_cutoff']}），"
        f"库里多场 {c['ambiguous']} 行。产物里没有 {c['no_prediction']} 场，"
        f"不止一场 {c['multiple_predictions']} 行，比分不同 {c['score_mismatch']} 场。",
    ]
    for name, result in report["models"].items():
        top, values = result["maximum"], result["values"]
        loss, words = result["accuracy"], result["conclusions"]
        lines.extend(
            [
                "",
                f"## {name}",
                "",
                f"两边合计每 100 返还，早一点的平均价 {_number(result['early']['payout'])}，"
                f"收盘价 {_number(result['closing']['payout'])}，最高价 {_number(top['payout'])}"
                f"（有 {top['available']} 场，缺 {top['missing']} 场）。"
                f"乙缺收盘价或解不出 {values['missing']} 场。",
                "",
                "| 算法 | 注数或场数 | 有数的天数 | 每百收回、估值或损失差 | 运气范围 |",
                "|---|---:|---:|---:|---:|",
            ]
        )
        for key, label in (("early", "早一点的平均价"), ("closing", "收盘平均价（对照）")):
            for field, rule in (
                ("home", "闭着眼全押主"),
                ("away", "闭着眼全押客"),
                ("preferred", "每场都押看好的那边"),
                ("selected", "过 1.05 才押"),
            ):
                lines.append(_line(f"甲 {label}，{rule}", result[key][field]))
        lines.extend(
            [
                _line("甲 同样这些注，按最高价结", top["paid"]),
                _line("乙 照收盘值，闭着眼两边各半注", values["blind"]),
                _line("乙 照收盘值，过 1.05 才押", values["selected"]),
                _line("乙 按最高价，闭着眼两边各半注", top["blind"]),
                _line("乙 按最高价，过 1.05 才押", top["value"]),
                _line("丙 模型减盘口", loss["gap"], 4),
                "",
                f"丙收盘半球盘主队赢盘的对数损失，模型 {_number(loss['model'], 4)}，"
                f"盘口 {_number(loss['market'], 4)}，对半猜 {_number(loss['coin'], 4)}。",
                "",
                f"- 甲　{words['paid']}{_few(result['early']['selected'])}",
                f"- 乙　{words['value']}{_few(values['selected'])}",
                f"- 丙　{words['loss']}",
                f"- 这一科　{words['verdict']}",
            ]
        )
    return "\n".join(lines) + "\n"


def _json(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description="大考后只读对照让球盘")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--tables", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--model", default="t148-v1", help="正式大考后用 t164-v1 同场比较")
    args = parser.parse_args(argv)
    out = args.out.resolve()
    if any(out.is_relative_to(root.resolve()) for root in (args.folder, args.tables)):
        raise ValueError("输出目录须在回放产物和联赛表以外")
    if out.exists() or args.out.is_symlink():
        raise FileExistsError(out)
    models = _models(args.folder, args.model)
    forecasts = _forecasts(args.folder, models)
    uri = args.database.resolve().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        games, coverage = _compare(db, args.tables, forecasts)
    report = dict(coverage=coverage, models={name: _report(games, name) for name in models})
    out.mkdir(parents=True)
    (out / "exam_handicap.json").write_text(_json(report), encoding="utf-8", newline="\n")
    (out / "exam_handicap.md").write_text(_render(report), encoding="utf-8", newline="\n")
    with (out / "bets.jsonl").open("w", encoding="utf-8", newline="\n") as stream:
        for game in games:
            stream.write(_json(game))


if __name__ == "__main__":
    main()
