"""Offline SFC ticket comparisons. Select using pre-sale inputs, then settle by draw."""

import argparse
import csv
import io
import json
import random
from collections import Counter, defaultdict
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from itertools import combinations
from math import prod
from pathlib import Path
from statistics import median

from zucai.pick_nine import optimize_match_coverage, optimize_pick_nine
from zucai.report.render import OUTCOMES, _triplet
from zucai.report.sfc import (
    _pick_nine_eligible,
    disclosed_rows,
    optimize_cover,
    pick_nine_multi_plan,
)
from zucai.scoreboard.sfc import read_settled
from zucai.sfc_draws import read_draws
from zucai.sources.base import _atomic_write
from zucai.sources.c500 import issue_number
from zucai.sources.sporttery import BEIJING

CAPS = (64, 216, 432, 864, 1296, 1458)
MAX_CAP = 1500
FAVORITE = 0.55
MAX_TICKETS = 6
MIN_LINES = 100
SEED = 242
STEPS = 1200
PRICE = 2
CEILING = 5_000_000
FROZEN = "冻结报告"
GAMES = {"sfc": "十四场", "nine": "任九"}
METHODS = {"sfc": ("coverage", "upset"), "nine": ("coverage", "nine_upset", "two_tickets")}
SEQS = range(1, 15)
# Each slot contains its selected outcomes in rank order, or "" if omitted.
Ticket = tuple[str, ...]


def _ticket(legs):
    selected = {leg["seq"]: "".join(leg["outcomes"]) for leg in legs}
    return tuple(selected.get(i, "") for i in SEQS)


def grade(ticket: Ticket, result: str, game: str) -> tuple[int, int, int]:
    """Count lines, perfect lines and lines with exactly one miss (SFC only)."""
    if (
        len(ticket) != 14
        or len(result) != 14
        or any(set(x) - set("hda") or len(x) != len(set(x)) for x in ticket)
    ):
        raise ValueError("复式票的场数或选项无效")
    legs = [
        (len(x), len(x) if actual == "*" else int(actual in x))
        for x, actual in zip(ticket, result, strict=True)
        if x
    ]
    if game == "nine":
        if len(legs) < 9:
            raise ValueError("任九票不足 9 场")
        lines = won = 0
        for group in combinations(legs, 9):
            lines += prod(n for n, _ in group)
            won += prod(h for _, h in group)
        return lines, won, 0
    if game != "sfc" or len(legs) != 14:
        raise ValueError("十四场票不能缺场")
    first, second = 1, 0
    for size, correct in legs:
        first, second = first * correct, second * correct + first * (size - correct)
    return prod(n for n, _ in legs), first, second


def _amount(x):
    return Decimal(str(x).replace(",", ""))


def _money(amount):
    return float(Decimal(amount).quantize(Decimal(".01"), rounding=ROUND_HALF_UP))


def after_tax(amount):
    return _money(Decimal(amount) * (Decimal("0.8") if amount > 10000 else 1))


def _prizes(draw):
    return {prize["level"]: prize for prize in draw["prizes_sfc"] + draw["prizes_rj"]}


def _fund(draw, level):
    if level == "一等奖":
        return _amount(_prizes(draw)[level]["total"]) + _amount(draw["pool_sfc"])
    if level == "二等奖":
        return _amount(draw["sales_sfc"]) * Decimal(".192")
    return _amount(draw["sales_rj"]) * Decimal(".64")


def payout(draw, game, first, second):
    """All tickets in this issue, game and strategy share a denominator and tax threshold."""
    awards = _prizes(draw)
    wins = {"一等奖": first, "二等奖": second} if game == "sfc" else {"任选9场": first}
    published = shared = Decimal(0)
    estimated = False
    for level, hits in wins.items():
        if not hits:
            continue
        prize = awards[level]
        count = int(_amount(prize["count"]))
        published += hits * _amount(prize["amount"])
        shared += hits * min(CEILING, _fund(draw, level) / (count + hits))
        estimated |= level == "一等奖" and count == 0
    return dict(
        published_gross=_money(published),
        published_net=after_tax(published),
        shared_gross=_money(shared),
        shared_net=after_tax(shared),
        estimated=estimated,
    )


