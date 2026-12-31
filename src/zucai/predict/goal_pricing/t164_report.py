"""Paired T164 evidence report. Price comparisons are read separately from team output."""

import argparse
import json
from collections import defaultdict
from dataclasses import fields
from datetime import timedelta
from math import fsum
from pathlib import Path

from zucai.predict.base import utc
from zucai.predict.goal_pricing.evaluation import BOOTSTRAP, BUCKETS, _paired, actual_buckets
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LevelParameters
from zucai.predict.goal_pricing.t150_report import absence_summary, render_absences
from zucai.predict.goal_pricing.t157_replay import MARKET_NAMES, _comparison, _measure
from zucai.predict.goal_pricing.t164_selection import FRESH_START, HOLDOUT_START, VARIANTS
from zucai.predict.goal_pricing.t182_report_data import RosterCoverage
from zucai.predict.goal_pricing.t182_report_data import data_prerequisites as data_prerequisites
from zucai.predict.goal_pricing.t182_report_data import summarize_selection as summarize_selection

COMPARATORS = ("t148-v1", "t157-b", "t164-base", "blind", "market")
MIN_FRESH = 300
BLOCK_NAMES = {"holdout": "留出", "fresh": "全新", "combined": "合计"}
GROUP_NAMES = {
    "with_lineup": "有赛前首发",
    "without_lineup": "无赛前首发",
    "league": "联赛",
    "nonleague": "欧战、杯赛、国家队等",
    "level_change": "升降级",
    "technical_leagues": "有技术数据的赛事",
    "other_leagues": "无技术数据的赛事",
}
LABELS = {"blind": "闭眼基线", "market": "竞彩赔率"}
PICK_POOLS = ("had", "crs")
PICK_REFERENCES = ("t148-v1", "market")
UNPAIRED_MATCHES = "球队回放与独立对照没有按相同比赛编号对齐"
MARKET_FIELDS = {
    "market",
    "odds",
    "price",
    "prices",
    "closing_odds",
    "market_reference",
    "sp",
    "ev",
}
ABLATIONS = {
    "window_goals_only": "技术近况",
    "team_without_fouls": "球队犯规",
    "team_without_offsides": "球队越位",
    "team_without_saves": "球队扑救",
    "team_without_goals_prevented": "球队扑救挽救进球",
}


def _read(path):
    rows = {}
    with path.open(encoding="utf-8") as stream:
        for text in stream:
            row = json.loads(text)
            key = row["match_id"]
            if key in rows:
                raise ValueError(f"T164 回放重复比赛：{key}")
            rows[key] = row
    return rows


