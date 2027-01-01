"""Render the owner's monthly review: one directory and one block per Beijing month.

On GitHub the directory is an Issue and every block is a comment below it, so a new month
never opens another Issue. The owner reads these on a phone, so a table cell holds one or
two numbers. Rows come from ``monthly_review.rows``; a missing value is ``None`` and never
counts as a miss.
"""

from collections import Counter, defaultdict
from datetime import date, timedelta

from zucai.formal_model import GOAL_PRICING

SIDES = dict(h="主胜", d="平", a="客胜")
HALVES = dict(h="胜", d="平", a="负")
KINDS = (
    ("胜平负", "hit", "fhit"),
    ("上半场胜平负", "half", "o_half"),
    ("半全场", "hf", "o_hf"),
    ("比分", "score", "o_score"),
    ("总进球", "goals", "o_goals"),
)
ALL_KINDS = (*KINDS, ("比分，前五个里有", "five", None))
SHORT = dict(hit="胜平负", half="上半场", hf="半全场", score="比分", goals="总进球")
OTHERS = dict(half="上半场", hf="半全场", score="比分", five="比分前五个里有", goals="总进球")
NOTE_START = "<!-- zucai-review-note:start -->"
NOTE_END = "<!-- zucai-review-note:end -->"
TITLE = "每月复盘（给所有者看）：点月份，看那个月"
FEW = 10  # Below this a percentage says nothing, so only counts are shown.
LIMIT = 60000  # GitHub takes 65,536 characters; the rest is for full links and the note.


def month_name(month):
    return f"{month[:4]} 年 {int(month[5:])} 月"


def marker(month):
    """Hidden first line of a block; the program finds that month's comment by it."""
    return f"<!-- zucai-monthly-review:{month} -->"


def _before(month):
    year, number = map(int, month.split("-"))
    return f"{year - 1}-12" if number == 1 else f"{year}-{number - 1:02d}"


def _share(part, whole):
    return f"{100 * part / whole:.0f}%"


def _percent(part, whole):
    return _share(part, whole) if whole >= FEW else "—"


def _known(rows, key):
    return [r[key] for r in rows if r.get(key) is not None]


def _hits(rows, key):
    """Inside a sentence: how many matches, how many right, the percentage."""
    values = _known(rows, key)
    if not values:
        return "—"
    rate = f"，{_share(sum(values), len(values))}" if len(values) >= FEW else ""
    return f"{len(values)} 场中 {sum(values)} 场{rate}"


def _cell(rows, key):
    """Inside a table: hits above, percentage below. Say so when some matches have no value."""
    values = _known(rows, key)
    if not values:
        return "—"
    count = f"{sum(values)}" if len(values) == len(rows) else f"{len(values)} 场里 {sum(values)}"
    return count + (f"<br>{_share(sum(values), len(values))}" if len(values) >= FEW else "")


def _favourites(rows):
    """One-sided matches (the odds give one side more than half) and those it did not win."""
    hot = [r for r in rows if r["fp"] and r["fp"] > 0.5]
    return hot, [r for r in hot if not r["fhit"]]


def _table(columns, rows):
    head = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    return [*head, *("| " + " | ".join(map(str, row)) + " |" for row in rows), ""]


def _fold(name, lines):
    return ["<details>", f"<summary>{name}</summary>", "", *lines, "</details>", ""]


def _match(row, league=True):
    teams = f"{row['home']} {row['hg']}:{row['ag']} {row['away']}"
    return f"{row['league']}<br>{teams}" if league else teams


def _by_league(rows):
    leagues = defaultdict(list)
    for row in rows:
        leagues[row["league"]].append(row)
    return sorted(leagues.items(), key=lambda item: (-len(item[1]), item[0]))


def _picked(rows, pick, actual, hit, names=str):
    """What we said, how often, how often right, and how often it really happened."""
    said, real = Counter(r[pick] for r in rows), Counter(r[actual] for r in rows)
    good = Counter(r[pick] for r in rows if r[hit])
    order = sorted(set(said) | set(real), key=lambda k: (-said[k], -real[k], str(k)))
    return [(names(k), said[k], good[k], real[k]) for k in order]


