"""Matches where we rate our favourite well above the price: all of them, one single, one double.

A ledger only: picked once, settled, listed. Prices choose which matches are listed;
they never reach a team model.
"""

import hashlib
import json
import logging
import math
from collections import defaultdict
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from zucai.digest_context import audit_rows
from zucai.forecast_archive import _path
from zucai.prediction_disclosure import uses_unknown_team_prior
from zucai.report.render import _md
from zucai.scoreboard.paper import decision_digest, money, paper_fixture_allowed
from zucai.scoreboard.score import OUTCOMES, frozen_market, instant, outcome, prematch_rows
from zucai.sources.sporttery import BEIJING

LOG = logging.getLogger(__name__)
LEDGER = "scoreboard/daily_picks.jsonl"
SUMMARY = "scoreboard/daily_picks.json"
RULE = "own_favourite_10_points_above_price_v1"
KINDS = {"single": "单关", "double": "二串一"}
EVERY = "every"  # 每场只记第一次，不随销售日重新编号
BLIND = {"single": 88, "double": 78}  # 闭着眼买，每投 100 大约收回多少（官方返还约八成八）
OPEN_HOURS = range(11, 22)  # 竞彩每天 11:00 开卖，平日 22:00 停售；停售以后不再挑
AHEAD = 0.10  # 我们算的赢面要比赔率算的高出十个百分点；赔率先去掉竞彩抽的那一份
VOID_AFTER = timedelta(hours=36)  # 竞彩规则：推迟超过 36 小时或取消，这一场作废
SIDES = {"h": "主胜", "d": "平", "a": "客胜"}
WHY = {
    "no_price": "今天没采到在售比赛的赔率，没挑。",
    "fallback": "今天出预测的是顶班的旧模型，没挑。",
    "no_single": "今天没有开单关的比赛。",
    "none_single": "开了单关的比赛里，没有一场我们算的赢面高出赔率十个点，没挑。",
    "none_double": "我们算的赢面高出赔率十个点、能串在一起的不到两场，没挑。",
}


def _favourite(probabilities):
    best = max(probabilities.values())
    top = [key for key in OUTCOMES if probabilities[key] == best]
    return top[0] if len(top) == 1 else None


def _on_sale(catalog, at):
    """Use the last observation by match ID, even if its sale day changed."""
    day = at.astimezone(BEIJING).date().isoformat()
    latest = {}
    for row in catalog or ():
        key, seen = row["match_id"], instant(row["captured_utc"])
        if key and seen <= at and (key not in latest or seen >= latest[key][0]):
            latest[key] = seen, row
    matches = {}
    for key, (_, row) in latest.items():
        if row["business_date"] != day or row["matchStatus"] != "Selling":
            continue
        pools = json.loads(row["poolList"]) if row.get("poolList") else []
        had = [p for p in pools if str(p.get("poolCode", "")).lower() == "had"]
        if len(had) == 1:
            matches[key] = had[0]
    return matches


def _run_id(row):
    return Path(row["forecast_path"]).parts[2]


