"""Render the T142 held-out evidence already computed by offline evaluation."""

from zucai.predict.base import utc

_NAMES = dict(had="胜平负", crs="比分", ttg="总进球", hafu="半全场")
_REFERENCES = dict(
    model="进球定价",
    team="正式球队模型",
    shots="射正混合候选",
    blind="闭眼基线",
    market="竞彩赔率",
    score_only="只看比分（w=0）",
    three_hours="3 小时时钟",
)
_GATE_NAMES = dict(team="正式球队模型", shots="射正混合候选", blind="闭眼基线")


def _number(value, *, percent=False):
    if value is None:
        return "—"
    return f"{value:.2%}" if percent else f"{value:.4f}"


def _status(passed):
    return "通过" if passed else "未通过"


def _measure(label, measure):
    return (
        f"| {label} | {measure['n']} | {_number(measure['expected'])} | "
        f"{_number(measure['observed'])} | {_number(measure['absolute_gap'])} |"
    )


def render(summary, manifest):
    fixture = manifest["status"] == "合成样本验收"
    cutoff = utc(manifest["as_of_utc"]).tz_convert("Asia/Shanghai").isoformat()
    lines = [
        "# 进球定价模型（实验）留出回放",
        "",
        "合成样本验收。" if fixture else f"本次离线回放{_status(summary['passed'])}。",
        f"留出 {summary['n']:,} 场；开奖玩法只按有效90分钟赛果评分。",
        f"留出截点（北京时间）`{cutoff}`，UTC `{manifest['as_of_utc']}`。",
        f"选参文件 SHA256 `{manifest['selection_sha256']}`。",
        "",
        "## 四种玩法",
        "",
        "Log Loss 越低越好。差是新模型减对照，只用两边都有概率的同一场比赛。"
        "区间按 UTC 周整块重抽样 2,000 次。竞彩赔率只作对照，选参和门槛均排除赔率。",
        "",
        "| 玩法 | 方案 | 评分场数 | Log Loss | 首选命中率 | 配对场数 | 差及 95% 区间 |",
        "| --- | --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for pool, label in _NAMES.items():
        market = summary["markets"][pool]
        for model, name in _REFERENCES.items():
            stats = market["models"][model]
            pair = market["paired"].get(model)
            delta = "—"
            if pair is not None:
                delta = _number(pair["difference"])
                if pair["interval"]:
                    low, high = pair["interval"]
                    delta += f" [{_number(low)}, {_number(high)}]"
            lines.append(
                f"| {label} | {name} | {stats['n']} | {_number(stats['log_loss'])} | "
                f"{_number(stats['top_accuracy'], percent=True)} | {pair['n'] if pair else '—'} "
                f"| {delta} |"
            )
    lines.extend(
        [
            "",
            "## 过关条件",
            "",
            "| 对照 | 玩法 | 配对场数 | 差的区间上界 | 结果 |",
            "| --- | --- | ---: | ---: | --- |",
        ]
    )
    gates = summary["gates"]
    for name, label in _GATE_NAMES.items():
        for pool, market in gates[name]["by_market"].items():
            lines.append(
                f"| {label} | {_NAMES[pool]} | {market['n']} | "
                f"{_number(market['interval_upper'])} | {_status(market['passed'])} |"
            )
    measures = summary["calibration"]
    audit = gates["leakage"]
    lines.extend(
        [
            "",
            f"- 可知时间检验{_status(audit['passed'])}。抽查 {audit['checked']} 场，"
            f"截点后被使用的记录 {audit['used_after_cutoff']} 行，"
            f"重算差异 {len(audit.get('mismatches', []))} 场。",
            "",
            "## 进球和 1:1 偏差",
            "",
            "| 指标 | 场数 | 预测 | 实际 | 绝对差 |",
            "| --- | ---: | ---: | ---: | ---: |",
            _measure("平均总进球", measures["mean_goals"]),
            *(
                _measure(f"预期总进球 {label}档", measure)
                for label, measure in zip("低中高", measures["goal_tertiles"], strict=True)
            ),
            _measure("1:1 平均概率", measures["draw_1_1"]),
            "",
        ]
    )
    for name, label in (
        ("mean_goals", "平均总进球"),
        ("goal_tertiles", "分档总进球"),
        ("draw_1_1", "1:1 平均概率"),
    ):
        check = gates["calibration"]["checks"][name]
        lines.append(f"- {label}门槛 {check['threshold']}，{_status(check['passed'])}。")
    lines.extend(
        [
            "",
            "## 赛事覆盖",
            "",
            "| 赛事 | 场数 | 有技术统计 | 比例 |",
            "| --- | ---: | ---: | ---: |",
        ]
    )
    for league, row in summary["league_statistics_coverage"].items():
        lines.append(
            f"| {league} | {row['n']} | {row['with_statistics']} | "
            f"{_number(row['share'], percent=True)} |"
        )
    if missing := summary["unavailable_comparators"]:
        lines.extend(["", "### 对照缺口", ""])
        for league, failures in missing.items():
            lines.append(
                f"- {league} " + "、".join(f"{reason} {n} 场" for reason, n in failures.items())
            )
    lines.extend(
        [
            "",
            "`summary.json` 包含五个选定参数、应得进球回归系数、分赛事和分技术数据的成绩。"
            "`predictions.jsonl` 保留逐场比分表、四项概率、对照和赛果。",
            "",
        ]
    )
    return "\n".join(lines)