def _picked_table(name, lines):
    return _table(
        (name, "我们报了", "猜中", "命中率", "真踢成这样的"),
        [
            (label, said, good, _percent(good, said) if said else "—", real)
            for label, said, good, real in lines
        ],
    )


def _upset_table(groups, name):
    lines = []
    for label, rows in groups:
        hot, cold = _favourites(rows)
        if hot:
            expected = f"{sum(1 - r['fp'] for r in hot):.0f}"
            caught = sum(r["hit"] for r in cold)
            rate = _percent(len(cold), len(hot))
            lines.append((label, len(hot), len(cold), rate, expected, caught))
    return _table((name, "一边倒", "冷了", "爆冷率", "照赔率该冷", "我们猜中"), lines)


def _league_tables(leagues):
    results = []
    for league, rows in leagues:
        right = sum(r["hit"] for r in rows)
        rate = f"**{_percent(right, len(rows))}**" if len(rows) >= FEW else "—"
        odds = _cell(rows, "fhit").split("<br>")[0]
        results.append(
            (league, len(rows), right, rate, odds, sum(r["actual"] == "d" for r in rows))
        )
    others = [
        (league, len(rows), *(_cell(rows, key) for key in OTHERS)) for league, rows in leagues
    ]
    return [
        "胜平负：",
        "",
        *_table(("联赛", "场数", "猜中", "命中率", "赔率猜中", "打平"), results),
        "别的玩法，各猜中几场：",
        "",
        *_table(("联赛", "场数", *OTHERS.values()), others),
    ]


def _directory(months):
    """One line per year, the newest first; every month is a link."""
    years = {}
    for month in sorted(months, reverse=True):
        years.setdefault(month[:4], []).append(f"[{int(month[5:])} 月]({month}.md)")
    lines = (f"## {year} 年：{' ｜ '.join(links)}" for year, links in years.items())
    return [text for line in lines for text in (line, "")]


def _around(months, month):
    order = sorted(months)
    at, links = order.index(month), ["[回到目录](index.md)"]
    if at:
        links.append(f"上一个：[{month_name(order[at - 1])}]({order[at - 1]}.md)")
    if at + 1 < len(order):
        links.append(f"下一个：[{month_name(order[at + 1])}]({order[at + 1]}.md)")
    return " ｜ ".join(links)


def _summary(rows, old):
    hot, cold = _favourites(rows)
    priced = [r for r in rows if r["fav"]]
    right = sum(r["hit"] for r in rows)
    text = f"**一句话**：报了 {len(rows)} 场，胜平负猜中 {right} 场"
    if len(rows) >= FEW:
        text += f"，命中率 **{_share(right, len(rows))}**"
    text += (f"（上个月 {_hits(old, 'hit')}）" if old else "") + "。"
    if priced:
        ours, theirs = sum(r["hit"] for r in priced), sum(r["fhit"] for r in priced)
        text += f"有赔率的 {len(priced)} 场里，我们中 {ours} 场，赔率最看好的中 {theirs} 场。"
    if hot:
        text += f"爆冷 {len(cold)} 场，我们猜中 {sum(r['hit'] for r in cold)} 场。"
    return text


def _kinds(rows, old):
    lines = []
    for name, key, odds in ALL_KINDS:
        ours = _known(rows, key)
        if not ours:
            continue
        theirs, last = _known(rows, odds) if odds else [], _known(old, key)
        line = [name, len(ours), sum(ours), f"**{_percent(sum(ours), len(ours))}**"]
        line.append(_percent(sum(theirs), len(theirs)) if theirs else "—")
        if old:
            line.append(_percent(sum(last), len(last)) if last else "—")
        lines.append(line)
    columns = ("玩法", "场数", "猜中", "命中率", "赔率的命中率", *(["上个月我们"] if old else []))
    out = ["## 一、每种玩法", "", *_table(columns, lines)]
    if any(r["fav"] for r in rows):
        counts = [f"{name} {_hits(rows, odds)}" for name, _, odds in KINDS if _known(rows, odds)]
        out += ["赔率最看好的，各是多少场中多少场：" + "；".join(counts) + "。", ""]
    if old:
        counts = [f"{name} {_hits(old, key)}" for name, key, _ in KINDS if _known(old, key)]
        out += ["上个月我们：" + "；".join(counts) + "。", ""]
    half, both = len(_known(rows, "half")), len(_known(rows, "hf"))
    if half != both:
        out += [f"上半场有 {half} 场有数，半全场只有 {both} 场有数。", ""]
    elif both < len(rows):
        out += [
            f"上半场、半全场只有 {both} 场有数，别的场那时候还没开始报，或者没有半场比分。",
            "",
        ]
    return out