def candidates(forecasts, catalog, results, at, *, latest_run=None):
    """Legs the rule accepts, surest first, and why there may be none."""
    at = instant(at)
    day = at.astimezone(BEIJING).date()
    # Select the run before filtering rows. Even an empty run supersedes yesterday's batch.
    if latest_run:
        newest = latest_run["run_id"]
    else:
        forecasts = [r for r in forecasts if instant(r["generated_utc"]) <= at]
        newest = max(
            ((instant(r["generated_utc"]), _run_id(r)) for r in forecasts), default=(None, None)
        )[1]
    batch = [r for r in forecasts if _run_id(r) == newest]
    if (latest_run or {}).get("formal_fallback_reason") or any(
        row.get("formal_fallback_reason") for row in batch
    ):
        return [], "fallback"
    on_sale = _on_sale(catalog, at)
    legs, priced = [], 0
    for row in prematch_rows(batch, at):
        if row["match_id"] not in on_sale:
            continue
        market = frozen_market(row)
        known = results.get(row["match_id"], {}).get("available_utc")
        if (
            not market
            or row["market"].get("source") != "stored_had_snapshot"
            or instant(market["snapshot_utc"]).astimezone(BEIJING).date() != day
            or instant(row["kickoff_utc"]) <= at
            or (known and instant(known) <= at)
        ):
            continue
        priced += 1
        side = _favourite(row["model_probabilities"])
        if side is None or uses_unknown_team_prior(row) or not paper_fixture_allowed(row):
            continue
        pool = on_sale[row["match_id"]]
        model, price = row["model_probabilities"][side], market["probabilities"][side]
        # Allow only floating-point noise at exactly ten percentage points.
        if round(model - price, 15) < AHEAD:
            continue
        legs.append(
            {
                **{
                    key: row[key]
                    for key in ("match_id", "jc_num", "league", "home", "away", "kickoff_utc")
                },
                **{key: row[key] for key in ("batch_id", "forecast_path", "forecast_sha256")},
                **{key: row[key] for key in ("model_name", "model_version", "generated_utc")},
                "selection": side,
                "sp": market["prices"][side],
                "snapshot_utc": market["snapshot_utc"],
                "model_probability": model,
                "price_probability": price,
                "single_open": str(pool.get("bettingSingle")) == "1",
                "parlay_open": str(pool.get("bettingAllup")) == "1",
            }
        )
    legs.sort(key=lambda leg: (-leg["model_probability"], leg["match_id"]))
    return legs, None if priced else "no_price"


def choose(legs):
    """The surest single on open sale, and the surest pair of four different teams."""
    single = [leg for leg in legs if leg["single_open"]][:1]
    pool = [leg for leg in legs if leg["parlay_open"]]
    double = next(
        (
            [first, second]
            for index, first in enumerate(pool)
            for second in pool[index + 1 :]
            if len({first["home"], first["away"], second["home"], second["away"]}) == 4
        ),
        [],
    )
    return {"single": single, "double": double}


def _leg_state(leg, results, at):
    result = results.get(leg["match_id"])
    if result is None:
        return None
    deadline = instant(leg["kickoff_utc"]) + VOID_AFTER
    if result["status"] == "cancelled":
        return "void" if at >= deadline else None
    if (
        result["status"] != "finished"
        or any(type(result[key]) is not int for key in ("home_goals", "away_goals"))
        or not result.get("available_utc")
        or instant(result["available_utc"]) > at
    ):
        return None
    if instant(result["kickoff_utc"]) > deadline:
        return "void"
    return "won" if outcome(result) == leg["selection"] else "lost"


def settle(row, results, at):
    """A void leg counts as price 1; both settled facts stay beside the frozen decision."""
    if row["settlement"]:
        return
    states = [_leg_state(leg, results, at) for leg in row["legs"]]
    if "lost" not in states and None in states:
        return
    paid = Decimal(0 if "lost" in states else 100)
    for leg, state in zip(row["legs"], states, strict=True):
        if state == "won":
            paid *= Decimal(str(leg["sp"]))
    row["settlement"] = {
        "status": "lost" if "lost" in states else "won" if "won" in states else "void",
        "legs": states,
        "return_per_100": money(paid),
        "settled_utc": at.isoformat(),
    }


def _validate(ledger):
    if len({row["record_id"] for row in ledger}) != len(ledger):
        raise ValueError("每日两样的账本含重复记录")
    for row in ledger:
        if row["decision_sha256"] != decision_digest(row):
            raise ValueError("每日两样已定的内容被改过")


