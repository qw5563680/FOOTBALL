"""Monthly scoreboard pages and the optional two-month paragraph of the digest."""

import json
from calendar import monthrange
from datetime import date, timedelta

from zucai.daily_picks import KINDS, SIDES, _share
from zucai.digest_display import _link, _text
from zucai.forecast_archive import _path
from zucai.formal_model import DIXON_COLES
from zucai.scoreboard.score import instant
from zucai.sources.sporttery import BEIJING

POOLS = {"score": "比分", "total_goals": "总进球", "half_full_time": "半全场"}
GAMES = {"sfc": "十四场", "nine": "任九"}


def _amount(value):
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def _when(value):
    return instant(value).astimezone(BEIJING).strftime("%Y-%m-%d %H:%M")


def _other(markets):
    same = len({data["count"] for data in markets.values()}) == 1
    parts = []
    for key, label in POOLS.items():
        data = markets[key]
        total = "" if same else f" {data['count']} 场里"
        parts.append(f"{label}{total}中 {data['hits']} 场")
    return "，".join(parts) + (f"（各 {markets['score']['count']} 场）" if same else "")


def _plans(block):
    parts = []
    for key, label in GAMES.items():
        item = block[key]
        if item["count"] == 0:
            parts.append(f"{label}没有已开奖的方案")
            continue
        result = (
            f"中 {item['wins']} 期，回 {_amount(item['returned'])} 元" if item["wins"] else "没中"
        )
        parts.append(f"{label}复式 {item['count']} 期，花 {_amount(item['cost'])} 元，{result}")
    return "。".join(parts)


def _brief(data, month="", *, short=False, late=False):
    market = data["market"]
    label = f"{month}到现在，" if month and not (short or late) else f"{month}，" if month else ""
    start = f"- {label}报了 {data['count']} 场，胜平负猜中 {data['hits']} 场"
    prices = (
        f"有赔率可比的 {market['count']} 场里，我们猜中 {market['hits']} 场，"
        f"赔率最看好的猜中 {market['market_hits']} 场"
    )
    if short:
        return [f"{start}。{prices}。"]
    lines = [
        f"{start}。要是每场都报主胜，能中 {data['baseline']} 场。",
        f"- {month}{prices}。两边看法不一样的 {market['disagree']} 场里，"
        f"我们对 {market['ours']} 场，赔率对 {market['theirs']} 场。",
        f"- {month}{_other(data['markets'])}。",
    ]
    if (data.get("sfc") or {}).get("drawn"):
        lines.append(f"- {month}十四场和任九（只记账，没有真的买）。{_plans(data['sfc'])}。")
    return lines


def section(archive, at, repository):
    """A missing, stale or unreadable monthly record must not change the rest of the digest."""
    try:
        doc = json.loads(_path(archive, "scoreboard/monthly.json").read_bytes())
        if (
            doc["schema_version"] != 1
            or doc["bet_allowed"] is not False
            or instant(doc["as_of_utc"]) > instant(at)
        ):
            return []
        late = instant(at) - instant(doc["as_of_utc"]) > timedelta(days=1)
        first = instant(at).astimezone(BEIJING).date().replace(day=1)
        lines = []
        for day in (first, first - timedelta(days=1)):
            data = doc["months"].get(day.strftime("%Y-%m"))
            if data:
                lines.extend(_brief(data, f"{day.month} 月", short=day != first, late=late))
        if not lines:
            return []
        if late:
            lines.append(f"- 这张表只数到北京时间 {_when(doc['as_of_utc'])}，后面的还没数进去。")
        link = _link("scoreboard/monthly.md", repository).replace(
            "[scoreboard/monthly.md]", "[整张表]", 1
        )
        return [
            "",
            "## 每月战绩（只对照，不下注）",
            "",
            *lines,
            f"- 每一场对了还是错了，看{link}。",
        ]
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return []