def _leagues(leagues):
    big = [item for item in leagues if len(item[1]) >= FEW]
    small = [item for item in leagues if len(item[1]) < FEW]
    out = ["## 二、每个联赛", ""]
    out += [f"不到 {FEW} 场的联赛折在下面，只写猜中几场：场次太少，百分比没意思。", ""]
    if big:
        out += _league_tables(big)
    if small:
        out += _fold(f"不到 {FEW} 场的 {len(small)} 个联赛，点开看", _league_tables(small))
    return out


def _upsets(rows, old, leagues):
    out = ["## 三、爆冷", ""]
    out += ["赔率觉得一个队有一半以上的机会赢（一边倒），结果没赢，就算爆冷。", ""]
    hot, cold = _favourites(rows)
    if not hot:
        return [*out, "这个月没有这样的比赛。", ""]
    last, last_cold = _favourites(old)
    caught = [r for r in cold if r["hit"]]
    text = f"- 一边倒的 {len(hot)} 场，冷了 {len(cold)} 场"
    if len(hot) >= FEW:
        text += f"，**爆冷率 {_share(len(cold), len(hot))}**"
    if last:
        rate = f"，{_share(len(last_cold), len(last))}" if len(last) >= FEW else ""
        text += f"（上个月 {len(last)} 场冷 {len(last_cold)} 场{rate}）"
    out.append(text + f"。照赔率自己算，该冷 {sum(1 - r['fp'] for r in hot):.0f} 场。")
    drawn = sum(r["actual"] == "d" for r in cold)
    out.append(f"- {len(cold)} 场里，打平 {drawn} 场，热门直接输掉 {len(cold) - drawn} 场。")
    listed = "；".join(f"{_match(r, False)}（我们报{SIDES[r['pick']]}）" for r in caught)
    same = sum(r["pick"] == r["fav"] for r in hot)
    out += [
        f"- **我们猜中 {len(caught)} 场**{'：' + listed if caught else ''}。"
        f"{len(hot)} 场里有 {same} 场，我们选的就是那个热门。",
        "",
    ]
    bands = ((0.5, 0.6, "五成到六成"), (0.6, 0.7, "六成到七成"), (0.7, 2, "七成以上"))
    groups = [
        ("主队是热门", [r for r in hot if r["fav"] == "h"]),
        ("客队是热门", [r for r in hot if r["fav"] == "a"]),
        *((name, [r for r in hot if low < r["fp"] <= high]) for low, high, name in bands),
    ]
    out += _upset_table(groups, "赔率给热门的把握")
    crowded = [item for item in leagues if len(_favourites(item[1])[0]) >= 5]
    if crowded:
        out += _upset_table(crowded, "联赛（一边倒五场以上的）")
    if cold:
        lines = [
            (
                r["kick"][:5],
                _match(r),
                f"{SIDES[r['fav']]} {100 * r['fp']:.0f}%",
                f"{100 * r['P'][r['fav']]:.0f}%",
                SIDES[r["pick"]] + (" ✓" if r["hit"] else ""),
            )
            for r in sorted(cold, key=lambda r: (-r["fp"], r["kick"], r["home"]))
        ]
        out += _fold(
            f"这 {len(cold)} 场冷门，点开看（赔率最有把握的排最前）",
            _table(("日期", "比赛", "赔率看好", "我们给它", "我们报"), lines),
        )
    return out


