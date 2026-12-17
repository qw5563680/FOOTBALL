"""Produce T170's paired comparison and coverage evidence from frozen replay rows."""

from collections import Counter, defaultdict
from datetime import timedelta

from zucai.predict.base import utc
from zucai.predict.goal_pricing.evaluation import BOOTSTRAP, BUCKETS, actual_buckets
from zucai.predict.goal_pricing.t157_replay import MARKET_NAMES, _comparison, _measure
from zucai.predict.goal_pricing.t164_report import MIN_FRESH, verify_team_output
from zucai.predict.goal_pricing.t164_selection import FRESH_START, HOLDOUT_START

REFERENCES = ("t164", "t148-v1", "blind", "market", "a", "b", "ab", "delayed")
_LABELS = {
    "t164": "本批重算的 t164",
    "blind": "闭眼基线",
    "market": "竞彩赔率",
    "a": "只降一档",
    "b": "只用实力差",
    "ab": "降档和实力差",
    "delayed": "补采延迟至第八天",
}


def _scores(row, references):
    verify_team_output(row)
    if set(references) - {"blind", "market"}:
        raise ValueError("T170 独立对照含球队模型字段")
    forecasts = {name: record["probabilities"] for name, record in row["predictions"].items()}
    forecasts.update(references)
    return {
        pool: {
            name: _measure(values[pool], pool, actual)
            for name, values in forecasts.items()
            if values is not None and values.get(pool) is not None
        }
        for pool, actual in actual_buckets(row).items()
    }


def _comparisons(records, references, *, left="selected", intervals=True):
    return {
        name: {
            pool: _comparison(
                [(week, scores.get(pool, {})) for week, scores in records],
                left,
                right,
                intervals=intervals,
            )
            for pool in BUCKETS
        }
        for name, right in references.items()
    }


def summarize(rows, references):
    blocks = {key: [] for key in ("holdout", "fresh", "combined")}
    groups = {key: [] for key in ("change_last_120_days", "covered", "uncovered")}
    leagues = defaultdict(list)
    ids = set()
    for row in rows:
        match_id = row["match_id"]
        kickoff = utc(row["kickoff_utc"])
        if match_id in ids or kickoff < utc(HOLDOUT_START) or match_id not in references:
            raise ValueError("T170 回放比赛重复、缺少对照记录或超出留出窗")
        ids.add(match_id)
        day = kickoff.date()
        item = (day - timedelta(days=day.weekday()), _scores(row, references[match_id]))
        blocks["fresh" if kickoff >= utc(FRESH_START) else "holdout"].append(item)
        blocks["combined"].append(item)
        leagues[row["league"]].append(item)
        group = row["group"]
        groups["uncovered" if group["uncovered_reasons"] else "covered"].append(item)
        if group["recent_turnover"]:
            groups["change_last_120_days"].append(item)
        for reason in set(group["uncovered_reasons"]):
            groups.setdefault("uncovered:" + reason, []).append(item)
    if ids != references.keys():
        raise ValueError("T170 对照与球队模型的比赛集合不一致")

    def block(items, intervals):
        return {
            "n": len(items),
            "point_only": not intervals,
            "comparisons": _comparisons(
                items, dict(zip(REFERENCES, REFERENCES, strict=True)), intervals=intervals
            ),
            "a_b_effects": {
                left: _comparisons(items, {"t164": "t164"}, left=left, intervals=intervals)["t164"]
                for left in ("a", "b", "ab")
            },
        }

    def subgroup(items):
        return {"n": len(items), "comparison": _comparisons(items, {"t164": "t164"})["t164"]}

    return {
        "bootstrap": dict(BOOTSTRAP),
        "blocks": {
            key: block(items, key != "fresh" or len(items) >= MIN_FRESH)
            for key, items in blocks.items()
        },
        "groups": {key: subgroup(items) for key, items in groups.items()},
        "leagues": {key: subgroup(items) for key, items in sorted(leagues.items())},
    }


def _display(value):
    return "—" if value is None else f"{value:.6f}"


def _interval(pair):
    interval = pair["interval"]
    return "—" if interval is None else f"[{_display(interval[0])}, {_display(interval[1])}]"