def advance(ledger, forecasts, catalog, results, at, *, pick=True, latest_run=None):
    """Settle old picks, then fill this sale day's empty places. Never replace a pick."""
    at = instant(at)
    _validate(ledger)
    ledger = deepcopy(list(ledger))
    for row in ledger:
        settle(row, results, at)
    local = at.astimezone(BEIJING)
    if not pick or local.hour not in OPEN_HOURS:
        return ledger, None
    day, made = local.date(), {row["record_id"] for row in ledger}
    legs, reason = candidates(forecasts, catalog, results, at, latest_run=latest_run)
    why = {}
    entries = [(f"{day}:{kind}", kind, chosen) for kind, chosen in choose(legs).items()]
    entries += [(f"{EVERY}:{leg['match_id']}", EVERY, [leg]) for leg in legs]
    for record, kind, chosen in entries:
        if record in made:
            continue
        if not chosen:
            why[kind] = reason or f"none_{kind}"
            if (
                kind == "single"
                and not reason
                and not any(
                    str(pool.get("bettingSingle")) == "1" for pool in _on_sale(catalog, at).values()
                )
            ):
                why[kind] = "no_single"
            continue
        row = {
            "record_id": record,
            "sale_day": day.isoformat(),
            "kind": kind,
            "rule": RULE,
            "decided_utc": at.isoformat(),
            **{key: chosen[0][key] for key in ("model_name", "model_version")},
            "legs": chosen,
            "settlement": None,
        }
        made.add(record)
        ledger.append({**row, "decision_sha256": decision_digest(row)})
    return ledger, {"sale_day": day.isoformat(), "candidates": len(legs), "why": why}


def _expected(rows, side):
    """How many of these settled picks our model, or the price, expected to hit."""
    return round(
        sum(
            math.prod(
                leg[f"{side}_probability"]
                for leg, state in zip(row["legs"], row["settlement"]["legs"], strict=True)
                if state != "void"
            )
            for row in rows
            if row["settlement"] and row["settlement"]["status"] != "void"
        ),
        2,
    )


def summarize(ledger):
    """Counts per model version, so a new model starts its own line."""
    groups = defaultdict(list)
    for row in ledger:
        groups[row["model_name"], row["model_version"], row["kind"]].append(row)
    summary = defaultdict(lambda: defaultdict(dict))
    for (name, version, kind), rows in groups.items():
        states = [row["settlement"]["status"] for row in rows if row["settlement"]]
        paid = [Decimal(str(r["settlement"]["return_per_100"])) for r in rows if r["settlement"]]
        summary[name][version][kind] = {
            "since": min(row["sale_day"] for row in rows),
            "picked": len(rows),
            "settled": len(states),
            **{state: states.count(state) for state in ("won", "lost", "void")},
            **{f"expected_{side}": _expected(rows, side) for side in ("model", "price")},
            "return_per_100": money(sum(paid) / len(paid)) if paid else None,
        }
    return summary


def read(archive):
    ledger, summary = _path(archive, LEDGER), _path(archive, SUMMARY)
    if not ledger.exists() and not summary.exists():
        return [], None
    raw, state = ledger.read_bytes(), json.loads(summary.read_bytes())
    if hashlib.sha256(raw).hexdigest() != state["ledger_sha256"]:
        raise ValueError("每日两样的账本 SHA256 不符")
    ledger = [json.loads(line) for line in raw.splitlines()]
    _validate(ledger)
    if (
        state["schema_version"] != 1
        or state["bet_allowed"] is not False
        or state["models"] != summarize(ledger)
    ):
        raise ValueError("每日两样的汇总与账本不符")
    instant(state["as_of_utc"])
    if state["today"] is not None:
        today = state["today"]
        if not today["sale_day"] or not all(
            kind in KINDS and reason in WHY for kind, reason in today["why"].items()
        ):
            raise ValueError("每日两样的挑选记录有误")
    return ledger, state


def _write(archive, files):
    """Stage both outputs and their backups before replacing either file."""
    with TemporaryDirectory(prefix=".daily-picks-", dir=archive) as temporary:
        stage = Path(temporary)
        for path, raw in files.items():
            (stage / path.name).write_bytes(raw)
            if path.exists():
                (stage / f"{path.name}.bak").write_bytes(path.read_bytes())
        replaced = []
        try:
            for path in files:
                (stage / path.name).replace(path)
                replaced.append(path)
        except Exception:
            for path in replaced:
                backup = stage / f"{path.name}.bak"
                if backup.exists():
                    backup.replace(path)
                else:
                    path.unlink(missing_ok=True)
            raise