def index(doc):
    lines = ["# 每月战绩（只对照，不下注）", "", f"数到北京时间 {_when(doc['as_of_utc'])}。"]
    for month in sorted(doc["months"], reverse=True):
        lines += [
            "",
            f"## {month}",
            "",
            *_brief(doc["months"][month]),
            "",
            f"[查看 {month} 每场明细](monthly/{month}.md)",
        ]
    if not doc["months"]:
        lines += ["", "还没有可以记账的月份。"]
    lines += ["", f"另有 {doc['excluded_non_jc']} 场不是竞彩的，没算。"]
    return "\n".join(lines) + "\n"


def _table(title, columns, rows, *, heading="##"):
    return [
        "",
        f"{heading} {title}",
        "",
        "| " + " | ".join(columns) + " |",
        "|" + "---|" * len(columns),
        *("| " + " | ".join(str(v) for v in row) + " |" for row in rows),
    ]


def _model(model, current_version=None):
    label = "旧模型" if model["name"] == DIXON_COLES else "现在的模型"
    versions = model["versions"]
    if model["name"] != DIXON_COLES and current_version and current_version not in versions:
        label = "上一个模型"
    version = _text(versions[0]) if len(versions) == 1 else f"{len(versions)} 个训练版本"
    return f"{label}（{_text(model['name'])}，{version}）"


def _picks(items):
    if not items:
        return ["", "## 单关和二串一", "", "这个月还没有这本账。"]
    return _table(
        "单关和二串一（每次按 100 元记账，作废不计投入）",
        ("种类", "挑了几次", "出了结果", "中几次", "作废", "投入（元）", "收回（元）"),
        [
            (
                KINDS[k],
                v["count"],
                v["settled"],
                v["wins"],
                v["void"],
                _amount(v["stake"]),
                _amount(v["returned"]),
            )
            for k, v in items.items()
        ],
    )


def _ticket_text(ticket, game):
    if not ticket:
        return "无方案"
    lines = f"{ticket['lines']:,} 注"
    if "returned" not in ticket:
        return lines + "，待开奖"
    result = f"对 {14 - ticket['misses']} 场" if game == "sfc" else f"断 {ticket['misses']} 场"
    return f"{lines}，{result}，回 {_amount(ticket['returned'])} 元"


def _issue_row(row):
    notes = []
    if row["cancelled"]:
        notes.append(f"{row['cancelled']} 场取消，算对")
    if any((row[k] or {}).get("estimated") for k in GAMES):
        notes.append("官方那期没人中一等奖，少算了这一笔")
    return (
        row["issue"],
        _when(row["sale_end_utc"]),
        _ticket_text(row["sfc"], "sfc"),
        _ticket_text(row["nine"], "nine"),
        "。".join(notes) or "—",
    )


def _issue_section(block):
    title = "十四场和任九（只记账，没有真的买）"
    if block is None:
        return ["", f"## {title}", "", "开奖记录读不出来，这一块没出。"]
    lines = _table(
        title,
        ("复式", "期数", "花费（元）", "中几期", "回款（元，税前）"),
        [
            (
                label,
                block[k]["count"],
                _amount(block[k]["cost"]),
                block[k]["wins"],
                _amount(block[k]["returned"]),
            )
            for k, label in GAMES.items()
        ],
    )
    sfc, nine = block["sfc"], block["nine"]
    lines += [
        "",
        "只计已开奖的方案，按官方公布的单注奖金计算。"
        f"任九断在 {nine['misses']} 场上，其中 {nine['draw_misses']} 场打平。",
    ]
    if "best" in sfc:
        lines[-1] += f"十四场最多对 {sfc['best']} 场，出现在 {'、'.join(sfc['best_issues'])} 期。"
    rows = block["issues"]
    if rows:
        lines += _table(
            "逐期明细",
            ("期号", "停售时间（北京）", "十四场", "任九", "备注"),
            [_issue_row(r) for r in rows],
            heading="###",
        )
    missing = []
    for k, label in GAMES.items():
        issues = [r["issue"] for r in rows if not r[k]]
        if issues:
            missing.append(f"{label} {'、'.join(issues)}")
    pending = [r["issue"] for r in rows if r["pending"]]
    skipped = [f"{r['issue']}（{r['reason']}）" for r in block["skipped"]]
    if missing or pending or skipped:
        lines.append("")
    for label, values in (("没有方案", missing), ("还没开奖", pending), ("没算的期", skipped)):
        if values:
            lines.append(f"- {label}　{'，'.join(values)}。")
    return lines


