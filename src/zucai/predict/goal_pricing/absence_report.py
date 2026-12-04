"""Render the T148 paired holdout evidence without recomputing model results."""

from zucai.predict.base import utc

_MARKETS = dict(had="胜平负", crs="比分", ttg="总进球", hafu="半全场")
_SCOPES = {"all": "留出全部（严格口径）", "strict": "严格赛前名单", "reference": "参考，偏乐观"}
_EUROPE = {"欧冠": "欧冠", "欧罗巴": "欧联"}


def _delta(value):
    return "—" if value is None else f"{value:+.6f}"


def _interval(market):
    if (interval := market["interval"]) is None:
        return "—"
    return f"[{_delta(interval[0])}, {_delta(interval[1])}]"


def _conclusion(markets):
    clauses = []
    for key, label in _MARKETS.items():
        market = markets[key]
        if (difference := market["difference"]) is None:
            clauses.append(f"{label}没有可评分比赛")
            continue
        interval = market["interval"]
        status = (
            "区间无法计算"
            if interval is None
            else "区间包含 0"
            if interval[0] <= 0 <= interval[1]
            else "区间高于 0"
            if interval[0] > 0
            else "区间低于 0"
        )
        clauses.append(f"{label} {_delta(difference)}（{status}）")
    return "、".join(clauses) + "。"


def render(summary, manifest):
    strict = summary["groups"]["strict"]
    cutoff = utc(manifest["as_of_utc"])
    lines = [
        "# T148 缺阵人数留出回放",
        "",
        "合成样本验收。" if summary["decision"] is None else f"回放结论「{summary['decision']}」。",
    ]
    if (example := summary["example"]) is not None:
        lines.append(
            f"以 {example['home']} 对 {example['away']} 为例，主队从缺 {example['count_before']} 人"
            f"变为缺 {example['count_after']} 人，模型给出的主胜概率移动"
            f" {example['home_win_pp']:+.2f} 个百分点。"
            f"主队、客队的进球率分别变化 {example['own_expected_goals_pct']:+.2f}%、"
            f"{example['opponent_expected_goals_pct']:+.2f}%。"
        )
    lines.extend(
        [
            f"严格表有 {strict['n']:,} 场、覆盖 {strict['utc_weeks']} 个 UTC 周。"
            "只按这组比赛判定。四个玩法的 Log Loss 变化为" + _conclusion(strict["markets"]),
            *([f"{strict['weeks_warning']}。"] if strict["weeks_warning"] else []),
            "严格表允许使用直到开球前才查到的名单，日常预测通常更早。"
            "这组比赛可用来挡住明显变差，样本较少，无法证明变准。",
            (
                "参考，偏乐观。该表允许使用事后补录的最终名单，仅供比较，不参与判定和截点抽查。"
                if "reference" in summary["groups"]
                else "参考，偏乐观的对照表默认关闭。"
            ),
            "",
            f"留出截点（北京时间）`{cutoff.tz_convert('Asia/Shanghai').isoformat()}`，"
            f"UTC `{cutoff.isoformat()}`。缺阵正则强度固定为 1。"
            f"固定参数文件 SHA256 `{manifest['fixed_parameters_sha256']}`。",
            "",
            "## 留出评估",
            "",
            "差值为带伤停减不带伤停，负数代表改善。每个玩法仅使用双方都有概率且有有效赛果的比赛。"
            "95% 区间按 UTC 周整块重抽样 2,000 次。",
            "",
            "| 范围 | 比赛总数 | 玩法 | 配对数 | 不带 Log Loss | 带伤停 Log Loss "
            "| 差值 | 95% 区间 |",
            "| --- | ---: | --- | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for scope, label in _SCOPES.items():
        if scope not in summary["groups"]:
            continue
        group = summary["groups"][scope]
        for key, market_label in _MARKETS.items():
            market = group["markets"][key]
            left = market["baseline_log_loss"]
            right = market["model_log_loss"]
            left_text = "—" if left is None else f"{left:.6f}"
            right_text = "—" if right is None else f"{right:.6f}"
            lines.append(
                f"| {label} | {group['n']} | {market_label} | {market['n']} | {left_text} | "
                f"{right_text} | {_delta(market['difference'])} | {_interval(market)} |"
            )
    lines.extend(
        [
            "",
            "## 各赛事至少一侧有名单",
            "",
            "| 赛事 | 范围 | 场数 | 胜平负差 | 比分差 | 总进球差 | 半全场差 |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for league, entries in summary["leagues"].items():
        for scope, table in entries.items():
            changes = " | ".join(_delta(table["markets"][key]["difference"]) for key in _MARKETS)
            lines.append(
                f"| {_EUROPE.get(league, league)} | {_SCOPES[scope]} | {table['n']} | {changes} |"
            )
    lines.extend(
        [
            "",
            "## 训练名单和系数",
            "",
            "人数超过 10 以 10 计。缺值不调整。下表训练占比按各折单独计算。",
            "",
            "| 周截点 UTC | 训练场数 | 已列出／比例 | 自己缺一人进球率变化 "
            "| 对手缺一人进球率变化 | 限制为 0 |",
            "| --- | ---: | --- | ---: | ---: | --- |",
        ]
    )
    for week, row in summary["weekly"].items():
        sides = {"own": "自己缺人", "opponent": "对手缺人"}
        clamped = "、".join(
            sides[side] for side, zeroed in row["direction_zeroed"].items() if zeroed
        )
        own, opponent = (row["goal_rate_change_pct"][side] for side in sides)
        lines.append(
            f"| {week} | {row['training_matches']} | {row['training_matches_with_list']}／"
            f"{row['training_share_with_list']:.1%} | {own:+.2f}% | {opponent:+.2f}% | "
            f"{clamped or '—'} |"
        )
    audit = summary["audit"]
    lines.extend(
        [
            "",
            "## 截点抽查",
            "",
            f"移除训练截点后可知的赛果、技术记录和伤停名单，并单独移除每场开球时或"
            f"之后采到的名单。严格口径独立重算 {audit['checked']} 场，其中 "
            f"{audit['listed_checked']} 场至少一侧有赛前名单。"
            f"证据或概率差异 {len(audit['mismatches'])} 场，进入训练的超时记录 "
            f"{audit['used_after_cutoff']} 行。",
            "",
        ]
    )
    return "\n".join(lines)
