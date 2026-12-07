"""Render additional §2.5 tables from a completed, immutable T164 replay."""

import argparse
import json
from collections import defaultdict
from datetime import timedelta
from hashlib import sha256
from pathlib import Path

from zucai.predict.base import utc
from zucai.predict.goal_pricing.evaluation import BUCKETS, actual_buckets
from zucai.predict.goal_pricing.same_level_form import competition_kind
from zucai.predict.goal_pricing.t157_replay import MARKET_NAMES, _comparison, _measure

MODELS = ("t164-a", "t164-b")
NONLEAGUE = {"uefa", "cup", "national"}
TEAM_TERMS = {
    "fouls": "犯规",
    "offsides": "越位",
    "saves": "扑救",
    "goals_prevented": "扑救挽救进球",
}
PLAYER_TERMS = {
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
    "goals_prevented": "门将扑救挽救进球",
}
PERSONNEL_TERMS = {
    "count_own_attack": "本队缺阵人数进攻项",
    "count_other_defense": "对手缺阵人数防守项",
    "weighted_own_attack": "本队加权缺阵进攻项",
    "weighted_other_defense": "对手加权缺阵防守项",
    "lineup_own_attack": "本队首发进攻差",
    "lineup_other_defense": "对手首发防守差",
}
COVERAGE_TERMS = dict(statistics="球队统计", events="事件", lineups="首发", players="球员")


def _verified_rows(root, filename, manifest):
    digest = sha256()
    with (root / filename).open("rb") as source:
        for line in source:
            digest.update(line)
            yield json.loads(line)
    if digest.hexdigest() != manifest["artifacts_sha256"][filename]:
        raise ValueError(f"冻结产物哈希不符 {filename}")


def _scores(row, selected):
    predictions = {
        name: row["predictions"][name]["probabilities"] for name in (selected, "t148-v1")
    }
    return {
        pool: {
            name: _measure(probabilities[pool], pool, outcome)
            for name, probabilities in predictions.items()
            if probabilities and probabilities.get(pool) is not None
        }
        for pool, outcome in actual_buckets(row).items()
    }


def _grouped(root, manifest, selected):
    lower, fresh, upper = map(
        utc, (manifest["holdout_start_utc"], manifest["fresh_start_utc"], manifest["as_of_utc"])
    )
    seen, cutoffs, technical_leagues = set(), set(), set()
    entries = []
    blocks = dict(holdout=0, fresh=0)
    for row in _verified_rows(root, "predictions.jsonl", manifest):
        match_id = row["match_id"]
        kickoff = utc(row["kickoff_utc"])
        if match_id in seen or not lower <= kickoff < upper:
            raise ValueError(f"逐场证据重复或超出留出与全新窗口 {match_id}")
        seen.add(match_id)
        cutoff = utc(row["cutoff_utc"])
        if cutoff >= kickoff:
            raise ValueError(f"逐场证据截点未早于开球 {match_id}")
        cutoffs.add(cutoff)
        blocks["holdout" if kickoff < fresh else "fresh"] += 1
        league = row["league"]
        kind = competition_kind(league)
        if (kind == "league") != (row["scope"] == "league"):
            raise ValueError(f"赛事分类和模型范围不一致 {match_id}")
        if kind == "league" and row["technical"]:
            technical_leagues.add(league)
        day = kickoff.date()
        week = day - timedelta(days=day.weekday())
        entries.append(
            (
                league,
                kind,
                bool(row["lineup"]),
                bool(row["level_change"]),
                week,
                _scores(row, selected),
            )
        )

    groups = {
        name: []
        for name in (
            "仅联赛",
            "仅欧战、国内杯赛、国家队",
            "欧战",
            "国内杯赛",
            "国家队",
            "其他赛事",
            "有赛前官方首发",
            "无赛前官方首发",
            "升降级球队",
            "有技术统计的联赛",
            "无技术统计的联赛",
        )
    }
    category_names = dict(
        league="仅联赛", uefa="欧战", cup="国内杯赛", national="国家队", other="其他赛事"
    )
    leagues = defaultdict(list)
    for league, kind, lineup, level_change, week, scores in entries:
        item = (week, scores)
        groups[category_names[kind]].append(item)
        leagues[league].append(item)
        if kind in NONLEAGUE:
            groups["仅欧战、国内杯赛、国家队"].append(item)
        if kind == "league":
            label = "有技术统计的联赛" if league in technical_leagues else "无技术统计的联赛"
            groups[label].append(item)
        groups["有赛前官方首发" if lineup else "无赛前官方首发"].append(item)
        if level_change:
            groups["升降级球队"].append(item)
    return blocks, groups, leagues, technical_leagues, cutoffs


