"""Daily and review views of archived facts, with explicit observation times."""

import re
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
from statistics import fmean

from zucai.digest_context import (
    catalog_gaps,
    kickoff_day,
    latest_catalog_rows,
    missing_jc_batch,
    observed_result,
    prediction_window,
    settled_since,
    week_start,
)
from zucai.digest_display import (
    BEIJING,
    _formal_by,
    _instant,
    _link,
    _match,
    _number,
    _probabilities,
    _text,
)
from zucai.digest_odds import batch_odds_lines, collection_lines, odds_time, same_collection_attempt
from zucai.formal_model import GOAL_PRICING, frozen_formal_model
from zucai.market_blend import MODEL_NAME as BLEND_MODEL_NAME
from zucai.predict.derive import ttg
from zucai.predict.hafu_share import HAFU_LABELS, HAFU_SELECTIONS, HAFU_TIER_LABELS
from zucai.prediction_disclosure import prior_footnote, prior_label
from zucai.scoreboard.render import MARKET_SCORE_ANCHOR, MARKET_SCORE_LABELS, MARKET_SCORE_TITLE
from zucai.scoreboard.render import number as scoreboard_number
from zucai.scoreboard.score import (
    enrich_prior_disclosures,
    formal_group,
    formal_period_label,
    has_goal_periods,
)
from zucai.upset import cell as upset_cell
from zucai.upset_review import table as upset_review_table

SKIP_REASONS = {
    "match_status_not_selling": "比赛状态非 Selling",
    "sell_status_not_1": "销售状态非 1",
    "paused_listing": "采集时暂停销售，本次没有报价",
    "no_fixed_odds": "未提供固定奖金玩法",
    "no_selling_fixed_pool": "没有在售的固定奖金玩法",
    "no_valid_fixed_quotes": "没有有效的固定奖金报价",
}

FUSION_UNAVAILABLE = "未生成（融合实验尚未上线）"
JC_BACKUP_LABEL = "赛程来自 500 网（备用）"
JC_RECONCILED_FIELDS = {
    "home": "主队",
    "away": "客队",
    "league": "赛事",
    "kickoff_utc": "开球（北京时间）",
    "jc_num": "竞彩编号",
    "sales_date": "销售日",
    "sale_status": "销售状态",
    "sell_status": "销售状态",
    "status": "比赛状态",
}


def _skip_label(evidence):
    if evidence.get("matchStatus") == "Selling" and evidence.get("sellStatus") == "2":
        return SKIP_REASONS["paused_listing"]
    reason = evidence["reason"]
    return SKIP_REASONS.get(reason, _text(reason))


def _market_of(row):
    """T71 market reference of a prediction row (predicted rows carry it in ``market``,
    excluded rows in ``market_reference`` so the digest can still show the market)."""
    if row.get("status") == "predicted":
        return row.get("market")
    return row.get("market_reference")


def _market_triple(market):
    values = (market or {}).get("probabilities") or {}
    return " / ".join(_number(values.get(key), 2, percent=True) for key in "hda")


def _market_cell(row):
    market = _market_of(row)
    if market:
        return _market_triple(market)
    reason = row.get("market_missing_reason")
    return f"市场参考未生成（{_text(reason)}）" if reason else "市场参考未生成"


def _fusion_cell(row):
    blend = row.get("experimental_blend") or {}
    if blend.get("model_name") != BLEND_MODEL_NAME:
        return FUSION_UNAVAILABLE, None
    if blend.get("status") != "generated" or row.get("status") != "predicted":
        return f"未生成（{_text(blend.get('reason'))}）", None
    model, fusion = row["model_probabilities"], blend["probabilities"]
    original, combined = max("hda", key=model.__getitem__), max("hda", key=fusion.__getitem__)
    text = _market_triple(blend)
    weight = blend.get("market_weight")
    market = (_market_of(row) or {}).get("probabilities")
    if type(weight) in (int, float) and weight == 1 and fusion == market:
        text += "（当前权重 1.00，等于市场参考）"
    changed = original != combined
    if changed:
        names = {"h": "主胜", "d": "平", "a": "客胜"}
        text += f"（首选变化 {names[original]} → {names[combined]}）"
    return text, changed


def _market_gap_line(rows, *, model_label="球队模型"):
    """Identify the match, direction and size of the largest model-vs-market gap."""
    gaps = []
    for row in sorted(rows, key=_order):
        model = row.get("model_probabilities") or {}
        market = (_market_of(row) or {}).get("probabilities") or {}
        if not model or not market:
            continue
        for key, label in (("h", "主胜"), ("d", "平局"), ("a", "客胜")):
            gaps.append((abs(model[key] - market[key]), label, model[key] - market[key], row))
    if not gaps:
        return []
    difference, label, signed, row = max(gaps, key=lambda gap: gap[0])
    side = model_label if signed > 0 else "市场参考"
    match = f"{_text(row['jc_num'])} {_match(row)}" if row.get("jc_num") else _match(row)
    return [
        f"{model_label}与市场参考差距最大的方向：{match}，{label}，"
        f"{side}高 {difference * 100:.1f} 个百分点。",
        "",
    ]


def market_status_section(rows=None):
    """Per-day status of every market-information item from the T71 现状 table.

    ``rows`` is the prediction records of the day; the two 竞彩 rows are written
    from whether any record really carries a collected 胜平负 quote (no quotes
    collected that day → 当日未采集), the rest are static.
    """
    collected = any(row.get("market") or row.get("market_reference") for row in (rows or []))
    jc_status = "已真实接通" if collected else "当日未采集"
    table = [
        ("竞彩胜平负赔率", jc_status),
        ("竞彩让球胜平负、比分等玩法赔率", jc_status),
        ("多家公司收盘胜平负（Avg / Max / PS / B365）", "已真实接通（收盘价，仅赛后对照）"),
        ("初盘", "来源未提供"),
        ("开售到开赛之间的连续走势", "部分（每日数次采集快照）"),
        ("亚洲让球、大小球的公司赔率", "尚未实现"),
        ("必发（成交价、成交量、盘口深度）", "权限未核实"),
        ("凯利指数", "可计算（本单不做）"),
    ]
    lines = ["## 市场信息状态", "", "| 信息 | 当日状态 |", "| --- | --- |"]
    lines.extend(f"| {info} | {status} |" for info, status in table)
    return [*lines, ""]


def _order(row):
    # The weekday is a display sort hint only, never evidence of catalog completeness.
    day = row.get("business_date")
    number = row.get("jc_num") or "~"
    if not day and row.get("kickoff_utc"):
        local = _instant(row["kickoff_utc"]).astimezone(BEIJING).date()
        weekday = next(
            (i for i, name in enumerate("一二三四五六日") if number.startswith("周" + name)),
            local.weekday(),
        )
        day = (local - timedelta(days=(local.weekday() - weekday) % 7)).isoformat()
    return (
        day or "",
        number,
        row["match_id"],
    )