def detail(month, data, rows, at, *, current_version=None):
    first = date.fromisoformat(month + "-01")
    last = first.replace(day=monthrange(first.year, first.month)[1])
    local = instant(at).astimezone(BEIJING)
    lines = [
        f"# {month} 战绩（只对照，不下注）",
        "",
        f"{first} 至 {min(last, local.date())}，数到北京时间 {_when(at)}。",
        "比赛只数竞彩。同一场留开球前最后一版。只算已出赛果的比赛。",
    ]
    lines += _table(
        "四样总表",
        ("项目", "场数", "猜中", "什么都不看能中", "比分前五猜中"),
        [
            ("胜平负", data["count"], data["hits"], data["baseline"], "—"),
            *(
                (label, m["count"], m["hits"], m["baseline"], m.get("top_five", "—"))
                for k, label in POOLS.items()
                if (m := data["markets"][k])
            ),
        ],
    )
    lines += ["", "胜平负的对照是每场报主胜，其余三项沿用记分时保存的对照。"]
    lines += _table(
        f"用过的模型（{len(data['models'])} 个）",
        ("模型", "场数", "猜中"),
        [(_model(r, current_version), r["count"], r["hits"]) for r in data["models"]],
    )
    for m in data["models"]:
        if len(m["versions"]) > 1:
            lines += [
                "",
                f"<details><summary>{_text(m['name'])} 训练版本</summary>",
                "",
                *[f"- {_text(v)}" for v in m["versions"]],
                "",
                "</details>",
            ]
    vs = data["market"]
    lines += [
        "",
        "## 和赔率比",
        "",
        f"有赔率可比的 {vs['count']} 场里，我们猜中 {vs['hits']} 场，"
        f"赔率最看好的猜中 {vs['market_hits']} 场。",
        f"看法不一样的 {vs['disagree']} 场里，我们对 {vs['ours']} 场，"
        f"赔率对 {vs['theirs']} 场，两边都没对 {vs['neither']} 场。",
    ]
    lines += _table(
        "按把握分档",
        ("首选把握", "场数", "按把握该中", "真中"),
        [
            (label, g["count"], f"{g['expected']:.1f}", g["hits"])
            for label, g in zip(
                ("六成以上", "五成到六成（不含六成）", "不到五成"), data["bands"], strict=True
            )
        ],
    )
    lines += [
        "",
        "## 平局",
        "",
        f"打平 {data['draws']} 场，首选报平 {data['draw_picks']} 场，报中 {data['draw_hits']} 场。",
    ]
    lines += _table(
        "按赛事",
        ("赛事", "场数", "我们猜中", "赔率猜中（有赔率的场数）", "说明"),
        [
            (
                _text(league["league"]),
                league["count"],
                league["hits"],
                f"{league['market_hits']}（{league['priced']} 场）",
                "场次少，看不出什么" if league["count"] < 10 else "—",
            )
            for league in data["leagues"]
        ],
    )
    lines += _picks(data["picks"])
    lines += _issue_section(data.get("sfc"))
    lines += _table(
        "每一场",
        (
            "开球时间（北京）",
            "赛事",
            "主队",
            "客队",
            "我们的首选和把握",
            "赔率首选",
            "比分",
            "对错",
        ),
        [
            (
                _when(r["kickoff"]),
                _text(r["league"]),
                _text(r["home"]),
                _text(r["away"]),
                SIDES[r["choice"]] + " " + _share(r["confidence"]),
                SIDES.get(r["favourite"], "—"),
                f"{r['home_goals']}:{r['away_goals']}",
                "对" if r["hit"] else "错",
            )
            for r in rows
        ],
    )
    return "\n".join(lines) + "\n"