def update(archive, feed, forecasts, results, at, *, pick=True, latest_run=None):
    """Never stop the scoreboard. A failure keeps the files of the last good run."""
    try:
        ledger, state = read(archive)
        if not pick and not ledger:
            return
        if state and instant(state["as_of_utc"]) > instant(at):
            raise ValueError("不能倒退每日两样的截点")
        catalog = None
        if pick and instant(at).astimezone(BEIJING).hour in OPEN_HOURS:
            catalog = audit_rows(archive, feed, "jc_catalog", at)
        ledger, today = advance(
            ledger, forecasts, catalog, results, at, pick=pick, latest_run=latest_run
        )
        raw = "".join(
            json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"
            for row in ledger
        ).encode()
        as_of = instant(at).isoformat()
        days = (state or {}).get("days", {})
        if today is not None:
            days[today["sale_day"]] = {
                "candidates": today["candidates"],
                "why": today["why"],
                "as_of_utc": as_of,
            }
        state = {
            "schema_version": 1,
            "as_of_utc": as_of,
            "days": days,
            "bet_allowed": False,
            "ledger_sha256": hashlib.sha256(raw).hexdigest(),
            "today": today or (state or {}).get("today"),
            "models": summarize(ledger),
        }
        text = json.dumps(state, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        _write(
            archive,
            {_path(archive, LEDGER): raw, _path(archive, SUMMARY): (text + "\n").encode()},
        )
    except Exception:
        LOG.exception("每日两样没算成，保留上一次的账本")


def _share(value):
    """六成三、六成、不到一成：所有者不看百分数。"""
    tens, ones = divmod(int(Decimal(str(value)) * 100), 10)
    digits = "零一二三四五六七八九十"
    return digits[tens] + "成" + (digits[ones] if ones else "") if tens else "不到一成"


def _leg_text(leg, *, short=False):
    name = f"{_md(leg['home'])}–{_md(leg['away'])} {SIDES[leg['selection']]}"
    if short:
        return name
    kickoff = instant(leg["kickoff_utc"]).astimezone(BEIJING).strftime("%m-%d %H:%M")
    return (
        f"{_md(leg['jc_num'])} {name}（{kickoff} 开球，"
        f"赢面我们算{_share(leg['model_probability'])}、赔率算{_share(leg['price_probability'])}，"
        f"赔率 {leg['sp']:.2f}）"
    )


def _today_line(kind, row, why):
    if row is None:
        return f"- {KINDS[kind]}：{WHY.get(why.get(kind), '今天没挑成。')}"
    text = " ＋ ".join(_leg_text(leg) for leg in row["legs"])
    if kind == "double":
        together, price = Decimal(1), Decimal(1)
        for leg in row["legs"]:
            together *= Decimal(str(leg["model_probability"]))
            price *= Decimal(str(leg["sp"]))
        text += f"；两场都中才算中，合起来我们算{_share(together)}，赔率 {price:.2f}"
    return f"- {KINDS[kind]}：{text}。"


def _every_lines(rows, why):
    """One line for each accepted match of this sale day."""
    if not rows:  # 还没挑过、没有赔率、顶班的模型：下面两行会说，这里不能写成「没有」
        looked = why and not {"no_price", "fallback"} & set(why.values())
        return ["- 今天高出十个点的：没有。"] if looked else []
    return [
        f"- 今天高出十个点的 {len(rows)} 场（下面大表里打 ★ 的就是）：",
        *(f"  - {_leg_text(row['legs'][0])}" for row in rows),
    ]


def _every_last_line(rows):
    words = {"won": "中了", "lost": "没中", "void": "作废，不算", None: "还没出结果"}
    parts = [
        f"{_leg_text(row['legs'][0], short=True)}，{words[(row['settlement'] or {}).get('status')]}"
        for row in rows
    ]
    return ["- 昨天高出十个点的：" + "；".join(parts) + "。"] if parts else []


def _last_line(rows):
    words = {"won": "中了", "lost": "没中", "void": "作废（延期或取消），不算", None: "还没出结果"}
    parts = []
    for kind, label in KINDS.items():
        row = rows.get(kind)
        parts.append(
            f"{label} {'＋'.join(_leg_text(leg, short=True) for leg in row['legs'])}，"
            f"{words[(row['settlement'] or {}).get('status')]}"
            if row
            else f"{label}没挑"
        )
    return "- 昨天的：" + "；".join(parts) + "。"


def _ledger_line(models, model):
    kinds = (models or {}).get(model.name, {}).get(model.version, {})
    if not kinds:
        return "- 记账：现在这个模型还没有记录。"
    parts = []
    for kind, label in KINDS.items():
        row = kinds.get(kind)
        if not row:
            parts.append(f"{label}还没挑过")
        elif not row["settled"]:
            parts.append(f"{label}挑了 {row['picked']} 次，还没出结果")
        else:
            parts.append(
                f"{label}出了结果的 {row['settled']} 次，"
                f"我们以为能中 {row['expected_model']:.1f} 次，"
                f"赔率觉得能中 {row['expected_price']:.1f} 次，真中 {row['won']} 次，"
                f"每投 100 块收回 {row['return_per_100']:.0f} 块（闭着眼买大约 {BLIND[kind]}）"
            )
    since = min(row["since"] for row in kinds.values())
    return f"- 记账（{since} 起）：" + "；".join(parts) + "。"


def _claim_line(models, model):
    """Count completed non-void matches for this model version."""
    row = (models or {}).get(model.name, {}).get(model.version, {}).get(EVERY)
    if not row or not (played := row["won"] + row["lost"]):
        return "- 谁算得准：高出十个点的，还没有一场出结果。"
    return (
        f"- 谁算得准：高出十个点的，出了结果的一共 {played} 场，"
        f"我们以为能中 {row['expected_model']:.1f} 场，"
        f"赔率觉得能中 {row['expected_price']:.1f} 场，真中 {row['won']} 场。"
    )


def marked(archive, at):
    """Accepted matches, for the star in the big table (it only shows those not yet started)."""
    try:
        ledger, state = read(archive)
        if state is None or instant(state["as_of_utc"]) > instant(at):
            return set()
        return {row["legs"][0]["match_id"] for row in ledger if row["kind"] == EVERY}
    except Exception:
        LOG.exception("每日两样读不出来，大表不打星")
        return set()


def section(archive, at, model):
    """The report's first chapter; a broken ledger costs one line, never the report."""
    title = ["", "## 今天挑的单关和二串一（只记账，不下注）", ""]
    try:
        ledger, state = read(archive)
        if state is None or (state.get("as_of_utc") and instant(state["as_of_utc"]) > instant(at)):
            return []
        local = instant(at).astimezone(BEIJING)
        day, last = local.date(), state["today"] or {}
        by_day, every = defaultdict(dict), defaultdict(list)
        for row in ledger:
            if row["kind"] == EVERY:
                every[row["sale_day"]].append(row)
            else:
                by_day[row["sale_day"]][row["kind"]] = row
        for rows in every.values():
            rows.sort(key=lambda row: (instant(row["legs"][0]["kickoff_utc"]), row["record_id"]))
        today = by_day.get(day.isoformat(), {})
        yesterday = (day - timedelta(days=1)).isoformat()
        why = last["why"] if last.get("sale_day") == day.isoformat() else {}
        # A previous sale day or a pre-upgrade pick may already account for a candidate.
        empty_reason = why if not today and not last.get("candidates") else {}
        lines = [
            *(
                ["- 今天的：11 点开卖以后再挑。"]
                if local.hour < OPEN_HOURS.start
                else [
                    *_every_lines(every.get(day.isoformat()), empty_reason),
                    *(_today_line(kind, today.get(kind), why) for kind in KINDS),
                ]
            ),
            *_every_last_line(every.get(yesterday, ())),
            _last_line(by_day.get(yesterday, {})),
            _ledger_line(state["models"], model),
            _claim_line(state["models"], model),
            "- 挑法：只看我们自己最看好的那个结果，赢面比赔率算的高出十个点（一成）以上才挑，"
            "够格的里头挑把握最大的；开卖以后挑一次就不改，没有就空着。",
        ]
        return [*title, *lines, ""]
    except Exception:
        LOG.exception("每日两样读不出来")
        return [*title, "- 账本读不出来，原因见运行记录。", ""]