def _local(value):
    return (
        _instant(value).astimezone(BEIJING).strftime("%Y-%m-%d %H:%M:%S")
        if value
        else "未知（旧归档未记录成功时刻）"
    )


def jc_sales_day_section(
    catalog,
    skipped,
    latest,
    exclusions,
    today,
    *,
    window,
    backup_replacement_reasons=None,
    goal_pricing=False,
):
    """The archived sales-day list sets the denominator, even after kickoff."""
    lines = [f"## 竞彩销售日 {today}（北京时间）", ""]
    rows = sorted(
        latest_catalog_rows([r for r in catalog or [] if r["business_date"] == today.isoformat()]),
        key=_order,
    )
    if not rows:
        return lines + ["截点前没有当天的竞彩目录记录，无法核对场数与预测覆盖。", ""]

    predicted = {
        row["match_id"]: forecast
        for row in rows
        if (forecast := latest.get(row["match_id"]))
        and (
            kickoff_day(row) is None
            or _instant(forecast["published_utc"]) < _instant(row["kickoff_utc"])
        )
    }
    gaps = catalog_gaps(rows, skipped, predicted, {}, exclusions=exclusions)
    by_number = {r["jc_num"]: r for r in gaps}
    if any(row.get("jc_backup") or row.get("jc_backup_gap") for row in rows):
        lines.append("名单含 500 网备用赛程，以下仅按截点前已知名单核对。")
    lines += [f"应有 {len(rows)} 场、已预测 {len(rows) - len(gaps)} 场、缺 {len(gaps)} 场。"]
    if gaps:
        lines += ["缺失编号：" + "、".join(map(_text, sorted(by_number))) + "。"]
    model_heading = "进球定价（实验）" if goal_pricing else "球队模型"
    lines += [
        "",
        f"| 竞彩编号 | 北京开球 | 对阵 | {model_heading}（主胜 / 平 / 客胜） | "
        "预测生成（北京时间） | 状态 | 爆冷 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        kickoff = _local(row["kickoff_utc"]) if kickoff_day(row) else "未记录"
        if gap := by_number.get(row["jc_num"]):
            reasons = []
            if (day := kickoff_day(row)) and missing_jc_batch(
                window, day.isoformat(), row["match_id"]
            ):
                reasons.append("该场尚无覆盖它的冻结预测批次")
            if skip := gap["skip_evidence"]:
                captured = _local(skip["captured_utc"])
                reasons.append(f"同步时跳过：{_skip_label(skip)}（{captured}）")
            if frozen := gap["frozen_exclusion"]:
                reasons.append(
                    f"冻结批次 {_text(frozen['batch_id'])}：{_text(frozen['reason'])}"
                    f"（截点 {_local(frozen['as_of_utc'])}）"
                )
            if row.get("jc_backup_gap"):
                reasons.append(f"500 网备用赛程：{_text(row['jc_backup_gap']['reason'])}")
            if replaced := (backup_replacement_reasons or {}).get(row["match_id"]):
                reasons.append(replaced)
            if not reasons:
                reasons.append("原因未查明（无同期跳过或冻结原因记录）")
            if kickoff == "未记录":
                reasons.append("目录未记录有效开球时间")
            probability, generated = "—", "—"
            status = "未预测：" + "；".join(reasons)
            if not goal_pricing:
                status += "；球队＋市场（实验）未生成（球队模型未生成）"
            upset = upset_cell({})
        else:
            prediction = predicted[row["match_id"]]
            timestamp = prediction["generated_utc"]
            probability, generated = _probabilities(prediction), _local(timestamp)
            status = "可用" if prediction.get("p2_ready") is True else "实验"
            status += _formal_by(prediction)
            if note := prior_label(prediction):
                status += f"；{_text(note)}"
            upset = upset_cell(prediction)
        if (predicted.get(row["match_id"]) or {}).get("jc_sale_status") == "not_yet_on_sale":
            status += "；竞彩未开售"
        if row.get("jc_backup"):
            status += f"；{JC_BACKUP_LABEL}"
        elif (predicted.get(row["match_id"]) or {}).get("jc_backup"):
            status += f"；冻结预测所用{JC_BACKUP_LABEL}"
        lines.append(
            f"| {_text(row['jc_num'])} | {kickoff} | {_match(row)} | "
            f"{probability} | {generated} | {status} | {upset} |"
        )
    return lines + [""]


def strength_lines(rows, *, goal_pricing=False):
    """Attack/defence indices and expected goals frozen with each forecast, if present."""
    shown = [
        row
        for row in rows
        if row.get("status") == "predicted" and isinstance(row.get("team_strengths"), dict)
    ]
    if not shown:
        return []
    lines = [
        "#### 进攻 / 防守强度" if goal_pricing else "#### 进攻 / 防守强度（球队模型）",
        "",
        "| 联赛 / 对阵 | 主队 进攻 / 防守 | 客队 进攻 / 防守 | 预期进球（主 : 客） |",
        "| --- | --- | --- | --- |",
    ]
    for row in sorted(shown, key=_order):
        values = row["team_strengths"]
        cells = []
        for side in ("home", "away"):
            cell = " / ".join(
                _number(values.get(f"{side}_{kind}_index"), 0) for kind in ("attack", "defence")
            )
            if values.get(f"{side}_default_strength"):
                cell += "（默认实力）"
            cells.append(cell)
        lines.append(
            f"| {_text(row.get('league'))} / {_match(row)} | {cells[0]} | {cells[1]} | "
            f"{values['home_expected_goals']:.2f} : {values['away_expected_goals']:.2f} |"
        )
    return [
        *lines,
        "",
        "读法：100 是该模型里所有球队的平均水平；进攻越高越能进球，防守越高越不容易丢球。"
        "预期进球是这场比赛两队各自的平均进球数。这些数就是上表胜平负概率背后的参数，不是另一个模型。",
        "",
    ]


def formal_fallback_lines(run):
    if not run or not (reason := run.get("formal_fallback_reason")):
        return []
    messages = {
        "technical_data_empty": "技术统计归档没有可用记录",
        "technical_data_invalid": "技术统计归档校验失败",
        "technical_restore_timeout": "技术统计还原超时",
        "technical_restore_failed": "技术统计未取回",
        "technical_training_empty": "没有可用于训练的技术统计",
        "goal_pricing_version_unavailable": "指定的新模型版本未生成",
        "goal_pricing_memory": "内存超过上限",
        "goal_pricing_timeout": "计算超时",
        "goal_pricing_deadline": "计算期间比赛已开球",
        "goal_pricing_failed": "计算失败",
        "goal_pricing_parameters_missing": "新版本参数文件缺失",
        "goal_pricing_parameters_invalid": "新版本参数文件校验失败",
        "goal_pricing_transfers_missing": "转会名单没有还原",
    }
    label = f"{messages[reason]}，`{reason}`" if reason in messages else "计算失败"
    if previous := run.get("previous_model_version"):
        if (
            run.get("formal_model") == "goal-pricing"
            and run.get("formal_model_version") == previous
        ):
            return [f"新模型本班未生成（{label}），由上一任 {previous} 顶班。", ""]
        previous_reason = run.get("formal_previous_fallback_reason")
        if reason.startswith("technical_") and not previous_reason:
            return [
                f"新模型和上一任 {previous} 都需要技术统计（{label}），由 dixon-coles 顶班。",
                "",
            ]
        if previous_reason in messages:
            previous_reason = f"{messages[previous_reason]}，`{previous_reason}`"
        return [
            f"新模型本班未生成（{label}）；上一任 {previous} 同样未生成"
            f"（{previous_reason or '计算失败'}），由 dixon-coles 顶班。",
            "",
        ]
    return [f"本班新模型没算出来（{label}），正式预测由旧模型出。", ""]


def prediction_source_lines(run, *, include_candidates=True):
    snapshot = run.get("feed_snapshot")
    lines = []
    if run.get("sporttery_publish_status") == "failure":
        lines.append("本批预测前竞彩数据发布失败，本次采集结果未确认发布；预测使用已发布快照。")
    elif run.get("sporttery_stale"):
        lines.append("本批预测已标记竞彩数据未确认更新，不能视为本次最新采集数据。")
    if snapshot:
        lines.append(
            f"预测所用数据：提交 {_text(snapshot.get('commit'))}；"
            f"归档 run {_text(snapshot.get('run_id'))}；"
            f"归档时间 {_local(snapshot.get('created_utc'))}（北京时间，不代表竞彩采集时间）。"
        )
        lines.append(
            f"该预测快照的竞彩接口最近成功检查：{_local(snapshot.get('schedule_updated_utc'))}；"
            f"赛果更新至：{_local(snapshot.get('results_updated_utc'))}（北京时间）。"
        )
    elif run.get("sporttery_stale"):
        lines.append(
            "旧冻结未记录数据提交与竞彩更新时间；"
            f"输入清单 SHA256：{_text(run.get('feed_manifest_sha256'))}。"
        )
    if include_candidates and (status := run.get("source_version_status")):
        label = {"complete": "成功", "partial": "部分失败", "failed": "失败"}[status["status"]]
        lines.append(
            f"新来源候选：{label}；阶段 {_text(status['stage'])}；"
            f"记录时间 {_local(status['recorded_utc'])}（北京时间）。"
        )
        if status["reason"]:
            lines.append(
                f"候选失败原因：`{status['reason']}`；"
                f"异常类别 {_text(status['error_type'])}；"
                f"受影响联赛：{'、'.join(status['failed_leagues'])}。"
            )
        lines.append(
            "候选附件已冻结；训练失败的联赛保留排除行。"
            if status["artifacts_frozen"]
            else "本次未冻结新来源候选附件，缺少对应的候选预测；已冻结主版本保持原样。"
        )
    return lines + ([""] if lines else [])


def _known_unstarted_lines(
    day, now, repository, catalog, sfc_issues, *, shown_ids=(), scope_ids=None
):
    def upcoming(row):
        return (
            (scope_ids is None or row.get("match_id") in scope_ids)
            and not row.get("source_ended")
            and row.get("kickoff_basis") != "placeholder"
            and kickoff_day(row) is not None
            and kickoff_day(row).isoformat() == day
            and _instant(row["kickoff_utc"]) > now
        )

    lines = []
    jc_ids = {
        row["match_id"]
        for row in catalog or []
        if row.get("captured_utc")
        and _instant(row["captured_utc"]) <= now
        and row["match_id"] not in shown_ids
        and upcoming(row)
    }
    if jc_ids:
        lines.append(f"竞彩目录有 {len(jc_ids)} 场未开球比赛，但本批未提供对应竞彩预测。")
    for path, issue in sfc_issues or []:
        if not issue.get("observed_utc") or _instant(issue["observed_utc"]) > now:
            continue
        rows = [
            row
            for row in issue["snapshot"]
            if row.get("match_id") not in shown_ids and upcoming(row)
        ]
        if not rows:
            continue
        lines.append(
            f"胜负彩 {_text(issue['issue_no'])} 期有 {len(rows)} 场未开球比赛未在本表展示"
            f"（来源：{_link(path, repository)}）。"
            "最新映射与胜负彩专用冻结预测见下方 14 场胜负彩。"
        )
    return lines + ([""] if lines else [])


def _top_scores(row):
    return (
        "；".join(
            f"{_text(s['score'])} {_number(s['probability'], 2, percent=True)}"
            for s in row.get("top_scores", [])[:5]
        )
        or "未提供"
    )


def _score_direction_lines(rows):
    different = []
    for row in sorted(rows, key=_order):
        scores = row.get("top_scores") or []
        probabilities = row.get("model_probabilities") or {}
        if (
            row.get("status") != "predicted"
            or not scores
            or any(probabilities.get(key) is None for key in "hda")
        ):
            continue
        score = re.fullmatch(r"(\d+):(\d+)", str(scores[0].get("score", "")))
        if not score:
            continue
        home, away = map(int, score.groups())
        direction = "d" if home == away else "h" if home > away else "a"
        if max("hda", key=probabilities.__getitem__) != direction:
            different.append(_text(row["jc_num"]) if row.get("jc_num") else _match(row))
    if not different:
        return []
    return [
        "读法：胜平负看好的方向和比分第一名可以不一样，不是算错。"
        "胜平负是把同一方向的所有比分加在一起；单个比分各自只有一成上下，"
        f"所以平局比分常排第一。本表这样的有 {len(different)} 场：{'、'.join(different)}。",
        "",
    ]


def _half_full(row):
    half = row.get("half_full_time")
    if not half or half.get("status") != "experimental":
        return "—"
    probs = " ".join(
        f"{HAFU_LABELS[key]} {_number(half['probabilities'][key], 2, percent=True)}"
        for key in HAFU_SELECTIONS
    )
    tier = HAFU_TIER_LABELS.get(half["share_tier"], half["share_tier"])
    return f"{probs}；占比 {half['share']:.4f}（{tier}，{half['share_ht_matches']} 场）"


def _goal_table(rows, batch, frozen_rows, checked_at, marked=()):
    lines = [
        "| 竞彩编号 | 北京开球 | 联赛 / 对阵 | "
        f"进球定价（实验，{_text(batch['formal_model_version'])}）"
        " 胜 / 平 / 负 | 比分前五 | 总进球（0 至 7+） | 半全场 | 竞彩赔率（胜 / 平 / 负）"
        " | 市场参考（胜 / 平 / 负） | 冻结赔率采集时间（北京时间） | 爆冷 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in sorted(rows, key=_order):
        matchup = f"{_text(row.get('league'))} / {_match(row)}"
        if row.get("jc_backup"):
            matchup += f"；{JC_BACKUP_LABEL}"
        if row.get("jc_sale_status") == "not_yet_on_sale":
            matchup += "；竞彩未开售"
        star = "★ " if row["match_id"] in marked else ""
        cells = [star + _text(row.get("jc_num")), _local(row["kickoff_utc"]), matchup]
        if row["status"] != "predicted":
            cells.extend([f"未生成（{_text(row.get('reason'))}）", "—", "—", "—"])
        else:
            probability = _probabilities(row)
            if note := prior_label(row):
                probability += "；" + _text(note)
            goals = " ".join(
                f"{k}球 {_number(p, 2, percent=True)}" for k, p in ttg(row["score_matrix"]).items()
            )
            half = (
                _half_full(row)
                if row.get("half_full_time")
                else _text((row.get("half_full_time_missing") or {}).get("reason", "未生成"))
            )
            cells.extend([probability, _top_scores(row), goals, half])
        prices = (_market_of(row) or {}).get("prices")
        odds = " / ".join(_number(prices.get(k), 2) for k in "hda") if prices else "未记录"
        if row.get("jc_sale_status") == "not_yet_on_sale":
            odds = "竞彩未开售，没有赔率"
        cells.extend(
            [
                odds,
                _market_cell(row),
                odds_time(row, checked_at=checked_at, frozen_row=frozen_rows.get(row["match_id"])),
                upset_cell(row),
            ]
        )
        lines.append("| " + " | ".join(cells) + " |")
    lines.extend(
        [
            "",
            *_score_direction_lines(rows),
            *strength_lines(rows, goal_pricing=True),
            *_market_gap_line(rows, model_label="正式模型"),
        ]
    )
    if note := prior_footnote(rows):
        lines.extend([_text(note), ""])
    return lines


def _batch_section(
    path, batch, repository, now, matches, displayed_ids, runs, *, display_rows, marked=()
):
    lines = []
    lines.extend(
        [
            f"来源：{_link(path, repository)}；批次 {_text(batch['batch_id'])}；"
            f"生成 UTC：{_text(batch['generated_utc'])}。",
            "",
        ]
    )
    source_run = next(
        (
            run
            for run in (runs or {}).values()
            if any(entry["path"] + "/forecast.json" == path for entry in run["forecasts"].values())
        ),
        {},
    )
    goal_pricing = frozen_formal_model(batch).name == GOAL_PRICING
    lines.extend(prediction_source_lines(source_run, include_candidates=not goal_pricing))
    lines.extend(batch_odds_lines({**batch, "predictions": display_rows}, source_run))
    checked_at = (source_run.get("feed_snapshot") or {}).get("schedule_updated_utc")
    # A rescheduled exclusion can reword the model and market explanations for display.
    frozen_rows = {row["match_id"]: row for row in batch["predictions"]}
    rows = [
        {**matches.get(row["match_id"], {}), **row}
        for row in display_rows
        if row.get("kickoff_utc") and _instant(row["kickoff_utc"]) > now
    ]
    if not rows:
        return lines
    if displayed_ids is not None:
        displayed_ids.update(row["match_id"] for row in rows)
    if goal_pricing:
        return [*lines, *_goal_table(rows, batch, frozen_rows, checked_at, marked)]
    has_half = any(row.get("half_full_time") for row in rows)
    lines.extend(
        [
            "| 竞彩编号 | 北京开球 | 联赛 / 对阵 | 球队模型（胜 / 平 / 负） | "
            "市场参考（胜 / 平 / 负） | 球队＋市场（实验） | 模型版本 | P2 | 比分前五 | "
            "冻结赔率采集时间（北京时间） |"
            + (" 半全场（实验） |" if has_half else "")
            + " 爆冷 |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"
            + (" --- |" if has_half else "")
            + " --- |",
        ]
    )
    versions = {}
    fusion_count = fusion_changes = 0
    for row in sorted(rows, key=_order):
        head = (
            f"| {_text(row.get('jc_num'))} | {_local(row['kickoff_utc'])} | "
            f"{_text(row.get('league'))} / {_match(row)}"
        )
        if row.get("jc_backup"):
            head += f"；{JC_BACKUP_LABEL}"
        if row.get("jc_sale_status") == "not_yet_on_sale":
            head += "；竞彩未开售"
        upset = upset_cell(row)
        fusion, changed = _fusion_cell(row)
        odds = odds_time(row, checked_at=checked_at, frozen_row=frozen_rows.get(row["match_id"]))
        if changed is not None:
            fusion_count += 1
            fusion_changes += changed
        if row["status"] != "predicted":
            lines.append(
                f"{head} | 球队模型未生成（{_text(row.get('reason'))}） | "
                f"{_market_cell(row)} | {fusion} | — | — | — | "
                f"{odds} |" + (" — |" if has_half else "") + f" {upset} |"
            )
            continue
        scores = _top_scores(row)
        status = "可用" if row.get("p2_ready") is True else "实验"
        disclosure = prior_label(row)
        if disclosure:
            status += "；" + _text(disclosure)
        version = row["model_version"]
        reference = _text(version)
        if re.fullmatch(r"[0-9a-fA-F]{64}", version):
            reference = versions.setdefault(version, f"M{len(versions) + 1}")
        half_text = _half_full(row)
        lines.append(
            f"{head} | {_probabilities(row)} | {_market_cell(row)} | {fusion} | "
            f"{_text(row['model_name'])} / {reference} | "
            f"{status} | {scores} | "
            f"{odds} |" + (f" {half_text} |" if has_half else "") + f" {upset} |"
        )
    lines.append("")
    lines.extend(_score_direction_lines(rows))
    lines.extend(strength_lines(rows))
    lines.extend(_market_gap_line(rows))
    if fusion_count:
        lines.extend([f"融合有结果 {fusion_count} 场，首选方向变化 {fusion_changes} 场。", ""])
    if note := prior_footnote(rows):
        lines.extend([_text(note), ""])
    lines.extend(
        f"模型版本 {reference}：{_text(version)}。" for version, reference in versions.items()
    )
    if versions:
        lines.append("")
    return lines


def forecast_sections(
    batches,
    today,
    repository,
    *,
    now=None,
    matches=None,
    displayed_ids=None,
    runs=None,
    catalog=None,
    sfc_issues=None,
    latest=None,
    kickoffs=None,
    exclusions=None,
    marked=(),
):
    now = now or datetime.combine(today, time.min, BEIJING)
    matches = matches or {}
    lines = ["## 今日与明日预测（仅发报时未开球）", ""]
    window = prediction_window(batches, now, catalog)
    ordered = sorted(
        batches, key=lambda e: (_instant(e[2]["generated_utc"]), e[2]["batch_id"]), reverse=True
    )
    newest_native = {}
    display_rows = {
        match_id: entry["postponed_row"]
        for match_id, entry in (exclusions or {}).items()
        if "postponed_row" in entry
    }
    display_rows.update(latest or {})
    for frozen_day, path, batch in ordered:
        if frozen_day in newest_native:
            continue
        newest_native[frozen_day] = path
        # Only the newest batch for its original day supplies exclusions.
        # A published prediction for the same match remains authoritative.
        for row in batch["predictions"]:
            match_id = row["match_id"]
            if match_id in display_rows or row["status"] == "predicted":
                continue
            if row.get("kickoff_utc"):
                kickoff = (kickoffs or {}).get(match_id, row["kickoff_utc"])
                display_rows[match_id] = dict(row, kickoff_utc=kickoff, forecast_path=path)

    upcoming = defaultdict(dict)
    for row in display_rows.values():
        if _instant(row["kickoff_utc"]) > now:
            day = kickoff_day(row).isoformat()
            upcoming[day].setdefault(row["forecast_path"], []).append(row)
    for day in window["planned_dates"]:
        selected = upcoming[day]
        spillover = window["spillover"].get(day)
        label = (
            "今日"
            if day == today.isoformat()
            else "明日"
            if day == (today + timedelta(days=1)).isoformat()
            else "竞彩销售日跨午夜"
        )
        native_path = newest_native.get(day)
        choices = [entry for entry in ordered if entry[1] == native_path or entry[1] in selected]
        lines.extend([f"### {label} {day}", ""])
        if not choices:
            known = _known_unstarted_lines(
                day, now, repository, catalog, sfc_issues, scope_ids=spillover
            )
            lines.extend(["尚无竞彩冻结预测。" if known else "尚无冻结预测。", "", *known])
            continue
        known_scope = spillover
        if day in window["missing_batch_dates"] and day in window["partial_ids"]:
            covered = window["partial_ids"][day] | {
                r["match_id"] for rows in selected.values() for r in rows
            }
            known_scope = covered if spillover is None else spillover & covered
            lines.extend(["该日仅有按比赛编号冻结的部分批次，尚无覆盖当前计划的完整批次。", ""])
        shown = set()
        for _, path, batch in choices:
            rows = list(selected.get(path, ()))
            if latest is None and path == native_path:
                rows.extend(
                    row
                    for row in batch["predictions"]
                    if row["status"] == "predicted"
                    and row.get("kickoff_utc")
                    and _instant(row["kickoff_utc"]) > now
                )
            if spillover is not None:
                rows = [r for r in rows if r["match_id"] in spillover]
            if not rows and path != native_path:
                continue
            lines.extend(
                _batch_section(
                    path,
                    batch,
                    repository,
                    now,
                    matches,
                    displayed_ids,
                    runs,
                    display_rows=rows,
                    marked=marked,
                )
            )
            shown.update(row["match_id"] for row in rows)
        known = _known_unstarted_lines(
            day, now, repository, catalog, sfc_issues, shown_ids=shown, scope_ids=known_scope
        )
        lines.extend(
            known or ([] if shown else ["本批次未列出未开球比赛；今日预测与复盘见下方各表。", ""])
        )
    return lines


def _market_review(summary, now, repository):
    if not summary or "market_scores" not in summary or _instant(summary["as_of_utc"]) > now:
        return []
    totals = summary["market_scores"]["total"]
    link = _link("scoreboard/scoreboard.md", repository, anchor=MARKET_SCORE_ANCHOR)
    lines = [
        "",
        f"### {MARKET_SCORE_TITLE}",
        "",
        f"记分表合计，截至北京时间 {_local(summary['as_of_utc'])}。"
        f"模型 / 闭眼基线的明细见 {link}。",
        "",
    ]
    for market, label in MARKET_SCORE_LABELS.items():
        stats = totals[market]
        lines.append(
            f"- {label} {stats['n']} 场，Log Loss 差 {scoreboard_number(stats['difference'])}，"
            f"首选命中率 {scoreboard_number(stats['model_accuracy'], True)} / "
            f"{scoreboard_number(stats['baseline_accuracy'], True)}。"
        )
    return lines


def _review_group(
    rows,
    latest,
    scores,
    matches,
    summary,
    now,
    sfc_upsets,
    upset_matches,
    repository,
    *,
    split=False,
):
    settled = []
    pending = 0
    for key in rows:
        frozen = latest.get(key)
        score = scores.get((key, frozen["batch_id"])) if frozen else None
        if score:
            settled.append(score)
        elif frozen:
            pending += 1
    # Count existing predictions against existing labels; never recompute LL/Brier.
    hits = sum(max("hda", key=r["model_probabilities"].get) == r["actual"] for r in settled)
    lines = [
        f"已结 {len(settled)} 场、猜对 {hits} 场、猜错 {len(settled) - hits} 场、"
        f"待核对 {pending} 场。",
        "以记分板 active_keys 对应的最后一次有效赛前预测统计；缺失预测不计命中率。"
        "并列首项沿用 h/d/a 顺序。",
        "",
        "| 竞彩编号 | 北京开球 / 对阵 | 最后有效赛前胜 / 平 / 负 | "
        "实际比分 | 首项命中 | 冻结批次 | 冻结赔率采集时间（北京时间） |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    if split:
        ll = _number(fmean(r["model"]["log_loss"] for r in settled)) if settled else "—"
        lines.insert(1, f"本周 Log Loss：{ll}（{len(settled)} 场）。")
    for key, row in sorted(rows.items(), key=lambda pair: _order(pair[1])):
        frozen = latest.get(key)
        score = scores.get((key, frozen["batch_id"])) if frozen else None
        result = score or observed_result(matches.get(key, {}), now)
        actual = f"{result['home_goals']}:{result['away_goals']}" if result else "待核对"
        hit = (
            (
                "命中"
                if max("hda", key=score["model_probabilities"].get) == score["actual"]
                else "未中"
            )
            if score
            else "未计分"
        )
        probability = _probabilities(frozen) if frozen else "无可查的赛前预测"
        disclosure = prior_label(frozen) if frozen else ""
        if disclosure:
            probability += "；" + _text(disclosure)
        lines.append(
            f"| {_text(row.get('jc_num'))} | {_local(row['kickoff_utc'])} / {_match(row)} | "
            f"{probability} | {actual} | {hit} | {_text(frozen['batch_id']) if frozen else '—'} | "
            f"{odds_time(frozen) if frozen else '—（无赛前预测批次）'} |"
        )
    if not rows:
        lines.append("| 尚无本周已开球记录 | — | — | — | — | — | — |")
    if note := prior_footnote(latest[key] for key in rows if key in latest):
        lines.extend(["", _text(note)])
    enriched = enrich_prior_disclosures(settled, latest.values(), as_of=now)
    lines.extend(
        [
            "",
            "### 默认实力分层",
            "",
            "沿用上表相同 active_keys 与原赛果；旧记录只关联同一冻结批次和模型版本。",
            "",
            "| 预测依据 | 已结 | 猜对 | 猜错 |",
            "| --- | ---: | ---: | ---: |",
        ]
    )
    for label, used in (
        ("使用默认实力", True),
        ("双方均已知", False),
        ("是否使用默认实力未记录", None),
    ):
        group = [r for r in enriched if r["prior_disclosure"]["used"] is used]
        correct = sum(max("hda", key=r["model_probabilities"].get) == r["actual"] for r in group)
        lines.append(f"| {label} | {len(group)} | {correct} | {len(group) - correct} |")
    lines.extend(
        upset_review_table(
            ((latest[row["match_id"]], row["actual"]) for row in settled),
            sfc_upsets,
            upset_matches if upset_matches is not None else matches,
            now,
        )
    )
    lines.extend(_market_review(summary, now, repository))
    return lines


def review_sections(
    latest,
    observations,
    matches,
    scored,
    summary,
    catalog,
    skipped,
    now,
    *,
    displayed_ids=None,
    window=None,
    exclusions=None,
    sfc_upsets=(),
    formal_periods=None,
    upset_matches=None,
    repository=None,
):
    start = week_start(now)
    active = set((summary or {}).get("audit", {}).get("active_keys", []))
    scores = {
        (r["match_id"], r["batch_id"]): r
        for r in scored
        if r["record_id"] in active and _instant(r["available_utc"]) <= now
    }
    rows = {
        key: row
        for key, row in observations.items()
        if row.get("kickoff_utc") and start <= _instant(row["kickoff_utc"]) <= now
    }
    rows.update(
        {key: row for key, row in latest.items() if start <= _instant(row["kickoff_utc"]) <= now}
    )
    for key, row in matches.items():
        if row.get("jc_num") and kickoff_day(row) and start <= _instant(row["kickoff_utc"]) <= now:
            rows.setdefault(key, row)
    for row in catalog or []:
        if kickoff_day(row) and start <= _instant(row["kickoff_utc"]) <= now:
            rows.setdefault(row["match_id"], {**row, **matches.get(row["match_id"], {})})
    lines = ["## 复盘（本周已开球）", ""]
    periods = formal_periods or (summary or {}).get("formal_model_periods", {})
    if has_goal_periods(periods):
        sfc_upsets = list(sfc_upsets)
        market_groups = (summary or {}).get("market_scores", {}).get("by_formal_model", {})
        for name, period in periods.items():
            lines.extend([f"### {formal_period_label(name, period)}", ""])
            group = {
                key: row
                for key, row in rows.items()
                if (key in latest or key in observations) and formal_group(row, periods) == name
            }
            markets = (
                dict(summary, market_scores=market_groups[name]) if name in market_groups else None
            )
            lines.extend(
                _review_group(
                    group,
                    latest,
                    scores,
                    matches,
                    markets,
                    now,
                    [
                        (row, actual)
                        for row, actual in sfc_upsets
                        if formal_group(row, periods) == name
                    ],
                    upset_matches,
                    repository,
                    split=True,
                )
            )
        for key, row in sorted(rows.items(), key=lambda item: _order(item[1])):
            if key not in latest and key not in observations:
                lines.append(f"- {_text(row.get('jc_num'))} {_match(row)}：无可查的赛前预测。")
    else:
        lines.extend(
            _review_group(
                rows, latest, scores, matches, summary, now, sfc_upsets, upset_matches, repository
            )
        )
    lines.extend(["", "### 竞彩完整清单逐号核对", ""])
    displayed = set(latest) if displayed_ids is None else displayed_ids | (set(rows) & set(latest))
    window = window or prediction_window([], now)
    gaps = catalog_gaps(
        catalog,
        skipped,
        displayed,
        observations,
        window=window,
        known_ids=matches,
        exclusions=exclusions,
    )
    lines.append(
        "计划覆盖北京开球日："
        + "、".join(window["planned_dates"])
        + "；已有成功冻结批次："
        + ("、".join(window["successful_dates"]) or "无")
        + "。"
    )
    if window["missing_batch_dates"]:
        lines.append(
            "计划日期尚无成功批次："
            + "、".join(window["missing_batch_dates"])
            + "；可能尚未生成或整批失败，不能据此缩小预测窗口。"
        )
    if catalog:
        days = sorted({row["business_date"] for row in catalog})
        lines.append(
            "核对范围仅限已归档营业日：" + "、".join(map(_text, days)) + "；其他营业日无法判定。"
        )
    if gaps is None:
        lines.append("截点前没有可用清单，无法核对是否漏预测。旧归档不凭编号连续性猜缺号或原因。")
    elif not catalog:
        lines.append("已有归档清单，本周开球范围内及近期未知时间的条目为空。")
    elif not gaps:
        lines.append("归档完整清单逐号核对：编号均已在相应表内说明（含未预测原因）。")
    if gaps is not None:
        counts = {
            kind: sum(r["category"] == kind for r in gaps)
            for kind in (
                "missing",
                "unexplained",
                "out_of_scope",
                "outside_window",
                "unknown_window",
            )
        }
        lines.append(
            f"确定漏了（原因已知）{counts['missing']} 场；原因未查明 {counts['unexplained']} 场；"
            f"模型范围外未预测 {counts['out_of_scope']} 场（不计入漏预测）；"
            f"尚未进入预测窗口 {counts['outside_window']} 场；"
            f"开球时间缺失，无法判断窗口 {counts['unknown_window']} 场。"
            f"漏预测合计 {counts['missing'] + counts['unexplained']} 场，只含前两类。"
        )
        for row in gaps:
            label = f"{_text(row['jc_num'])}（{_text(row['business_date'])}，{_match(row)}）"
            frozen = row["frozen_exclusion"]
            stated = (
                f"冻结批次写明：{_text(frozen['reason'])}"
                f"（批次 {_text(frozen['batch_id'])}，截点 {_local(frozen['as_of_utc'])}）"
                if frozen
                else ""
            )
            if row["category"] == "out_of_scope":
                lines.append(f"- {label}：模型范围外未预测；{stated}；不计入漏预测。")
                continue
            if row["category"] == "outside_window":
                lines.append(
                    f"- {label}：尚未进入预测窗口（北京时间 {_local(row['kickoff_utc'])} 开球）；"
                    f"预计自 {row['expected_window_date']} 的预测范围开始覆盖，"
                    "以实际批次生成情况为准，不承诺准点。"
                )
                continue
            if row["category"] == "unknown_window":
                lines.append(f"- {label}：开球时间缺失，无法判断窗口；不使用编号日或营业日猜日期。")
                continue
            evidence = row["skip_evidence"]
            if evidence:
                captured = _local(evidence["captured_utc"])
                detail = f"同步时跳过：{_skip_label(evidence)}（{captured}）"
            elif row["match_id"] in latest:
                detail = "有旧赛前预测，但本版最新批次未列入未开球预测表"
            elif row["match_id"] in matches:
                detail = "入库但无赛前预测（晚班或后续同步已入库，但无可查的赛前预测）"
            else:
                detail = "原因未查明（无可核验的同期跳过记录；旧早班原始页面未归档时不能推断原因）"
            if evidence and row["match_id"] in matches and not stated:
                detail += "；该场已入库，这次同步跳过不能解释为何缺少冻结预测"
            if stated:
                detail = f"{detail}；{stated}" if evidence else stated
            if not row["reason_known"]:
                if "原因未查明" not in detail:
                    detail += "；原因未查明"
                detail += (
                    "（无能解释漏预测的同期冻结证据）"
                    if evidence
                    else "（已查同步跳过记录与截点不晚于开球的冻结批次，均无该场记录）"
                )
            lines.append(
                f"- 缺 {_text(row['jc_num'])}（{_text(row['business_date'])}，{_match(row)}）："
                f"确定漏了；{detail}。"
                + (
                    (
                        "该北京开球日尚无成功冻结批次；以上仅为该场同期跳过原因，不推断整批原因。"
                        if row["reason_known"]
                        else "该北京开球日属于计划范围，但尚无成功冻结批次；整批缺失原因待查。"
                    )
                    if row["batch_missing"]
                    else ""
                )
            )
    return lines + [""]


def _backup_header_lines(
    backup, jc, now, *, run_id, jc_sync_status, jc_sync_run_id, jc_publish_status
):
    if not backup or not backup.get("observed_utc"):
        return []
    if _instant(backup["observed_utc"]) > now:
        return []
    backup_run = backup.get("run_id")
    current = (
        jc_sync_status != "skipped"
        and jc_publish_status == "success"
        and same_collection_attempt(backup_run, run_id, jc_sync_run_id)
    )
    label = "本次" if current else "归档最近一次"
    official_empty = False
    if backup_run == jc.get("run_id") and jc:
        official = (
            "failed" if "schedule" in (jc.get("failed_stages") or []) else jc.get("schedule_status")
        )
        official_empty = official == "complete" and jc.get("official_empty_roster") is True
    else:
        official = backup.get("official_schedule_status")
    lines = []
    if backup["status"] != "reconciled":
        gaps = len(backup.get("gaps") or [])
        status = {
            "failed": "采集失败",
            "complete": "采集成功，名单有缺位",
        }.get(official, "采集状态未确认")
        if backup.get("root_rows") == 0:
            detail = "500 网备用名单同样为空"
        else:
            unavailable = (
                backup["status"] == "unavailable"
                or backup.get("reason")
                or (official_empty and backup.get("root_rows") is None)
            )
            missing = "缺口数未确认" if not gaps and unavailable else f"仍缺 {gaps} 场"
            detail = f"500 网备用名单补入 {backup['inserted']} 场，{missing}"
        prefix = label if official_empty else f"{label}竞彩官方赛程{status}；"
        lines.append(f"{prefix}{detail}。")
        if backup.get("active"):
            lines.append(f"该次归档有 {backup['active']} 场使用 500 网备用赛程。")
    reconciled = backup.get("reconciled") or []
    if reconciled:
        corrected = []
        for row in reconciled:
            changes = []
            for field, name in JC_RECONCILED_FIELDS.items():
                if not (change := row["changes"].get(field)):
                    continue
                previous, official = change["backup"], change["official"]
                if previous == official:
                    continue
                if field == "kickoff_utc":
                    previous = _local(previous) if previous else "未记录"
                    official = _local(official) if official else "未记录"
                changes.append(f"{name} {_text(previous)} → {_text(official)}")
            if changes:
                corrected.append(f"- {_text(row['match_id'])}：{'；'.join(changes)}。")
        lines.extend(
            [
                f"{label}有 {len(reconciled)} 场已恢复官方赛程，{len(corrected)} 场字段有变更。",
                *corrected,
            ]
        )
    return lines


def training_failure_lines(run, now):
    if not run or _instant(run["generated_utc"]) > now:
        return []
    failures = []
    for name, result in sorted(run["leagues"].items()):
        if result["status"] == "failed":
            reason = str(result.get("reason") or "").strip().split("\n", 1)[0]
            failures.append(f"{_text(name)}（{_text(reason or '未记录原因')}）")
    return ["模型训练失败：" + "、".join(failures)] if failures else []


def training_cup_exclusion_lines(run, now):
    if not run or _instant(run["generated_utc"]) > now:
        return []
    groups = []
    for name, result in sorted(run["leagues"].items()):
        teams = result.get("cup_training_selection", {}).get("excluded_teams")
        if teams:
            groups.append(f"{_text(name)} {len(teams)} 支（与入选球队没有交手记录）")
    return ["杯赛模型池有球队暂未纳入：" + "；".join(groups)] if groups else []


def training_placeholder_lines(run, now):
    if not run or _instant(run["generated_utc"]) > now:
        return []
    candidates = run.get("source_versions", {}).get("leagues", {})
    models = [
        *sorted(run["leagues"].items()),
        *((f"{name}新来源候选", result) for name, result in sorted(candidates.items())),
    ]
    groups = []
    remaining_ids = 5
    oldest = now - timedelta(days=14)
    for name, result in models:
        rows = [
            row
            for row in result.get("placeholder_overlap_exclusions", ())
            if oldest <= _instant(row["kickoff_utc"]) <= now
        ]
        if not rows:
            continue
        leagues = Counter(row["league"] for row in rows)
        counts = "、".join(f"{_text(league)} {count}" for league, count in sorted(leagues.items()))
        examples = rows[:remaining_ids]
        remaining_ids -= len(examples)
        ids = "、".join(_text(row["match_id"]) for row in examples)
        if len(examples) < len(rows):
            ids = f"{ids} 等 {len(rows)} 场" if examples else f"等 {len(rows)} 场"
        details = f"{counts}；{ids}" if ids else counts
        groups.append(f"{_text(name)} {len(rows)} 场（{details}）")
    if not groups:
        return []
    return ["占位球队比赛暂未用于训练：" + "；".join(groups) + "，明细见训练记录。"]


def header_lines(
    feed,
    latest,
    matches,
    now,
    *,
    run_id=None,
    jc_sync_status=None,
    jc_sync_run_id=None,
    jc_publish_status=None,
):
    collection = feed.get("collection", {})
    jc = collection.get("jc", {})
    lines = [
        f"竞彩接口最近成功检查：{_local(jc.get('schedule_updated_utc'))}（北京时间）。",
        f"赛果更新至：{_local(jc.get('results_updated_utc'))}（北京时间）。",
    ]
    lines.extend(
        collection_lines(
            feed,
            now,
            run_id=run_id,
            jc_sync_status=jc_sync_status,
            jc_sync_run_id=jc_sync_run_id,
            jc_publish_status=jc_publish_status,
        )
    )
    failed_stages = jc.get("failed_stages") or []
    schedule_failed = jc.get("schedule_status") == "failed" or "schedule" in failed_stages
    results_failed = jc.get("results_status") == "failed" or "results" in failed_stages
    run = jc.get("run_id")
    checked = jc.get("schedule_updated_utc")
    if not schedule_failed and checked and _instant(checked) <= now:
        current = (
            jc_sync_status != "skipped"
            and jc_publish_status == "success"
            and same_collection_attempt(run, run_id, jc_sync_run_id)
        )
        label = "本次" if current else "归档最近一次"
        if jc.get("official_empty_roster") is True:
            lines.append(f"{label}竞彩官方当前没有在售名单。")
        if rejected := jc.get("schedule_rejected"):
            lines.append(
                f"{label}竞彩在售名单有 {len(rejected)} 场没存进库，新赔率也没有，别的场次照常："
                + "；".join(
                    f"{_text(row['jc_num'])} {_text(row['home'])} 对 {_text(row['away'])}"
                    f"（{_text(row['league'])}），{_text(row['reason'])}"
                    for row in rejected
                )
                + "。"
            )
    backup = collection.get("jc_backup") or {}
    backup_lines = _backup_header_lines(
        backup,
        jc,
        now,
        run_id=run_id,
        jc_sync_status=jc_sync_status,
        jc_sync_run_id=jc_sync_run_id,
        jc_publish_status=jc_publish_status,
    )
    pending = sum(
        week_start(now) <= _instant(row["kickoff_utc"]) <= now
        and not observed_result(matches.get(key, {}), now)
        for key, row in latest.items()
    )
    if schedule_failed and (not backup_lines or backup.get("run_id") != run):
        lines.append(
            f"赛程更新失败（run {_text(run)}）。成功时刻保留上次值，现有赛程与赔率未确认更新。"
        )
    lines.extend(backup_lines)
    if results_failed or jc.get("results_status") == "partial":
        if results_failed:
            lines.append(
                f"赛果更新失败（run {_text(run)}），还有 {pending} 场已开球未核对。"
                "成功时刻保留上次值，本次未取得的结果不猜测。"
            )
        else:
            lines.append(
                f"赛果部分未到，还有 {pending} 场待核对（run {_text(run)}）。"
                "成功时刻保留上次值，本次未取得的结果不猜测。"
            )
    if jc_publish_status == "failure":
        lines.append(
            f"竞彩数据发布失败（run {_text(jc_sync_run_id)}）：本次采集结果未确认发布；"
            "本版使用远端已发布归档，不能视为本次最新数据。各批预测的数据版本与时间见下方。"
        )
    elif jc_sync_status in {"failure", "cancelled"}:
        same_run = same_collection_attempt(run, run_id, jc_sync_run_id)
        if not same_run or not (schedule_failed or results_failed):
            lines.append(
                f"竞彩同步失败（run {_text(jc_sync_run_id)}），还有 {pending} 场已开球未核对；"
                "失败阶段未记录。"
                "成功时刻保留上次值，不推断为赛程或赛果失败。"
            )
    return lines


def pending_sections(pending, ledger, previous, now):
    lines = ["### 待结注单（按本版发报时刻）", ""]
    records = {r["record_id"]: r for r in ledger if r.get("record_type") == "ticket"}
    for account, rows in pending.items():
        lines.append(
            f"- 账户 {account}：发报时未开球 {sum(r['phase'] == 'upcoming' for r in rows)} 注；"
            f"发报时已开球、赛果未核对 {sum(r['phase'] == 'started' for r in rows)} 注；"
            f"开球时间缺失、无法分类 {sum(r['phase'] == 'unknown' for r in rows)} 注。"
        )
        for row in rows:
            ticket = records[row["record_id"]]
            phase = {
                "upcoming": "发报时未开球",
                "started": "发报时已开球、赛果未核对",
                "unknown": "开球时间缺失、无法分类",
            }[row["phase"]]
            legs = " × ".join(f"{_match(leg)} SP={_text(leg['sp'])}" for leg in ticket["legs"])
            lines.append(f"  - {legs}；注额 {_number(ticket['stake'], 2)}；{phase}。")
    lines.extend(["", "### 较上一版", ""])
    if previous is None:
        lines.append("本日首版。")
    else:
        lines.append(
            f"上一版：{_local(previous['generated_utc'])}，run {_text(previous['run_id'])}；"
            "比较同一天已归档日报的待结集合。"
        )
        for account, diff in settled_since(previous, ledger, now).items():
            if not diff["previous"]:
                lines.append(f"- 账户 {account}：上一版无待结注单。")
                continue
            unknown = f"、{diff['unknown']} 注开球时间未知" if diff["unknown"] else ""
            lines.append(
                f"- 账户 {account}：上一版待结 {diff['previous']} 注（{diff['upcoming']} 注未开球、"
                f"{diff['started']} 注已开球未核对{unknown}）→ 本版已结 {diff['settled']} 注："
                f"{diff['won']} 中 {diff['lost']} 错，盈亏 {diff['profit']:+.2f}；"
                f"仍待结 {diff['previous'] - diff['settled']} 注。"
            )
    return lines + [""]
