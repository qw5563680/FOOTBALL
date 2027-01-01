"""Render the weekly scorecard without reading or changing inputs."""

from zucai.scoreboard.weekly_metrics import COMPARISONS, MODELS, POOLS

ODDS_RULE = "各玩法取同场最晚一份完整的竞彩报价，采集时刻不晚于正式预测生成时刻，按倒数归一去抽水。"


def _number(value, *, percent=False):
    if value is None:
        return "未归档"
    return f"{value:.2%}" if percent else f"{value:.4f}"


def _lead(name, pair):
    if pair["status"] == "too_few_matches":
        return f"{name}，对竞彩赔率同场 {pair['n']} 场，场次太少，不下结论。"
    lower, upper = pair["ci95"]
    if upper < 0:
        message = "正式模型的概率更接近实际结果。"
    elif lower > 0:
        message = "竞彩赔率的概率更接近实际结果。"
    else:
        message = "差异未确定。"
    return f"{name}，同场 {pair['n']} 场，每场 Log Loss 差 {pair['difference']:+.4f}。{message}"


def _point(number):
    return "场次太少" if number is None else f"{number:+.4f}"


def _progress(name, pair, cumulative, previous):
    current = pair["difference"]
    last = previous["formal_odds"][name] if previous else None
    if last is None and previous is None:
        return (
            "与竞彩赔率的差距（正式模型减赔率）上期无，本期 "
            f"{_point(current)}，累计 {_point(cumulative)}。这是第一张。"
        )
    text = (
        "与竞彩赔率的差距（正式模型减赔率）上期 "
        f"{_point(last)}，本期 {_point(current)}，累计 {_point(cumulative)}。"
    )
    if last is None or current is None:
        return text + "场次太少，不下结论。"
    lower, upper = pair["ci95"]
    if last > upper:
        return text + "比上期好。"
    if last < lower:
        return text + "比上期差。"
    return text + "和上期比说不准，一周的起伏比这个差别大。"


def _table_line(scope, name, row, pool):
    cells = [
        scope,
        name,
        str(row["n"]),
        _number(row["log_loss"]),
        _number(row["hit_rate"], percent=True),
    ]
    if pool == "crs":
        cells.append(_number(row["top_five_hit_rate"], percent=True))
    if pool == "ttg":
        expected = row["expected_goals"]
        bound = row["expected_goals_lower_bound"]
        cells.append(f"至少 {_number(bound)}" if bound is not None else _number(expected))
        cells.append(_number(row["actual_goals"]))
    return "| " + " | ".join(cells) + " |"


def _absence_line(impact):
    from zucai.predict.goal_pricing.t150_report import pair_text
    from zucai.scoreboard.score import instant
    from zucai.sources.sporttery import BEIJING

    start = instant(impact["start_utc"]).astimezone(BEIJING).date()
    pairs = impact["pools"]
    text = "，".join(f"{name} {pair_text(pairs[key])}" for key, name in POOLS.items())
    warning = (
        "不足 12 周的玩法周数不够，区间不可靠。"
        if any(pair["blocks"] < 12 for pair in pairs.values())
        else ""
    )
    return (
        f"**伤停起了多大作用**　从北京时间 {start} 起，至少一侧有赛前名单的 {impact['n']} 场。"
        f"每场 Log Loss 带伤停减不带，负数表示带上后损失更低。{text}。"
        f"各玩法满 4 个 UTC 周才列区间（按周重抽 2,000 次，种子 3301）。{warning}"
    )


def render(card):
    period, cumulative = (card[key]["markets"] for key in ("period", "cumulative"))
    lines = [
        f"# 每周成绩单 {card['period_end_beijing']}（北京时间）",
        "",
        *[
            _lead(title, period[pool]["comparisons"]["formal_odds"])
            for pool, title in POOLS.items()
        ],
        "",
        f"本期按北京时间上周五 12:00 至 {card['period_end_beijing']} 12:00 的开球时间取样。",
        f"记分截点为 {card['score_through_utc']}（UTC）。"
        f"本期 {card['period']['matches']} 场，累计 {card['cumulative']['matches']} 场。",
        "每场取开球前已发布的最后一批正式预测。累计从首批已发布的新模型预测起算。BET 禁用。",
        "",
    ]
    if impact := card.get("absence_impact"):
        lines.extend([_absence_line(impact), ""])
    for pool, title in POOLS.items():
        name = dict(crs=" | 前五命中率", ttg=" | 预期进球 | 实际进球").get(pool, "")
        divider = dict(crs=" | ---:", ttg=" | ---: | ---:").get(pool, "")
        lines.extend(
            [
                f"## {title}",
                "",
                "| 范围 | 来源 | 场数 | 每场 Log Loss | 首选命中率" + name + " |",
                "| --- | --- | ---: | ---: | ---:" + divider + " |",
            ]
        )
        counts = set()
        for scope, block in (("本期", period[pool]), ("累计", cumulative[pool])):
            for model, label in MODELS.items():
                row = block["models"][model]
                counts.add(row["n"])
                lines.append(_table_line(scope, label, row, pool))
        if len(counts) > 1:
            lines.extend(["", "场数不一样的两行不能直接比，同一批比赛的比较看下一张表。"])
        lines.extend(
            [
                "",
                "| 范围 | 同场比较 | 场数 | 每场 Log Loss 差 | 95% 区间 |",
                "| --- | --- | ---: | ---: | --- |",
            ]
        )
        for scope, block in (("本期", period[pool]), ("累计", cumulative[pool])):
            for key, (_, _, label) in COMPARISONS.items():
                pair = block["comparisons"][key]
                if pair["status"] == "too_few_matches":
                    cells = "场次太少，不下结论 |"
                else:
                    low, high = pair["ci95"]
                    cells = f"{pair['difference']:+.4f} | [{low:+.4f}, {high:+.4f}]"
                lines.append(f"| {scope} | {label} | {pair['n']} | {cells} |")
        lines.extend(
            [
                "",
                _progress(
                    pool,
                    period[pool]["comparisons"]["formal_odds"],
                    cumulative[pool]["comparisons"]["formal_odds"]["difference"],
                    card["previous"],
                ),
                "",
            ]
        )
    lines.extend(
        [
            ODDS_RULE + "缺整份报价的场次从赔率行及其配对比较剔除。",
            "区间按北京时间比赛日整块重抽样 2,000 次，使用固定种子。少于 30 场时只列场数。",
            "正式和后台模型的比分前五按精确比分算，竞彩按 31 档算。"
            "总进球的 7+ 档只支持竞彩预期进球下界。",
            "闭眼基线按每场预测前的三年国内联赛频率算，胜平负命中按猜主胜算。"
            "原记分表未保存胜平负损失差、基线比分前五或预期进球时，对应项留空。",
            "",
        ]
    )
    return "\n".join(lines).encode()