def _scores(rows):
    if not rows:
        return []
    most = _picked(rows, "score_pick", "score_actual", "score")
    name, said, good, real = most[0]
    out = ["## 四、比分", ""]
    out += [
        f"- 报的比分里 {name} 最多：{len(rows)} 场里报了 {said} 场，中 {good} 场；"
        f"真踢成 {name} 的有 {real} 场。",
        "- 照竞彩的分法，太大的比分合成「胜其他」「平其他」「负其他」，也各算一种。",
        "",
    ]
    out += _picked_table("比分", most[:12])
    right = [(r["kick"][:5], r["league"], _match(r, False)) for r in rows if r["score"]]
    if right:
        name = f"猜中比分的 {len(right)} 场，点开看"
        out += _fold(name, _table(("日期", "赛事", "比赛"), right))
    return out


def _said(rows):
    out = ["## 五、我们都报了什么", ""]
    out += _picked_table("胜平负", _picked(rows, "pick", "actual", "hit", SIDES.get))
    halves = [dict(r, half_actual=r["hf_actual"][0]) for r in rows if r.get("half") is not None]
    if halves:
        first = _picked(halves, "half_pick", "half_actual", "half", SIDES.get)
        out += _picked_table("上半场", first)
    if full := [r for r in halves if r.get("hf") is not None]:
        both = _picked(full, "hf_pick", "hf_actual", "hf", lambda k: HALVES[k[0]] + HALVES[k[1]])
        out += _picked_table("半全场", both)
    if totals := [r for r in rows if r.get("goals") is not None and r.get("goals_pick")]:
        goals = _picked(
            totals,
            "goals_pick",
            "goals_actual",
            "goals",
            lambda k: "7 个以上" if k == "7+" else f"{k} 个",
        )
        out += _picked_table("总进球", sorted(goals))
    wrong = [r for r in rows if not r["hit"]]
    drawn = sum(r["actual"] == "d" and r["pick"] != "d" for r in wrong)
    out += [f"胜平负猜错的 {len(wrong)} 场里，有 {drawn} 场是打平没报出来的。", ""]
    return out


def _confidence(rows):
    bands = (
        (0.6, 2, "六成以上"),
        (0.5, 0.6, "五成到六成"),
        (0.4, 0.5, "四成到五成"),
        (0, 0.4, "不到四成"),
    )
    lines = []
    for low, high, name in bands:
        group = [r for r in rows if low <= r["p"] < high]
        if group:
            right, expected = sum(r["hit"] for r in group), sum(r["p"] for r in group)
            rate = _percent(right, len(group))
            lines.append((name, len(group), right, rate, f"{expected:.0f}"))
    columns = ("我们的把握", "场数", "猜中", "命中率", "照把握该中")
    return ["## 六、越有把握，是不是越准", "", *_table(columns, lines)]


def _apart(rows):
    priced = [r for r in rows if r["fav"]]
    apart = [r for r in priced if r["fav"] != r["pick"]]
    ours, theirs = sum(r["hit"] for r in apart), sum(r["fhit"] for r in apart)
    far = [r for r in priced if r["p"] - r["qp"] >= 0.1]
    return [
        "## 七、和赔率看法不一样的时候",
        "",
        f"- 两边看好的不一样，有 {len(apart)} 场：我们对 {ours} 场，赔率对 {theirs} 场，"
        f"都没对 {len(apart) - ours - theirs} 场。",
        f"- 我们比赔率高出十个点以上的 {len(far)} 场：我们自己说该中 "
        f"{sum(r['p'] for r in far):.0f} 场，赔率说该中 {sum(r['qp'] for r in far):.0f} 场，"
        f"真中 {sum(r['hit'] for r in far)} 场。",
        "",
    ]


