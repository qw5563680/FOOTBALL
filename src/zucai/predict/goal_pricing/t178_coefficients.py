"""Chinese coefficient tables for the full T164 metric profile only."""

from math import isfinite

from zucai.predict.goal_pricing.model import (
    FULL_METRIC_PROFILE,
    LEGACY_METRIC_PROFILE,
    STAT_TIERS,
    earned_feature_names,
)

TEAM_LABELS = {
    "expected_goals": "预期进球",
    "shots_on_target": "射正",
    "shots_inside_box": "禁区内射门",
    "shots": "总射门",
    "shots_outside_box": "禁区外射门",
    "shots_blocked": "被封堵射门",
    "corners": "角球",
    "possession": "控球率",
    "pass_accuracy": "传球成功率",
    "penalty_goals": "点球进球数",
    "red_fraction": "本队少一人踢的时长比例",
    "opponent_red_fraction": "对手少一人踢的时长比例",
    "fouls": "犯规",
    "offsides": "越位",
    "saves": "扑救",
    "goals_prevented": "扑救挽救进球",
    "yellow_cards": "黄牌",
    "red_cards": "红牌张数",
    "passes": "传球总数",
    "free_kicks": "任意球",
    "free_kicks_conceded": "被判任意球",
}
PLAYER_LABELS = {
    "rating": "评分",
    "shots": "射门",
    "shots_on_target": "射正",
    "key_passes": "关键传球",
    "successful_dribbles": "过人成功",
    "fouls_drawn": "被犯规",
    "offsides": "越位",
    "tackles": "抢断",
    "interceptions": "拦截",
    "blocks": "封堵",
    "duels_won": "对抗成功",
    "fouls_committed": "犯规",
    "saves": "门将扑救",
    "goals_prevented": "门将挽救的进球",
    "passes": "传球总数",
    "passes_accurate": "传球成功数",
    "duels": "对抗总数",
    "dribble_attempts": "过人尝试",
    "dribbled_past": "被过",
    "yellow_cards": "黄牌",
    "red_cards": "红牌",
    "penalties_won": "造点",
    "penalties_committed": "送点",
    "penalties_missed": "罚丢点球",
    "penalties_saved": "扑出点球（仅门将）",
    "substitute": "是否替补上场",
    "captain": "是否队长",
    "goals": "进球",
    "assists": "助攻",
    "goals_conceded": "丢球",
    "penalties_scored": "罚进点球",
}
ARITHMETIC_FIELDS = frozenset(("goals", "assists", "goals_conceded", "penalties_scored"))
ARITHMETIC_NOTE = "这一项和球队当场进球是算术关系，分量不全是检验出来的"


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError("T178 报告分量须为有限数值")
    return float(value)


def _count(value):
    if type(value) is not int or value < 0:
        raise ValueError("T178 报告的训练球队侧数无效")
    return value


def _coefficients(value, names):
    if not isinstance(value, dict) or value.keys() != names.keys():
        raise ValueError("T178 报告分量与完整指标清单不一致")
    return {key: _finite(value[key]) for key in names}


def _number(value):
    number = f"{value:.6f}"
    return number + ("（数据说没用）" if abs(value) < 0.001 else "")


def render_coefficients(weights, *, metric_profile):
    """Render one selected-fit receipt; legacy reports receive no additional bytes."""
    if metric_profile in (None, LEGACY_METRIC_PROFILE):
        return ""
    if metric_profile != FULL_METRIC_PROFILE:
        raise ValueError("T178 报告指标清单无效")
    if not isinstance(weights, dict) or not isinstance(weights.get("team"), dict):
        raise ValueError("T178 报告缺少球队拟合回执")
    names = earned_feature_names(extended=True, metric_profile=FULL_METRIC_PROFILE)
    if tuple(TEAM_LABELS) != names or set(weights["team"]) - set(STAT_TIERS):
        raise ValueError("T178 报告球队指标或数据档无效")
    players = weights.get("players")
    if not isinstance(players, dict):
        raise ValueError("T178 报告缺少球员拟合回执")
    attack = _coefficients(players.get("attack"), PLAYER_LABELS)
    defense = _coefficients(players.get("defense"), PLAYER_LABELS)
    player_count = _count(players.get("n_sides"))
    _finite(players.get("attack_intercept"))
    _finite(players.get("defense_intercept"))
    lines = [
        "",
        "## 各项指标学到的分量",
        "",
        "以下为选定版本参数文件所保存的拟合分量，逐周拟合回执另见 `coefficients.jsonl`。",
    ]
    if cutoff := weights.get("reference_cutoff_utc"):
        lines.append(f"拟合参考截点（UTC）为 `{cutoff}`。")
    lines.extend(
        (
            "球队列为标准化输入的回归分量。球员列为每 90 分钟原单位的回归分量。",
            "分量绝对值小于 0.001 时标「数据说没用」。没有训练资料时标「未拟合」。",
            "",
            "### 球队层面（按数据档）",
        )
    )
    for tier in STAT_TIERS:
        lines.extend(("", f"#### {tier}", ""))
        receipt = weights["team"].get(tier)
        if receipt is None:
            count, coefficients = 0, {}
            lines.append("该数据档没有训练资料，分量未拟合。")
        else:
            if not isinstance(receipt, dict):
                raise ValueError("T178 报告球队拟合回执无效")
            count = _count(receipt.get("n_sides"))
            coefficients = _coefficients(receipt.get("standardized_coefficients"), TEAM_LABELS)
            intercept = _finite(receipt.get("intercept"))
            lines.append(f"训练球队侧数 {count}，截距 {intercept:.6f}。")
        lines.extend(("", "| 指标 | 学到的分量 |", "| --- | ---: |"))
        for key, label in TEAM_LABELS.items():
            number = _number(coefficients[key]) if count else "未拟合"
            lines.append(f"| {label}（`{key}`） | {number} |")
    lines.extend(
        (
            "",
            "### 球员层面（按进攻和防守）",
            "",
            f"训练球队侧数 {player_count}，进攻截距 {players['attack_intercept']:.6f}，"
            f"防守截距 {players['defense_intercept']:.6f}。",
            "",
            "| 指标 | 进攻分量 | 防守分量 | 备注 |",
            "| --- | ---: | ---: | --- |",
        )
    )
    for key, label in PLAYER_LABELS.items():
        offense = _number(attack[key]) if player_count else "未拟合"
        defense_value = _number(defense[key]) if player_count else "未拟合"
        note = ARITHMETIC_NOTE if key in ARITHMETIC_FIELDS else ""
        lines.append(f"| {label}（`{key}`） | {offense} | {defense_value} | {note} |")
    return "\n".join((*lines, ""))