def _number(value):
    return "—" if value is None else f"{value:.6f}"


def _metric(pair):
    if not pair["n"]:
        return "—（0 场）"
    interval = pair["interval"]
    limits = "" if interval is None else f" [{_number(interval[0])}, {_number(interval[1])}]"
    return f"{_number(pair['difference'])}{limits}（{pair['n']:,} 场）"


def _group_table(groups, selected):
    columns = " | ".join(MARKET_NAMES[pool] for pool in BUCKETS)
    lines = [f"| 范围 | 场数 | {columns} |", "| --- | ---: | --- | --- | --- | --- |"]
    for name, rows in groups:
        cells = [
            _metric(
                _comparison(
                    [(week, scores.get(pool, {})) for week, scores in rows],
                    selected,
                    "t148-v1",
                    intervals=True,
                )
            )
            for pool in BUCKETS
        ]
        label = name.replace("|", "\\|")
        lines.append(f"| {label} | {len(rows):,} | {' | '.join(cells)} |")
    return lines


def _latest_weights(root, manifest, cutoffs):
    final = {}
    seen = set()
    for row in _verified_rows(root, "coefficients.jsonl", manifest):
        name, cutoff = row["variant"], utc(row["cutoff_utc"])
        key = name, cutoff
        if name not in MODELS or cutoff not in cutoffs or key in seen:
            raise ValueError(f"回放分量的候选或截点异常 {name} {cutoff}")
        seen.add(key)
        previous = final.get(name)
        if previous is None or utc(previous["cutoff_utc"]) < cutoff:
            final[name] = row
    if seen != {(name, cutoff) for name in MODELS for cutoff in cutoffs}:
        raise ValueError("评估周的两套候选分量不全")
    a, b = (final[name] for name in MODELS)
    if a["cutoff_utc"] != b["cutoff_utc"] or a["team"] != b["team"]:
        raise ValueError("两套候选的最后截点或球队拟合分量不一致")
    return final