def _results_table(comparisons):
    output = [
        "| 模型 | 对照 | 玩法 | 同场数 | 模型损失 | 对照损失 | 损失差 | 95% 区间 |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for model, reference, values in comparisons:
        for pool, pair in values.items():
            output.append(
                f"| {model} | {reference} | {MARKET_NAMES[pool]} | {pair['n']:,} "
                f"| {_display(pair['left']['log_loss'])} | {_display(pair['right']['log_loss'])} "
                f"| {_display(pair['difference'])} | {_interval(pair)} |"
            )
    return output


def render(summary, selection, manifest):
    coverage = manifest["coverage"]
    inventory = coverage["people"]
    selected = selection["selected"]
    selecting = selection["coverage"]
    groups = {
        "change_last_120_days": "最近 120 天有变动日的球队",
        "covered": "两队都有人事记录",
        "uncovered": "至少一队没有人事记录",
        "uncovered:unapproved": "占位球队或没有批准绑定",
        "uncovered:out_of_scope": "该季有比赛，近期不在 T141 采集范围",
        "uncovered:no_transfers": "国家队等没有俱乐部转会",
        "uncovered:not_collected": "在采集范围内但没有成功采集记录",
    }
    start = [
        "# T170 主力进出回放",
        "",
        manifest["status"],
        "",
        f"固定归档有 {manifest['archived_transfer_rows']:,} 条接口转会，"
        f"截至回放截止读取 {inventory['transfer_rows']:,} 条，成功取页的接口球队 "
        f"{inventory['captured_provider_teams']:,} 支。回放比赛里的球队中，有人事记录 "
        f"{coverage['covered_teams']:,} 支，没有记录 {coverage['uncovered_teams']:,} 支。"
        "本次只看接口转会，接口没有的转会看不到。",
        "",
        "回填转会按转会日次日 00:00 UTC 可知。其他转会按采集时间和次日零点取较晚值。"
        "截点当天及以后发生的转会不进计算。",
        "",
        "历史转会是后来补采的。回放里的次日可知没有计入每七天刷新一次的延迟，"
        "也可能看到后来撤销或改日期后的版本。首批采集后才覆盖到的球队也可能按次日获得旧记录。"
        "选参、留出和全新开头都可能因此偏乐观，全新窗口仍需正式切换后的每周对照。"
        "球队归属使用固定的 2026 年 11–12 月批准表，历史截点早于这些批准；"
        "选参时的可用球队也取决于后来的升降级和采集范围，掉出范围的球队计为没有人员表。",
        "",
        f"沿用 `{selection['t164_trial']['variant']}` 的原配置，选参后选定 `{selected['mode']}`。"
        "降一档只改长期实力模型里的训练权重，变动前的比赛仍在同级别近况窗口照常计入。"
        "长期实力和其他输入一起改变预期进球，以下以主客平均绝对对数进球率分量占比描述，"
        "可抵消的分量没有相加成为概率。",
        "",
        f"本次对照的长期实力平均占比约为 {coverage['baseline_strength_share']:.1%}。"
        f"选参 {selection['matches']:,} 场中有转会量 {selecting['matches_with_transfers']:,} 场，"
        f"有球员出场资料 {selecting['matches_with_player_data']:,} 场。",
        "",
    ]
    if selection["indistinguishable"]:
        start.extend(
            ("选参数据不够，比不出来。各用法的损失差均小于 0.0005，按既定顺序选不用。", "")
        )
    for name, block in summary["blocks"].items():
        label = {"holdout": "留出", "fresh": "全新", "combined": "合计"}[name]
        start.extend((f"## {label}（{block['n']:,} 场）", ""))
        if block["point_only"]:
            start.extend(("场次不够，只报点值。", ""))
        values = [
            ("选定模型", _LABELS.get(key, key), rows)
            for key, rows in block["comparisons"].items()
            if key != "delayed"
        ]
        values.extend(
            (_LABELS[key], "本批重算的 t164", rows) for key, rows in block["a_b_effects"].items()
        )
        start.extend(_results_table(values))
        sensitivity = [
            (pool, -pair["difference"] if pair["difference"] is not None else None, pair["n"])
            for pool, pair in block["comparisons"]["delayed"].items()
        ]
        start.extend(
            (
                "",
                "补采延迟到第八天的损失差（延迟减选定） "
                + "，".join(
                    f"{MARKET_NAMES[pool]} {_display(difference)}（{n:,} 场）"
                    for pool, difference, n in sensitivity
                ),
                "",
            )
        )
    start.extend(
        (
            "## 覆盖分组和各联赛",
            "",
            "| 分组 | 场数 | 胜平负 | 比分 | 总进球 | 半全场 |",
            "| --- | ---: | --- | --- | --- | --- |",
        )
    )
    for key, block in (*summary["groups"].items(), *summary["leagues"].items()):
        columns = [
            f"{_display(pair['difference'])}（{pair['n']:,} 场） {_interval(pair)}"
            for pair in block["comparison"].values()
        ]
        start.append(f"| {groups.get(key, key)} | {block['n']:,} | {' | '.join(columns)} |")
    start.extend(("", "## 降档与复核", ""))
    for threshold, stat in coverage["threshold_coverage"].items():
        share = f"（{stat['changed'] / stat['teams']:.1%}）" if stat["teams"] else ""
        start.append(
            f"- 门槛 {threshold} 的历史拟合截点中，出现变动日的球队为 "
            f"{stat['changed']:,} / {stat['teams']:,} 个球队周{share}。"
        )
    discounted = coverage["discounted_training_matches_by_fold"]
    histogram = Counter(discounted)
    audit = manifest["audit"]
    approval = manifest["approval_source"]
    approval_label = "随数据提交归档" if approval["origin"] == "feed_snapshot" else "单独固定"
    start.extend(
        (
            f"- 选定模式每周训练里实际降档的场次数分布为 `{dict(sorted(histogram.items()))}`。"
            f"共计 {sum(discounted):,} 个比赛周，同场比赛可以出现在不同周的训练里。",
            f"- 抽查 {len(audit['sample']):,} 场，裁掉后到数据重算有 "
            f"{len(audit['truncation_mismatches'])} 场不同。改写比分后有 "
            f"{len(audit['outcome_mismatches'])} 场输入变化。"
            f"回放检测到截点后可知的记录 {audit['used_after_cutoff']} 条。",
            f"- 数据提交 `{manifest['data_commit']}`。"
            f"人员清单 SHA256 `{manifest['people_manifest_sha256']}`。",
            f"- 归属批准表{approval_label}，文件 `{approval['file']}`，"
            f"SHA256 `{approval['sha256']}`。",
            f"- 封存选定配置 SHA256 `{manifest['selection_sha256']}` 后才读取留出结果。",
            f"- 回放实耗 {manifest['elapsed_seconds']:.3f} 秒。"
            "95% 区间按 UTC 周整块重抽样 2,000 次。",
            "",
        )
    )
    return "\n".join(start)