def _weeks(month, rows):
    weeks = defaultdict(list)
    for row in rows:
        day = date(int(month[:4]), *map(int, row["kick"][:5].split("-")))
        weeks[day - timedelta(days=day.weekday())].append((day, row))
    lines = []
    for _, group in sorted(weeks.items()):
        days, games = [day for day, _ in group], [row for _, row in group]
        span = f"{min(days):%m-%d}"
        if len(set(days)) > 1:
            span += f" 到 {max(days):%m-%d}"
        right = sum(r["hit"] for r in games)
        rate = _percent(right, len(games))
        scores, upsets = sum(_known(games, "score")), len(_favourites(games)[1])
        lines.append((span, len(games), right, rate, scores, upsets))
    columns = ("哪几天", "场数", "胜平负猜中", "命中率", "比分猜中", "冷门")
    return ["## 八、每一周", "", *_table(columns, lines)]


def _paper(record):
    out = ["## 九、纸上记账（没有真的买）", ""]
    if picks := record.get("picks"):
        single, double = picks["single"], picks["double"]
        out.append(
            f"- 单关挑了 {single['count']} 次、中 {single['wins']} 次；"
            f"二串一挑了 {double['count']} 次、中 {double['wins']} 次。"
        )
    else:
        out.append("- 单关、二串一：那时候还没开始记。")
    if record.get("sfc"):
        all_games, nine = record["sfc"]["sfc"], record["sfc"]["nine"]
        best = f"，最多对 {all_games['best']} 场" if "best" in all_games else ""
        out.append(
            f"- 十四场 {all_games['count']} 期{best}，中 {all_games['wins']} 期。"
            f"任九 {nine['count']} 期，中 {nine['wins']} 期。"
        )
    return [*out, ""]


def _every(rows):
    lines = []
    for r in rows:
        ours = f"{SIDES[r['pick']]} {100 * r['p']:.0f}%"
        if r.get("score_pick"):
            ours += f"<br>{r['score_pick']}"
        odds = f"{SIDES[r['fav']]} {100 * r['fp']:.0f}%" if r["fav"] else "—"
        right = "、".join(name for key, name in SHORT.items() if r.get(key)) or "都没中"
        lines.append((r["kick"].replace(" ", "<br>"), _match(r), ours, odds, right))
    return _fold(
        f"{len(rows)} 场全在这里，点开看",
        _table(("开球", "比赛", "我们报", "赔率看好", "猜中了什么"), lines),
    )


def _switch_lines(month, record, changes):
    def tally(version):
        for model in record["models"]:
            if model["name"] == GOAL_PRICING and version in model["versions"]:
                return f"{model['count']} 场中 {model['hits']} 场"
        return "0 场中 0 场"

    for day, before, after in changes:
        if f"{day:%Y-%m}" == month:
            yield f"这个月 {day.day} 号换的模型：换以前 {tally(before)}，换以后 {tally(after)}。"
            yield ""
            return  # One notice per month, even if the previous version resumes later.


def month_page(month, rows, old, record, months, at=None, *, changes=()):
    """``old`` is the month before. ``at`` is set only while the month is still running, so the
    page of a finished month stays byte-identical until one of its numbers changes."""
    leagues = _by_league(rows)
    scored = [r for r in rows if r.get("score") is not None and r.get("score_pick")]
    running = f"这个月还没过完，数到北京时间 {at}。" if at else ""
    out = [marker(month), _around(months, month), "", f"# {month_name(month)}复盘", ""]
    out.extend(_switch_lines(month, record, changes))
    out += [
        f"只数竞彩卖的比赛，每一场用开球前最后报的那一版。只对照，不下注。{running}",
        "",
        _summary(rows, old),
        "",
        NOTE_START,
        NOTE_END,
        "",
    ]
    out += [*_kinds(rows, old), *_leagues(leagues), *_upsets(rows, old, leagues)]
    out += [*_scores(scored), *_said(rows), *_confidence(rows), *_apart(rows)]
    out += [*_weeks(month, rows), *_paper(record), "## 十、每一场", ""]
    every = _every(rows)
    if len("\n".join(out + every)) > LIMIT:
        every = [f"场次太多放不下，看[每一场的明细](../monthly/{month}.md)。", ""]
    return "\n".join(out + every).rstrip() + "\n"