def verify_team_output(value):
    if isinstance(value, dict):
        if any(str(key).lower() in MARKET_FIELDS for key in value):
            raise ValueError("球队预测文件包含市场字段")
        for item in value.values():
            verify_team_output(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            verify_team_output(item)


def _marks(row, references):
    verify_team_output(row)
    predictions = {name: value["probabilities"] for name, value in row["predictions"].items()}
    if predictions.keys() & references.keys() or not {"blind", "market"} >= references.keys():
        raise ValueError("对照资料包含球队模型字段")
    predictions.update(references)
    return {
        pool: {
            name: _measure(value[pool], pool, actual)
            for name, value in predictions.items()
            if value and value.get(pool) is not None
        }
        for pool, actual in actual_buckets(row).items()
    }


def _pick(probabilities, actual):
    """Share one hit equally among the choices tied for the highest probability."""
    best = max(probabilities.values())
    tied = [choice for choice, p in probabilities.items() if p == best]
    return (1 / len(tied) if actual in tied else 0.0), len(tied) > 1


def _pick_marks(row, references, selected):
    """Score a pool only where all three sources give it, so every line has the same games."""
    sources = {
        name: row["predictions"].get(name, {}).get("probabilities")
        for name in (selected, "t148-v1")
    }
    sources["market"] = references.get("market")
    return {
        pool: {name: _pick(p[pool], actual) for name, p in sources.items()}
        for pool, actual in actual_buckets(row).items()
        if pool in PICK_POOLS and all(p and p.get(pool) for p in sources.values())
    }


def _pick_table(games, selected, *, intervals):
    n = len(games)
    sources = {}
    for name in (selected, *PICK_REFERENCES):
        hits = fsum(marks[name][0] for _, marks in games)
        sources[name] = dict(
            hits=hits,
            accuracy=hits / n if n else None,
            ties=sum(marks[name][1] for _, marks in games),
        )
    differences = {
        name: _paired(
            [(week, {"model": marks[selected], "reference": marks[name]}) for week, marks in games],
            "reference",
            intervals=intervals,
        )
        for name in PICK_REFERENCES
    }
    return dict(n=n, sources=sources, differences=differences)


def _single_pick(rows, selected):
    """Display only: how often the most probable choice came true, on one set of games."""
    sizes = dict.fromkeys(BLOCK_NAMES, 0)
    games = {name: {pool: [] for pool in PICK_POOLS} for name in BLOCK_NAMES}
    for row, references in rows:
        kickoff = utc(row["kickoff_utc"])
        week = kickoff.date() - timedelta(days=kickoff.date().weekday())
        marks = _pick_marks(row, references, selected)
        for name in ("holdout" if kickoff < utc(FRESH_START) else "fresh", "combined"):
            sizes[name] += 1
            for pool, scores in marks.items():
                games[name][pool].append((week, scores))
    return {
        name: {
            pool: _pick_table(
                items, selected, intervals=name != "fresh" or sizes[name] >= MIN_FRESH
            )
            for pool, items in pools.items()
        }
        for name, pools in games.items()
    }


def _table(rows, selected, references, intervals):
    return {
        pool: {
            name: _comparison(
                [(week, scores.get(pool, {})) for _, week, scores in rows],
                selected,
                name,
                intervals=intervals,
            )
            for name in references
        }
        for pool in BUCKETS
    }


def _block(rows, selected, *, intervals=True):
    secondary = next(name for name in VARIANTS if name != selected)
    return dict(
        n=len(rows),
        comparisons=_table(rows, selected, (*COMPARATORS, secondary), intervals),
        secondary=_table(rows, secondary, COMPARATORS, intervals),
        parameter_only=_table(rows, "t164-base", ("t148-v1",), intervals),
        ablation=_table(rows, selected, ABLATIONS, intervals),
        intervals_requested=intervals,
    )


def _roster_coverage(rows, primary):
    counts = RosterCoverage()
    for row in rows:
        prediction = row["predictions"].get(primary, {})
        roster = prediction.get("t164_inputs", {}).get("personnel", {})
        for side in roster.values():
            counts.add(side or {})
    return counts.summary()


def summarize(predictions, references, *, primary):
    if primary not in VARIANTS:
        raise ValueError("T164 主候选无效")
    model_rows, comparison_rows = _read(predictions), _read(references)
    if model_rows.keys() != comparison_rows.keys():
        raise ValueError(UNPAIRED_MATCHES)
    blocks = {"holdout": [], "fresh": [], "combined": []}
    groups = {name: [] for name in GROUP_NAMES}
    leagues = defaultdict(list)
    technical = {row["league"] for row in model_rows.values() if row["technical"]}
    for key, row in model_rows.items():
        kickoff = utc(row["kickoff_utc"])
        if kickoff < utc(HOLDOUT_START):
            raise ValueError("评估输出含选参比赛")
        day = kickoff.date()
        week = day - timedelta(days=day.weekday())
        item = row, week, _marks(row, comparison_rows[key]["comparisons"])
        blocks["holdout" if kickoff < utc(FRESH_START) else "fresh"].append(item)
        blocks["combined"].append(item)
        groups["with_lineup" if row["lineup"] else "without_lineup"].append(item)
        groups[row["scope"]].append(item)
        if row["level_change"]:
            groups["level_change"].append(item)
        groups["technical_leagues" if row["league"] in technical else "other_leagues"].append(item)
        leagues[row["league"]].append(item)
    report = dict(
        selected=primary,
        absences=absence_summary(blocks, primary),
        bootstrap=dict(BOOTSTRAP),
        blocks={
            name: _block(rows, primary, intervals=name != "fresh" or len(rows) >= MIN_FRESH)
            for name, rows in blocks.items()
        },
        by_group={name: _block(rows, primary, intervals=False) for name, rows in groups.items()},
        by_league={
            name: _block(rows, primary, intervals=False) for name, rows in sorted(leagues.items())
        },
        single_pick=_single_pick(
            ((row, comparison_rows[key]["comparisons"]) for key, row in model_rows.items()),
            primary,
        ),
    )
    if coverage := _roster_coverage(model_rows.values(), primary):
        report["roster_coverage"] = coverage
    return report


def _number(value):
    return "—" if value is None else f"{value:.6f}"


def _paired_rows(section, left, lines):
    for pool, comparisons in section.items():
        for right, pair in comparisons.items():
            interval = pair["interval"]
            limits = (
                "—" if interval is None else f"[{_number(interval[0])}, {_number(interval[1])}]"
            )
            label = LABELS.get(right, ABLATIONS.get(right, right))
            lines.append(
                f"| {left} | {MARKET_NAMES[pool]} | {label} "
                f"| {pair['n']} | {_number(pair['left']['log_loss'])} "
                f"| {_number(pair['right']['log_loss'])} | {_number(pair['difference'])} "
                f"| {limits} |"
            )


def _pick_lines(report, selected):
    lines = [
        "",
        "## 每场只猜一个，猜中几成（只作展示，不参与选参）",
        "",
        "单选命中率只统计有赛果、三家都给出该玩法概率的比赛，三行用同一批。",
        "没有相应竞彩报价的比赛不进表，所以场数可能少于回放总场数。",
        "每场只取概率最高的一项，平局照算。若有几项并列最高，猜中时按并列项数平分这一场。",
        "最后两列用新模型的命中率减去该行的命中率，正数表示新模型猜中得多。差和区间都用百分点表示。",
        "",
        "| 范围 | 玩法 | 来源 | 场数 | 猜中 | 命中率 | 并列场数 | "
        "新模型减它（百分点） | 95% 区间 |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for block in BLOCK_NAMES:
        for pool in PICK_POOLS:
            result = report[block][pool]
            for name in (selected, *PICK_REFERENCES):
                row = result["sources"][name]
                pair = result["differences"].get(name, {})
                gap, interval = pair.get("difference"), pair.get("interval")
                cells = (
                    BLOCK_NAMES[block],
                    MARKET_NAMES[pool],
                    f"新模型 {selected}" if name == selected else LABELS.get(name, name),
                    f"{result['n']:,}",
                    f"{row['hits']:.2f}" if result["n"] else "—",
                    "—" if row["accuracy"] is None else f"{row['accuracy']:.1%}",
                    str(row["ties"]) if result["n"] else "—",
                    "—" if gap is None else f"{gap * 100:+.1f}",
                    "—"
                    if interval is None
                    else "[{:+.1f}, {:+.1f}]".format(*(100 * edge for edge in interval)),
                )
                lines.append("| " + " | ".join(cells) + " |")
    return lines


def _cell(value):
    return str(value).replace("|", r"\|").replace("\r", " ").replace("\n", " ")


def _requirements(manifest):
    lines = [
        "## 最终回放使用的数据",
        "",
        f"数据分支提交 `{manifest['data_commit']}`。",
        "",
        "| 前提 | 核对结果 | 证据 |",
        "| --- | --- | --- |",
    ]
    for item in manifest["data_prerequisites"].values():
        cells = " | ".join(_cell(item[key]) for key in ("label", "status", "evidence"))
        lines.append(f"| {cells} |")
    lines.append("")
    return lines


def _selection_data(selection, manifest, *, expected=False):
    comparison = (
        "猜首发的对照组训练只用开赛前名单。"
        if expected
        else "人数和按人算缺阵均参加训练只用开赛前名单的对照。"
    )
    edges = manifest.get("selection_edges", ())
    lines = [
        "",
        "## 各项数据在选参窗口的表现",
        "",
        f"选参窗口共 {selection['n']:,} 场。覆盖是该项在截点前有有效输入的比例。",
        "每列依次为「用」「不用」「用减不用」的同场 Log Loss 和配对场数，差为负表示用了更准。",
        "训练使用事后补到的伤停名单，学出的分量可能偏乐观。"
        f"{comparison}目标比赛只使用截点内的赛前名单。",
        "回放按周冻结截点，周截点之后到开球之前取得的名单不会进入该周预测。",
        "",
        "| 功能 | 覆盖 | 胜平负 | 比分 | 半全场 | 总进球 | 结论 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for item in selection["features"].values():
        fields = [_cell(item["label"]), f"{item['covered']:,} 场（{item['share']:.1%}）"]
        for pool in ("had", "crs", "hafu", "ttg"):
            pair = item["pools"][pool]
            line = " / ".join(_number(pair[key]) for key in ("use", "without", "difference"))
            fields.append(f"{line}（{pair['n']:,} 场）")
        status = item["conclusion"]
        if item["reason"]:
            status += f"（{_cell(item['reason'])}）"
        lines.append("| " + " | ".join([*fields, status]) + " |")
    if edges:
        lines.append("")
        for item in edges:
            lines.append(f"- `{item['parameter']}` 选中 {item['value']}，顶到候选边界。")
    if counts := selection.get("training_player_absence_counts"):
        lines.extend(
            (
                "",
                "### 训练猜首发读到的名单" if expected else "### 训练按人算缺阵读到的名单",
                "",
                "每折以实际读到球员名单的队次计数，包含已知零缺阵。",
                "",
                "| 训练截点（UTC） | 使用补录组 · 赛前采集 | 使用补录组 · 事后补录 "
                "| 仅赛前名单组 · 赛前采集 | 仅赛前名单组 · 事后补录 |",
                "| --- | ---: | ---: | ---: | ---: |",
            )
        )
        for fold in counts:
            use, captured_only = fold["use"], fold["captured_only"]
            lines.append(
                f"| {fold['cutoff_utc']} | {use['captured']:,} | {use['backfilled']:,} | "
                f"{captured_only['captured']:,} | {captured_only['backfilled']:,} |"
            )
    return [*lines, ""]


def _competition_coverage(audit):
    lines = [
        "",
        "## 赛事归类",
        "",
        f"直连且没有轮次资料的比赛共 {audit['direct_missing_rounds']:,} 场。",
        "",
        "| 库内赛事名 | 归类 | 场数 |",
        "| --- | --- | ---: |",
    ]
    for row in audit["competitions"]:
        lines.append(f"| {_cell(row['league'])} | {_cell(row['kind'])} | {row['matches']:,} |")
    for row in audit["unclassified"]:
        lines.append(f"| {_cell(row['league'])} | 未归类 | {row['matches']:,} |")
    return [*lines, ""]


def _roster_lines(coverage, scope):
    lines = ["", f"## 球员实力填补（{scope}）", "", "分母为该窗口内已知名单的球员人次。", ""]
    for scope, label in (("absence", "缺阵球员"), ("lineup", "首发球员")):
        row = coverage[scope]
        share = "待核" if row["share"] is None else f"{row['share']:.1%}"
        lines.append(f"- {label}填补 {row['imputed']:,} / {row['players']:,} 人次（{share}）。")
    return [*lines, ""]


def render(summary, manifest):
    primary = summary["selected"]
    blocks = summary["blocks"]
    comparable = blocks["combined"]["comparisons"]
    progress = manifest["data_background"]
    lines = [
        "# T164 模型完整版回放",
        "",
        manifest["status"],
        "",
        progress["coverage_text"],
        "",
        progress["delay_text"],
        "",
        "历史技术、球员和以前比赛的首发沿用 t148-v1 的可知时间。"
        "赛后七天内采到的取采集与公布时间的较晚值，补采或超过七天的按随后周一 12:00 UTC 计。"
        "当场官方首发和伤停使用实际观测，首发还须在开球前采到。"
        "当时实际发出的预测需查对应的冻结回执。",
        "",
        f"只用选参窗口挑出 `{primary}`。选定文件 SHA256 `{manifest['selection_sha256']}`。",
        (
            "`t164-base` 用完整球队指标计算应得进球，"
            f"并重新选长期实力的 {len(fields(LevelParameters))} 个参数。"
            "近况窗口与球员分量从两个完整版候选开始计入。"
            if manifest.get("metric_profile") == FULL_METRIC_PROFILE
            else "`t164-base` 沿用 t148-v1 的计算，只重新选长期实力的五个参数。"
        ),
        "月初还没有可用的球员分时，球员三项选参中输入相同的候选共用一次计算。",
        "四种玩法按同场配对。Log Loss 差为左侧减右侧，负数表示左侧损失更低。",
        "95% 区间以 UTC 周整块重抽样 2,000 次，种子 3301。",
        "",
    ]
    if summary.get("absences", {}).get("monthly"):
        lines.extend(render_absences(summary["absences"], manifest["data_commit"]))
    if evidence := manifest.get("audit", {}).get("target_evidence"):
        lines.extend(
            (
                "认比赛用的是最新的对照表，只决定截点前采到的哪份名单挂到哪场比赛上。"
                f"目标比赛中，对照采集时间晚于折截点的有 {evidence['after_cutoff']:,} 场，"
                f"新增按同赛事、同开球时间、同主客编号认出的有 {evidence['exact_fallback']:,} 场。",
                f"目标比赛中，靠读的时候临时认球队认出的有 {evidence.get('read_time', 0):,} 场。",
                "赛程用的是最新的开球时间；回放里『离下一场还有几天』可能含截点之后才改的开球时间，不带进赛果。"
                f"目标队次里读到下一场的有 {evidence['next_known']:,} 个，"
                f"读不到的有 {evidence['next_unknown']:,} 个。",
                "",
            )
        )
    if manifest.get("data_prerequisites"):
        lines[4:4] = _requirements(manifest)
    if selection := summary.get("selection_data"):
        config = summary.get("absences", {}).get("example", {}).get("configuration", {})
        lines.extend(
            _selection_data(
                selection, manifest, expected=config.get("personnel_mode") == "expected"
            )
        )
        if coverage := selection.get("roster_coverage"):
            lines.extend(_roster_lines(coverage, "选参"))
    if audit := manifest.get("competition_coverage"):
        lines.extend(_competition_coverage(audit))
    if coverage := summary.get("roster_coverage"):
        lines.extend(_roster_lines(coverage, "留出及全新"))
    for pool in MARKET_NAMES:
        pair = comparable[pool]["t148-v1"]
        difference = _number(pair["difference"])
        lines.append(f"- {MARKET_NAMES[pool]}同场 {pair['n']} 场，较 t148-v1 差 {difference}。")
    for name, section in blocks.items():
        lines.extend(("", f"## {BLOCK_NAMES[name]}（{section['n']} 场）", ""))
        if name == "fresh" and section["n"] < MIN_FRESH:
            lines.extend(("场次不够，只报点值。", ""))
        lines.extend(
            (
                "| 模型 | 玩法 | 对照 | 配对场数 | 模型 Log Loss | 对照 Log Loss | 差 | 95% 区间 |",
                "| --- | --- | --- | ---: | ---: | ---: | ---: | --- |",
            )
        )
        _paired_rows(section["comparisons"], primary, lines)
        secondary = next(key for key in VARIANTS if key != primary)
        _paired_rows(section["secondary"], secondary, lines)
        _paired_rows(section["parameter_only"], "t164-base", lines)
        _paired_rows(section["ablation"], primary, lines)
    if "single_pick" in summary:
        lines.extend(_pick_lines(summary["single_pick"], primary))
    lines.extend(
        (
            "",
            "## 分组",
            "",
            "| 分组 | 场数 | 胜平负 | 比分 | 总进球 | 半全场 |",
            "| --- | ---: | --- | --- | --- | --- |",
        )
    )
    for key, section in (*summary["by_group"].items(), *summary["by_league"].items()):
        details = [
            f"{_number(section['comparisons'][pool]['t148-v1']['difference'])} "
            f"（{section['comparisons'][pool]['t148-v1']['n']} 场）"
            for pool in MARKET_NAMES
        ]
        lines.append(f"| {GROUP_NAMES.get(key, key)} | {section['n']} | {' | '.join(details)} |")
    lines.extend(
        (
            "",
            "## 从冻结输入复核",
            "",
            f"- 数据提交 `{manifest['data_commit']}`。",
            f"- 数据库 SHA256 `{manifest['database_sha256']}`。",
            f"- 实际耗时 {manifest['elapsed_seconds']:.3f} 秒。",
            "- 按周拟合的分量、逐场产物和来源核验均在同一验收目录。",
            "",
        )
    )
    audit = manifest.get("audit", {})
    if audit:
        schedule = "通过" if audit["conditional_schedule_safe"] else "发现条件赛程进入输入"
        same = len(audit["team_ablation_reused_cutoffs_utc"])
        lines.extend(
            (
                f"抽取 {audit['checked']} 场，删除截点后证据后，有 "
                f"{len(audit['truncation_mismatches'])} 个候选逐场结果不一致。",
                f"改写当场及之后比分后，有 {len(audit['outcome_mismatches'])} 个候选输入变化。",
                f"按批准的可知时间核对，截止时仍不可用的记录共 {audit['used_after_cutoff']} 条。",
                f"构造赛程反例检查结果为「{schedule}」。",
                f"有 {same} 个周折的月初拟合尚无球队统计，而且模型只用进球窗口，"
                "或者该周截点还没有可用球队统计。这些周折四项消融沿用相同的预测。",
                "",
            )
        )
    for name, digest in manifest.get("artifacts_sha256", {}).items():
        lines.append(f"- `{name}` 的 SHA256 为 `{digest}`。")
    lines.append("")
    return "\n".join(lines)


def _finished_run(folder):
    """Read a finished run line by line. None of its files change."""
    references = {}
    with (folder / "references.jsonl").open(encoding="utf-8") as stream:
        for row in map(json.loads, stream):
            key = row["match_id"]
            if key in references:
                raise ValueError(UNPAIRED_MATCHES)
            references[key] = {"market": row["comparisons"].get("market")}
    with (folder / "predictions.jsonl").open(encoding="utf-8") as stream:
        for row in map(json.loads, stream):
            key = row["match_id"]
            if key not in references:
                raise ValueError(UNPAIRED_MATCHES)
            yield row, references.pop(key)
    if references:
        raise ValueError(UNPAIRED_MATCHES)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Single-pick table of a finished T164 replay")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    out = args.out.resolve()
    if out.is_relative_to(args.folder.resolve()):
        parser.error("--out 不能放在产物目录里")
    selected = json.loads((args.folder / "summary.json").read_bytes())["selected"]
    report = _single_pick(_finished_run(args.folder), selected)
    out.mkdir(parents=True)
    text = json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
    (out / "single_pick.json").write_text(text + "\n", encoding="utf-8", newline="\n")
    table = "\n".join(_pick_lines(report, selected)).strip() + "\n"
    (out / "single_pick.md").write_text(table, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