def _weights(root, manifest, cutoffs):
    final = _latest_weights(root, manifest, cutoffs)
    last = final[MODELS[0]]
    lines = [
        "## 最后一周的拟合分量",
        "",
        f"最后一个评估周截点为 `{last['cutoff_utc']}`，球队和球员月初拟合截点为 "
        f"`{last['monthly_cutoff_utc']}`。这些系数在不同量纲下训练，跨表只看各自对应的含义。",
        "",
        "### 球队应得进球",
        "",
        "| 资料来源层 | 拟合球队样本数 | 验证球队样本数 | 收缩强度 "
        "| 犯规 | 越位 | 扑救 | 扑救挽救进球 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name in ("xg", "api", "fd"):
        tier = last["team"].get(name, {})
        slopes = tier.get("standardized_coefficients", {})
        values = " | ".join(_number(slopes.get(field)) for field in TEAM_TERMS)
        lines.append(
            f"| {name} | {tier.get('n_sides', 0):,} | {tier.get('validation_n_sides', 0):,} "
            f"| {tier.get('ridge_alpha', '—')} | {values} |"
        )
    lines.extend(("", "### 球员每 90 分钟统计的进攻、防守分量", ""))
    for name in MODELS:
        terms = final[name]["players"]
        lines.append(f"- `{name}` 拟合使用 {terms['n_sides']:,} 个球队样本。")
    lines.extend(
        (
            "",
            "| 球员数据 | t164-a 进攻 | t164-a 防守 | t164-b 进攻 | t164-b 防守 |",
            "| --- | ---: | ---: | ---: | ---: |",
        )
    )
    for key, label in PLAYER_TERMS.items():
        values = " | ".join(
            _number(final[name]["players"][direction].get(key))
            if final[name]["players"]["n_sides"]
            else "—"
            for name in MODELS
            for direction in ("attack", "defense")
        )
        lines.append(f"| {label} | {values} |")
    lines.extend(
        (
            "",
            "### 伤停与首发进入候选模型的分量",
            "",
            "表中破折号表示该候选的选定方案未使用这项。",
            "",
            "| 项目 | t164-a 联赛 | t164-a 非联赛 | t164-b 联赛 | t164-b 非联赛 |",
            "| --- | ---: | ---: | ---: | ---: |",
        )
    )
    for key, label in PERSONNEL_TERMS.items():
        values = " | ".join(
            _number(final[name]["candidate"].get(scope, {}).get("personnel", {}).get(key))
            for name in MODELS
            for scope in ("league", "nonleague")
        )
        lines.append(f"| {label} | {values} |")
    return lines


def _coverage(manifest):
    progress = manifest["data_background"]["progress"]
    lines = [
        "## 固定归档的技术覆盖",
        "",
        f"技术进度统计时刻为 `{progress['observed_utc']}`。没有对应归档的场次包含接口不提供"
        "的情形。待采集项按比赛和端点计数，一场比赛可能对应多项。",
        "",
        "| 范围 | 资料 | 范围场数 | 有对应归档 | 无对应归档 |",
        "| --- | --- | ---: | ---: | ---: |",
    ]
    current = progress["current"]
    total = current["fixtures"]
    for endpoint, label in COVERAGE_TERMS.items():
        valid = current["collected"][endpoint]
        if not 0 <= valid <= total:
            raise ValueError(f"技术进度分母与覆盖数不符 {endpoint}")
        lines.append(f"| 本赛季 | {label} | {total:,} | {valid:,} | {total - valid:,} |")
    lines.extend(
        (
            "",
            f"进度清单记录本赛季仍待采集 {progress['current']['pending']:,} 项，"
            f"往年仍待采集 {progress['history']['pending']:,} 项。",
        )
    )
    return lines


def render(root):
    manifest = json.loads((root / "manifest.json").read_bytes())
    summary_bytes = (root / "summary.json").read_bytes()
    if sha256(summary_bytes).hexdigest() != manifest["artifacts_sha256"]["summary.json"]:
        raise ValueError("冻结产物哈希不符 summary.json")
    summary = json.loads(summary_bytes)
    selected = summary["selected"]
    if selected not in MODELS:
        raise ValueError("回放报告没有选定候选")
    blocks, groups, leagues, technical, cutoffs = _grouped(root, manifest, selected)
    if any(summary["blocks"][name]["n"] != count for name, count in blocks.items()):
        raise ValueError("补充分组的原始窗口场数和冻结报告不一致")
    if summary["blocks"]["combined"]["n"] != sum(blocks.values()):
        raise ValueError("补充分组的合计场数和冻结报告不一致")
    lines = [
        *_coverage(manifest),
        "",
        "## 按赛事类别复核",
        "",
        f"以下为 `{selected}` 较 `t148-v1` 的同场 Log Loss 差。方括号为 UTC 周整块"
        "重抽样 2,000 次所得的 95% 区间，种子 3301。只有一个配对周时展示点值。",
        "",
        f"留出从 `{manifest['holdout_start_utc']}` 起，"
        f"开球时间达到 `{manifest['fresh_start_utc']}` "
        f"归入全新窗口。截止于 `{manifest['as_of_utc']}`，该时刻的比赛不计入回放。",
        "",
        "技术统计分类仅用于联赛。若该联赛至少一个评估场次的同级别窗口有"
        "双方已核实的球队统计，就计入有技术统计的联赛。赛前官方首发按任一队有记录计。",
        "",
        f"按上述技术统计口径有 {len(technical):,} 个联赛。",
        "",
        *_group_table(groups.items(), selected),
        "",
        "### 逐赛事同场对照",
        "",
        *_group_table(sorted(leagues.items()), selected),
        "",
        *_weights(root, manifest, cutoffs),
        "",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay_directory", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = render(args.replay_directory)
    if len(output.encode()) + (args.replay_directory / "README.md").stat().st_size > 200_000:
        raise ValueError("正文加补充表超过 200 KB")
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(output)


if __name__ == "__main__":
    main()