def index_page(months, at, current):
    games = [row for rows in months.values() for row in rows]
    hot, cold = _favourites(games)
    priced = [r for r in games if r["fav"]]
    called = [r for r in games if r["pick"] == "d"]
    out = ["# 每月复盘（给所有者看）", "", "**点月份，就在这一页里往下跳到那个月**：", ""]
    out += _directory(months)
    out += [
        "只数竞彩卖的比赛，每一场用开球前最后报的那一版。只对照，不下注。"
        f"数到北京时间 {at}。表里上面是猜中几场，下面是命中率。",
        "",
    ]
    lines = []
    for month, rows in sorted(months.items(), reverse=True):
        upsets = _favourites(rows)[1]
        lines.append(
            (
                f"[{month}]({month}.md)" + ("<br>没过完" if month == current else ""),
                len(rows),
                *(_cell(rows, key) for key in SHORT),
                f"{len(upsets)} 场<br>猜中 {sum(r['hit'] for r in upsets)}",
            )
        )
    out += _table(("月份", "场数", *SHORT.values(), "冷门"), lines)
    out += [NOTE_START, NOTE_END, "", f"## 从 {month_name(min(months))}到现在合起来", ""]
    totals = []
    for name, key, odds in ALL_KINDS:
        if ours := _known(games, key):
            theirs = _known(games, odds) if odds else []
            rate = f"**{_percent(sum(ours), len(ours))}**"
            other = _percent(sum(theirs), len(theirs)) if theirs else "—"
            totals.append((name, len(ours), sum(ours), rate, other))
    out += _table(("玩法", "场数", "猜中", "命中率", "赔率的命中率"), totals)
    out += [
        f"- **冷门**：赔率一边倒的 {len(hot)} 场，冷了 {len(cold)} 场，"
        f"我们猜中 {sum(r['hit'] for r in cold)} 场；"
        f"{sum(r['pick'] == r['fav'] for r in hot)} 场我们选的就是那个热门。",
        f"- **平局**：打平 {sum(r['actual'] == 'd' for r in games)} 场，"
        f"我们报过 {len(called)} 场平，中 {sum(r['hit'] for r in called)} 场。",
        f"- **和赔率比**：同样的 {len(priced)} 场，我们中 {sum(r['hit'] for r in priced)} 场，"
        f"赔率最看好的中 {sum(r['fhit'] for r in priced)} 场。",
        "",
    ]
    big = [item for item in _by_league(games) if len(item[1]) >= FEW]
    out += [f"## 每个联赛合起来（{FEW} 场以上的）", "", *_league_tables(big)]
    out += ["爆冷：", "", *_upset_table(big, "联赛")]
    return "\n".join(out).rstrip() + "\n"


def build(months, records, at, *, changes=()):
    """Return ``{file stem: text}``; a month without a finished match has no page."""
    months = {
        month: sorted(rows, key=lambda r: (r["kick"], r["home"]))
        for month, rows in months.items()
        if rows
    }
    if not months:
        return {}
    current, stamp = f"{at:%Y-%m}", f"{at:%Y-%m-%d %H:%M}"
    pages = {"index": index_page(months, stamp, current)}
    for month, rows in months.items():
        old, running = months.get(_before(month), []), stamp if month == current else None
        pages[month] = month_page(
            month, rows, old, records[month], months, running, changes=changes
        )
    return pages


def github_text(text, old, urls, folder):
    """Turn an archived page into GitHub text, or ``None`` when ``old`` must not be touched.

    Relative links become ``urls``; whatever people wrote between the two markers is kept.
    """
    text = text.replace("](../", f"]({folder}/")
    for name, url in urls.items():
        text = text.replace(f"]({name}.md)", f"]({url})")
    if old.count(NOTE_START) != 1 or old.count(NOTE_END) != 1:
        return None
    if old.index(NOTE_END) < old.index(NOTE_START):
        return None
    note = old.split(NOTE_START)[1].split(NOTE_END)[0]
    return text.split(NOTE_START)[0] + NOTE_START + note + NOTE_END + text.split(NOTE_END)[1]