class NoTicket(ValueError):
    """An expected reason to skip this strategy at a particular budget."""


def _lines(ticket):
    return prod(len(s) for s in ticket if s)


def _allocate(options, cap):
    # One group per distinct upset game. At fixed count/cost only the highest
    # probability sum (then the earliest sequence numbers) can improve a later state.
    states = {(0, 0): (0, (), ())}
    for seq, choices in options:
        updated = states.copy()
        for (n, cost), (score, ids, tickets) in states.items():
            if n == MAX_TICKETS:
                continue
            for size, mass, ticket in choices:
                if cost + size > cap:
                    continue
                key = n + 1, cost + size
                value = score - mass, (*ids, seq), (*tickets, ticket)
                if key not in updated or value < updated[key]:
                    updated[key] = value
        states = updated
    return min(
        (score, cost, ids, tickets) for (n, cost), (score, ids, tickets) in states.items() if n
    )[-1]


class Forecast:
    """Only usable probabilities, keyed by game number. No draw or prize input."""

    def __init__(self, probabilities):
        for seq, p in probabilities.items():
            if type(seq) is not int or seq not in SEQS:
                raise ValueError("场号须为 1 到 14 之间的整数")
            _triplet(p, "赛前", probabilities=True)
        self.p = dict(sorted(probabilities.items()))
        self.rows = []
        self.rank = {}
        # Integer probabilities keep equivalent ticket partitions tied, even if
        # their floating point products would round in different directions.
        digits = max(
            (
                -Decimal(str(v)).as_tuple().exponent
                for p in probabilities.values()
                for v in p.values()
            ),
            default=0,
        )
        self.unit = 10**digits
        self.weights = {}
        for seq, p in self.p.items():
            self.rows.append(dict(seq=seq, probabilities=p))
            self.rank[seq] = "".join(sorted(OUTCOMES, key=p.get, reverse=True))
            self.weights[seq] = {k: int(Decimal(str(p[k])) * self.unit) for k in OUTCOMES}
        self.missing = 14 - len(self.rows)
        self._plans = {}

    def _weight(self, seq, selection):
        if not selection or len(selection) == 3:
            return self.unit
        return sum(self.weights[seq][k] for k in selection)

    def _probability(self, ticket):
        return prod(self._weight(i, s) for i, s in enumerate(ticket, 1))

    def _coverage(self, game, cap):
        if game == "nine":
            return _ticket(optimize_pick_nine(self.rows, cap)["selections"])
        selected = iter(
            optimize_cover([r["probabilities"] for r in self.rows], cap // 3**self.missing)[
                "selections"
            ]
        )
        return tuple("".join(next(selected)) if i in self.p else "hda" for i in SEQS)

    def _union(self, a, b):
        overlap = 1
        for i, (x, y) in enumerate(zip(a, b, strict=True), 1):
            both = set(x) & set(y) if x and y else x or y
            if not both and (x or y):
                overlap = 0
                break
            overlap *= self._weight(i, both)
        return self._probability(a) + self._probability(b) - overlap

    def _two(self, cap):
        if cap < 2:
            raise NoTicket("两张票至少需 2 注")
        rng = random.Random(SEED)
        pair = (self._coverage("nine", cap // 2),) * 2
        best = self._union(*pair), -sum(map(_lines, pair))
        for _ in range(STEPS):
            idx = rng.randrange(2)
            changed = list(pair[idx])
            seq = rng.choice([i for i in self.p if changed[i - 1]])
            spare = [i for i in self.p if not changed[i - 1]]
            if spare and rng.randrange(2):
                changed[seq - 1] = ""
                seq = rng.choice(spare)
            # Unlike single-ticket coverage, a non-favorite alone may add
            # probability outside the other ticket's event.
            changed[seq - 1] = rng.choice(("h", "d", "a", "hd", "ha", "da", "hda"))
            candidate = list(pair)
            candidate[idx] = tuple(changed)
            size = sum(map(_lines, candidate))
            if size > cap:
                continue
            score = self._union(*candidate), -size
            if score > best:
                best, pair = score, tuple(candidate)
        return pair

    def _remainder(self, seqs, n, budget):
        key = seqs, n, budget
        if key not in self._plans:
            rows = [dict(seq=i, probabilities=self.p[i]) for i in seqs]
            plan = optimize_match_coverage(rows, n, budget)
            self._plans[key] = _ticket(plan["selections"])
        return self._plans[key]

    def _bounded(self, seqs, n, lo, hi):
        """A cheaper unconstrained optimum can hide feasible tickets above the floor."""
        if not any(lo <= 2**d * 3**t <= hi for d in range(n + 1) for t in range(n - d + 1)):
            return
        # Keep one best rectangle for each exact (games, lines) in the gap.
        states = {(0, 1): (1, ())}
        for i in seqs:
            updated = states.copy() if len(seqs) > n else {}
            for (count, lines), (score, legs) in states.items():
                if count == n:
                    continue
                for k in (1, 2, 3):
                    cost = lines * k
                    if cost > hi:
                        break
                    key = count + 1, cost
                    pick = self.rank[i][:k]
                    mass = score * self._weight(i, pick)
                    if key not in updated or mass > updated[key][0]:
                        updated[key] = mass, (*legs, (i, pick))
            states = updated
        for (count, lines), (_, legs) in states.items():
            if count == n and lo <= lines <= hi:
                choices = dict(legs)
                yield lines, tuple(choices.get(i, "") for i in SEQS)

    def _options(self, game, seq, favorites, cap):
        fixed = [""] * 14
        if game == "sfc":
            for i in SEQS:
                if i not in self.p:
                    fixed[i - 1] = "hda"
                elif i in favorites:
                    fixed[i - 1] = self.rank[i][0]
            others = tuple(i for i in self.rank if i not in favorites)
            n = len(others)
        else:
            others = tuple(i for i in self.rank if i != seq)
            n = 8
        forced = _lines(fixed)
        lower = min(MIN_LINES, cap // MAX_TICKETS, forced * 2 * 3**n)
        for width in (1, 2):
            fixed[seq - 1] = self.rank[seq][1 : 1 + width]
            multiplier = forced * width
            budget = min(cap // multiplier, 3**n)
            # Follow the optimum downwards by actual lines, not assigned budget.
            while budget and budget * multiplier >= lower:
                rest = self._remainder(others, n, budget) if n else ("",) * 14
                used = _lines(rest)
                if used * multiplier < lower:
                    minimum = (lower + multiplier - 1) // multiplier
                    candidates = self._bounded(others, n, minimum, budget)
                else:
                    candidates = ((used, rest),)
                for size, legs in candidates:
                    ticket = tuple(x or y for x, y in zip(fixed, legs, strict=True))
                    yield size * multiplier, self._probability(ticket), ticket
                budget = used - 1

    def choose(self, game, method, cap):
        if game not in METHODS or method not in METHODS[game]:
            raise ValueError("玩法与选法不匹配")
        if type(cap) is not int or not 1 <= cap <= MAX_CAP:
            raise ValueError("注数上限须在 1 到 1500 之间")
        if game == "nine" and len(self.rows) < 9:
            raise NoTicket("任九能用的场不足 9 场")
        if game == "sfc" and 3**self.missing > cap:
            raise NoTicket("缺概率的场全选已超过注数上限")
        if method == "coverage":
            return (self._coverage(game, cap),)
        if method == "two_tickets":
            return self._two(cap)
        favorites = [i for i in self.rank if max(self.p[i].values()) >= FAVORITE]
        if not favorites:
            raise NoTicket("没有正路场")
        return _allocate(
            ((i, list(self._options(game, i, favorites, cap))) for i in favorites), cap
        )


def _result(draw):
    result = "".join(draw["result"].split()).translate(str.maketrans("310", "hda"))
    if len(result) != 14 or set(result) - set("hda*"):
        raise ValueError(f"{draw['issue_no']} 开奖赛果无效")
    return result


def _year(draws):
    tally = Counter()
    groups = {key: [] for key in ("9+", "5–8", "0–4")}
    cancellations = []
    exceptions = []
    for draw in draws:
        prizes = _prizes(draw)
        actual = _result(draw)
        if "*" in actual:
            cancellations.append(dict(issue_no=draw["issue_no"], cancelled=actual.count("*")))
        nine = prizes["任选9场"]
        if _amount(nine["count"]):
            home = actual.count("h")
            groups["9+" if home >= 9 else "5–8" if home >= 5 else "0–4"].append(
                int(_amount(nine["amount"]))
            )
        for level, kind in (("一等奖", "first"), ("二等奖", "second"), ("任选9场", "nine")):
            prize = prizes[level]
            winners = _amount(prize["count"])
            sales = draw["sales_rj" if kind == "nine" else "sales_sfc"]
            capped = _amount(prize["amount"]) == CEILING
            if kind == "first":
                pool = _amount(draw["pool_sfc"])
                if not winners:
                    tally["none"] += 1
                    # Compare like for like. The published pool has cent precision.
                    if sales is not None and pool >= (_amount(sales) * Decimal(".448")).quantize(
                        Decimal(".01"), rounding=ROUND_HALF_UP
                    ):
                        tally["none_covered"] += 1
                elif capped:
                    tally["capped"] += 1
                    tally["capped_left"] += int(pool > 0)
                else:
                    tally["uncapped"] += 1
                    tally["uncapped_empty"] += int(pool == 0)
            if not winners or sales is None:
                continue
            fraction = {"first": ".448", "second": ".192", "nine": ".64"}[kind]
            diff = _amount(prize["amount"]) - _amount(sales) * Decimal(fraction) / winners
            tally[kind + "_checked"] += 1
            if abs(diff) < 1:
                tally[kind + "_matched"] += 1
            elif kind == "first":
                direction = "more" if diff > 0 else "less"
                tally[direction] += 1
                if capped:
                    tally["capped_" + direction] += 1
            else:
                exceptions.append(f"{draw['issue_no']} {level}" + ("封顶" if capped else ""))
    ranges = {
        k: dict(
            issues=len(a),
            median=round(median(a)) if a else None,
            raw_median=median(a) if a else None,
            low=sum(v < 1728 for v in a),
        )
        for k, a in groups.items()
    }
    return dict(
        issues=len(draws),
        counts=tally,
        home=ranges,
        cancellations=cancellations,
        exceptions=exceptions,
        cancelled_matches=sum(r["cancelled"] for r in cancellations),
    )


def _history(draws):
    years = defaultdict(list)
    for i, draw in draws.items():
        years["20" + i[:2]].append(draw)
    return {**{k: _year(v) for k, v in years.items()}, "合计": _year(draws.values())}


def _external(path):
    groups = defaultdict(dict)
    if path:
        with path.open(encoding="utf-8") as f:
            for line in f:
                row = json.loads(line)
                source = row["source"]
                if (
                    not isinstance(source, str)
                    or not source.strip()
                    or source == FROZEN
                    or any(c in source for c in "\n\r|")
                ):
                    raise ValueError("外部概率须有独立的来源名称")
                seq = row["seq"]
                records = groups[issue_number(row["issue_no"]), source]
                if type(seq) is not int or not 1 <= seq <= 14 or seq in records:
                    raise ValueError("同一期同来源场号须在 1–14 之间且不重复")
                _triplet(row["probabilities"], "赛前", probabilities=True)
                cutoff = datetime.fromisoformat(row["cutoff_utc"])
                if cutoff.tzinfo is None:
                    raise ValueError("cutoff_utc 必须带时区")
                records[seq] = (cutoff, row["probabilities"])
    return groups


def _sale_end(draw):
    end = datetime.fromisoformat(draw["sale_end"])
    return end if end.tzinfo else end.replace(tzinfo=BEIJING)


def _published(report, game):
    if game == "sfc":
        combo = report.get("combo")
        if not combo:
            raise NoTicket("冻结报告没有十四场复式票")
        ticket = tuple("".join(x) for x in combo["selections"])
    else:
        plan = pick_nine_multi_plan(report)
        if not plan:
            raise NoTicket("冻结报告没有任九复式票")
        ticket = _ticket(plan["selections"])
    return (ticket,)


def _frozen(report):
    rows = disclosed_rows(report)
    if sorted(r["seq"] for r in rows) != list(SEQS):
        raise ValueError("冻结报告须有十四个不同的场号")
    eligible = _pick_nine_eligible(rows, report["published_utc"])
    return (
        {r["seq"]: r["probabilities"] for r in rows if r.get("probabilities")},
        {r["seq"]: r["probabilities"] for r in eligible},
    )


def _scoreboard(archive):
    path = archive / "scoreboard/summary.json"
    if not path.exists():
        return None
    summary = json.loads(path.read_bytes())
    if "sfc" not in summary:
        return None
    records, _ = read_settled(archive, summary)
    nine = summary["sfc"].get("pick_nine_multi", {})
    return {
        "sfc": {r["issue_no"]: r.get("combo_all_hit") for r in records},
        "nine": {i: r["all_hit"] for i, r in nine.items()},
    }


def _settle(draw, game, tickets, cap):
    lines = first = second = 0
    actual = _result(draw)
    for ticket in tickets:
        size, hit, near = grade(ticket, actual, game)
        lines += size
        first += hit
        second += near
    if not 1 <= lines <= cap <= MAX_CAP:
        raise ValueError("复式实际注数或上限无效")
    return dict(
        tickets=tickets,
        lines=lines,
        cost=lines * PRICE,
        first=first,
        second=second,
        **payout(draw, game, first, second),
    )


def _details(draw, source, p, eligible, caps, board, report=None):
    for game, inputs in (("sfc", p), ("nine", eligible)):
        forecast = Forecast(inputs)
        cases = [(m, cap) for cap in caps for m in METHODS[game]]
        if report:
            cases.insert(
                0,
                ("published", report.get("max_lines" if game == "sfc" else "pick_nine_max_lines")),
            )
        for method, cap in cases:
            issue = draw["issue_no"]
            row = dict(
                issue_no=issue,
                result=draw["result"],
                source=source,
                game=game,
                method=method,
                cap=cap,
                missing=14 - len(p),
                eligible=len(inputs),
                lines=0,
                cost=0,
                reason="",
            )
            try:
                tickets = (
                    _published(report, game)
                    if method == "published"
                    else forecast.choose(game, method, cap)
                )
            except NoTicket as exc:
                row["reason"] = str(exc)
            else:
                row.update(_settle(draw, game, tickets, cap))
                if game == "nine":
                    row["nine_prize"] = _money(_amount(_prizes(draw)["任选9场"]["amount"]))
            if method == "published" and board is not None:
                record = board[game]
                if issue not in record:
                    row["scoreboard"] = "未结"
                elif record[issue] is None:
                    row["scoreboard"] = "未出票"
                else:
                    row["scoreboard"] = "全中" if record[issue] else "未全中"
                grade_label = ("全中" if row["first"] else "未全中") if row["lines"] else "未出票"
                if row["scoreboard"] != grade_label and (
                    row["lines"] or record.get(issue) is not None
                ):
                    row["difference"] = f"公告{grade_label}，记分板{row['scoreboard']}"
            yield row


def _summary(details):
    grouped = defaultdict(list)
    for row in details:
        grouped[row["source"], row["game"], row["method"], row["cap"]].append(row)
    results = []
    for (source, game, method, cap), group in grouped.items():
        calculated = [r for r in group if r["lines"]]
        wins = [r for r in calculated if r["first"] + r["second"]]
        item = dict(
            source=source,
            game=game,
            method=method,
            cap=cap,
            issues=len(calculated),
            skipped=len(group) - len(calculated),
            reasons=Counter(r["reason"] for r in group if r["reason"]),
            cost=sum(r["cost"] for r in calculated),
            won=len(wins),
        )
        for basis in ("published", "shared"):
            gross, net = basis + "_gross", basis + "_net"
            tiers = [0, 0, 0]
            for r in wins:
                value = r["nine_prize"] if game == "nine" else r[gross]
                tiers[0 if value < 1728 else 1 if value < 10000 else 2] += 1
            item[basis] = dict(
                gross=round(sum(r[gross] for r in wins), 2),
                net=round(sum(r[net] for r in wins), 2),
                largest=max((r[net] for r in wins), default=0),
                valuable=sum(r[net] >= 10000 for r in wins),
                tiers=tiers,
            )
        results.append(item)
    return results


def calculate(archive, from_issue, to_issue, caps, probabilities, data_commit):
    history = read_draws(archive)
    if not history:
        raise ValueError("没有可校验的开奖记录")
    end = to_issue or max(history)
    draws = {i: history[i] for i in sorted(history) if from_issue <= i <= end}
    board = _scoreboard(archive)
    details = []
    skipped = []
    external = _external(probabilities)
    reports = {
        p.parent.name: p for p in (archive / "sfc").glob("[0-9][0-9][0-9][0-9][0-9]/sfc.json")
    }
    for issue, source in sorted([*external, *((i, FROZEN) for i in reports)]):
        if issue < from_issue or (to_issue and issue > to_issue):
            continue
        draw = draws.get(issue)
        report = None
        reason = None
        if not draw:
            reason = "没有开奖记录"
        elif issue < "23001":
            reason = "2023 年以前只出不用模型的表"
        elif source == FROZEN:
            report = json.loads(reports[issue].read_bytes())
            if report["issue_no"] != issue:
                raise ValueError("冻结报告期号与目录不符")
            if report.get("sale_state") != "published_before_deadline":
                reason = "未确认停售前发布"
            elif datetime.fromisoformat(report["published_utc"]) > _sale_end(draw):
                reason = "报告发布晚于停售"
            else:
                p, eligible = _frozen(report)
        else:
            rows = external[issue, source]
            if any(t > _sale_end(draw) for t, _ in rows.values()):
                reason = "概率截点晚于停售，整期不收"
            else:
                p = eligible = {seq: value for seq, (_, value) in rows.items()}
        if reason:
            skipped.append(dict(issue_no=issue, source=source, reason=reason))
            continue
        details.extend(_details(draw, source, p, eligible, caps, board, report))
    return dict(
        data_commit=data_commit,
        from_issue=from_issue,
        to_issue=end,
        caps=caps,
        bet_allowed=False,
        history=_history(draws),
        scoreboard_available=board is not None,
        skipped=skipped,
        summary=_summary(details),
        details=details,
    )


def _table(lines, title, columns, rows):
    lines.extend(
        [
            "",
            title,
            "",
            "| " + " | ".join(columns) + " |",
            "| " + " | ".join("---" for _ in columns) + " |",
        ]
    )
    lines.extend(
        "| " + " | ".join(str(x) if x is not None else "—" for x in row) + " |" for row in rows
    )


def _pricing(item):
    return (
        f"{item['gross']:,.2f}",
        f"{item['net']:,.2f}",
        f"{item['largest']:,.2f}",
        item["valuable"],
        " / ".join(map(str, item["tiers"])),
    )


def _history_tables(lines, history):
    pools = []
    payouts = []
    homes = []
    cancelled = []
    for year, item in history.items():
        c = item["counts"]
        payouts.append(
            (
                year,
                item["issues"],
                *(f"{c[k + '_matched']}/{c[k + '_checked']}" for k in ("nine", "second")),
                c["first_matched"],
                c["more"],
                c["less"],
                c["none"],
                c["capped"],
            )
        )
        pools.append(
            (
                year,
                f"{c['none_covered']}/{c['none']}",
                f"{c['capped_left']}/{c['capped']}",
                f"{c['uncapped_empty']}/{c['uncapped']}",
                c["capped_more"],
                c["capped_less"],
            )
        )
        buckets = []
        for group in item["home"].values():
            amount = group["median"]
            buckets.append(
                f"{group['issues']} / {amount:,} / {group['low']}" if amount is not None else "—"
            )
        homes.append((year, *buckets, len(item["cancellations"]), item["cancelled_matches"]))
        if year != "合计" and item["cancellations"]:
            cancelled.append(
                (
                    year,
                    "、".join(
                        f"{r['issue_no']}（{r['cancelled']}）" for r in item["cancellations"]
                    ),
                )
            )
    lines.extend(
        [
            "",
            "## 不用模型的开奖统计",
            "",
            "销量按任九 64%、二等奖 64% × 30%、一等奖 64% × 70% 倒算，差不到 1 元算对上。"
            "只核有销量且有人中的奖级，按公告基本奖，不计另列派奖。",
        ]
    )
    _table(
        lines,
        "### 公告单注和倒算的比较",
        (
            "年份",
            "期数",
            "任九对上/可核",
            "二等对上/可核",
            "一等对上",
            "一等更多",
            "一等更少",
            "一等没人中",
            "一等封顶",
        ),
        payouts,
    )
    if history["合计"]["exceptions"]:
        lines.extend(
            [
                "",
                "任九或二等奖单注与倒算相差至少 1 元的期有 "
                + "、".join(history["合计"]["exceptions"])
                + "。",
            ]
        )
    _table(
        lines,
        "### 一等奖与奖池余额（当期分配额四舍五入到分再核）",
        (
            "年份",
            "余额够当期七成 / 没人中",
            "有余额 / 封顶",
            "零余额 / 有人中且未封顶",
            "封顶且更多",
            "封顶且更少",
        ),
        pools,
    )
    _table(
        lines,
        "### 主胜场数与任九奖金（期数 / 单注中位数取整到元 / 低于 1,728 元期数）",
        ("年份", "至少 9 场", "5–8 场", "至多 4 场", "带取消场的期数", "取消场数"),
        homes,
    )
    if cancelled:
        _table(lines, "### 取消不计主胜", ("年份", "期号（取消场数）"), cancelled)


def _report(doc):
    details = doc["details"]
    sources = sorted({r["source"] for r in [*details, *doc["skipped"]]})
    lines = [
        "# 十四场与任九复式回算",
        "",
        "**这是纸面回算，不是下注建议；BET 照旧禁用。**",
        "",
        f"数据分支提交 `{doc['data_commit']}`。期号 {doc['from_issue']}–{doc['to_issue']}。"
        f"概率来源分开统计，{'、'.join(sources) or '本段无概率'}。",
        "",
        f"每注 {PRICE} 元。自选上限 {'、'.join(map(str, doc['caps']))} 注，最高 {MAX_CAP} 注。"
        "实发票按原上限结算。"
        f"正路场的最高概率至少为 {FAVORITE}，防冷最多 {MAX_TICKETS} 张，"
        f"每张至少取 {MIN_LINES} 注和上限整除 {MAX_TICKETS} 中较小的值，"
        "凑不足时买到该票能达到的最大注数。",
        "",
        f"换胆搜索固定种子 {SEED}，固定 {STEPS} 步。假设各场独立。"
        "十四场防冷票互斥，全中概率之和就是至少中一张的概率。"
        "任九防冷票可以同时中，相加是平均中几张。"
        "任九防冷是新增比较，12 月 12 日的方案只有两张换胆。",
        "",
        "按公告基本奖计算，另列派奖不计。摊入法把本期同档自己的中奖注数加进分母，"
        "自己的票钱不加进销量，单注最高 500 万元。"
        "一等奖按公告总额加奖池分，无人中而自己中一等奖时标为估的。取消场所选各项均算中。",
        "",
        "所有期按现行税制。同期十四场一、二等奖合计计税，任九另算，**分成两种游戏这一条是假设**。"
        "每次超过 10,000 元全额扣 20%，不超过不扣。金额单位为元。样本少，不能据此定选法。",
        "",
        "published 为实发，coverage 为现行覆盖，"
        "upset 和 nine_upset 为防冷，two_tickets 为任九两张换胆。"
        "中奖档依次为不到 1,728、1,728 至不足 10,000、至少 10,000。"
        "任九按公告单注，十四场按当期税前拿回。最大一笔按同期税后合计。",
    ]
    _history_tables(lines, doc["history"])
    for source in sources:
        items = [r for r in doc["summary"] if r["source"] == source]
        if not items:
            continue
        lines.extend(["", f"## {source}"])
        for key, title in (("published", "公告"), ("shared", "摊入")):
            _table(
                lines,
                "### " + title,
                (
                    "玩法",
                    "选法",
                    "上限",
                    "算了",
                    "没算",
                    "没算原因（期数）",
                    "花费",
                    "中奖期",
                    "税前",
                    "税后",
                    "最大一笔",
                    "税后至少一万",
                    "中奖低 / 中 / 高",
                ),
                [
                    (
                        GAMES[r["game"]],
                        r["method"],
                        r["cap"],
                        r["issues"],
                        r["skipped"],
                        "、".join(f"{k}（{v}）" for k, v in r["reasons"].items()) or "—",
                        r["cost"],
                        r["won"],
                        *_pricing(r[key]),
                    )
                    for r in items
                ],
            )
    for source in sources:
        if source != FROZEN:
            counts = {r["issue_no"]: r["missing"] for r in details if r["source"] == source}
            if counts:
                lines.extend(
                    [
                        "",
                        f"### {source} 各期缺概率场数",
                        "",
                        "、".join(f"{i}（{n}）" for i, n in counts.items()),
                    ]
                )
    estimated = sorted({(r["source"], r["issue_no"]) for r in details if r.get("estimated")})
    if estimated:
        lines.extend(
            [
                "",
                "### 摊入一等奖为估的期次",
                "",
                *[f"- {source} {issue}" for source, issue in estimated],
            ]
        )
    issued = [r for r in details if r["method"] == "published"]
    if issued:
        rows = [
            (
                r["issue_no"],
                GAMES[r["game"]],
                r["missing"],
                r["eligible"],
                r["cap"],
                r["lines"],
                r.get("first"),
                r.get("second") if r["game"] == "sfc" else None,
                r.get("published_gross"),
                r.get("published_net"),
                r.get("shared_gross"),
                r.get("shared_net"),
                r["reason"] or ("估的" if r.get("estimated") else "已算"),
            )
            for r in issued
        ]
        _table(
            lines,
            "## 实发逐期",
            (
                "期号",
                "玩法",
                "缺概率",
                "能用",
                "上限",
                "注数",
                "全中注",
                "二等注",
                "公告税前",
                "公告税后",
                "摊入税前",
                "摊入税后",
                "说明",
            ),
            rows,
        )
        lines.extend(
            [
                "",
                "### 和记分板不同的期",
                "",
                "记分板按比赛库赛果和核过的报告统计全中。这里按官方开奖结果，二等中奖不算全中。",
            ]
        )
        if doc["scoreboard_available"]:
            differences = [
                f"- {r['issue_no']} {GAMES[r['game']]} {r['difference']}"
                for r in issued
                if "difference" in r
            ]
            lines.extend(differences or ["没有差异。"])
        else:
            lines.append("缺记分板结算汇总，无法比较。")
    lines.extend(["", "## 没算的期", ""])
    lines.extend(
        [f"- {r['source']} {r['issue_no']} {r['reason']}" for r in doc["skipped"]]
        or ["没有整期排除。"]
    )
    lines.extend(
        [
            "",
            "其余逐期明细（含缺概率场数、票面、估算标志和没出票原因）"
            "见 backcalc.csv 和 backcalc.json。",
        ]
    )
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--from-issue", type=issue_number, default="23001")
    parser.add_argument("--to-issue", type=issue_number)
    parser.add_argument("--data-commit", default="未提供")
    parser.add_argument("--probabilities", type=Path)
    parser.add_argument("--caps", nargs="+", default=[])
    args = parser.parse_args(argv)
    archive = args.archive.resolve(strict=True)
    output = args.out.resolve()
    if output.is_relative_to(archive):
        parser.error("输出目录不能在数据分支内")
    if args.to_issue and args.from_issue > args.to_issue:
        parser.error("起始期不能晚于结束期")
    try:
        caps = sorted({int(v) for arg in args.caps for v in arg.split(",")}) or list(CAPS)
    except ValueError:
        parser.error("上限须为整数")
    if not 1 <= min(caps) <= max(caps) <= MAX_CAP:
        parser.error("注数上限须在 1 到 1500 之间")
    doc = calculate(
        archive, args.from_issue, args.to_issue, caps, args.probabilities, args.data_commit
    )
    table = io.StringIO()
    headers = (
        "issue_no source game method cap missing eligible lines cost first second result "
        "published_gross published_net shared_gross shared_net nine_prize "
        "estimated scoreboard difference reason tickets"
    ).split()
    writer = csv.DictWriter(table, fieldnames=headers)
    writer.writeheader()
    for row in doc["details"]:
        writer.writerow(dict(row, tickets=json.dumps(row.get("tickets", []))))
    writer.writerows(doc["skipped"])
    output.mkdir(parents=True, exist_ok=True)
    _atomic_write(output / "backcalc.md", _report(doc).encode())
    _atomic_write(
        output / "backcalc.json",
        (json.dumps(doc, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode(),
    )
    _atomic_write(output / "backcalc.csv", table.getvalue().encode("utf-8-sig"))


if __name__ == "__main__":
    main()
