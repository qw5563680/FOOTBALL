"""Read frozen archives and publish a digest, without inference or scoring."""

import argparse
import hashlib
import json
import logging
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import fmean

from zucai import daily_picks, digest_sizes
from zucai.api_missed_dates import MISSED_DATES_FILE, missed_date_lines
from zucai.apif_budget import utc_stamp
from zucai.archive_originals import scan as scan_originals
from zucai.cloud_feeds import archive_info, daily_collection
from zucai.digest_aliases import pending_name_lines
from zucai.digest_context import (
    archived_matches,
    archived_sfc_issues,
    audit_rows,
    earlier_model_rows,
    formal_report_context,
    frozen_exclusions,
    frozen_rows,
    jc_digest_batch,
    kickoff_day,
    latest_catalog_rows,
    pending_tickets,
)
from zucai.digest_coverage import sections as coverage_sections
from zucai.digest_display import (
    BEIJING,
    _day,
    _instant,
    _link,
    _match,
    _number,
    _probabilities,
    _text,
)
from zucai.digest_experimental_activity import activity as experimental_activity
from zucai.digest_history import source_hashes, version_context
from zucai.digest_national import national_digest_lines
from zucai.digest_teams import team_lines
from zucai.digest_views import (
    forecast_sections as _forecast_sections,
)
from zucai.digest_views import (
    formal_fallback_lines,
    header_lines,
    jc_sales_day_section,
    market_status_section,
    pending_sections,
    review_sections,
    training_cup_exclusion_lines,
    training_failure_lines,
    training_placeholder_lines,
)
from zucai.digest_watchdog import header_line as watchdog_line
from zucai.digest_watchdog import read as read_watchdog
from zucai.forecast_archive import _path, verify_forecasts
from zucai.forecast_coverage import latest_coverage
from zucai.formal_model import (
    GOAL_PRICING,
    formal_predictions,
    formal_row_context,
    frozen_formal_model,
)
from zucai.frozen_models import load_frozen_batch
from zucai.identity_review import DAILY_FILE, review_lines
from zucai.prediction_disclosure import prior_footnote, prior_label
from zucai.pregame_schedule import daily_line
from zucai.scoreboard import monthly_render
from zucai.scoreboard.command import read_state
from zucai.scoreboard.paper import PAPER_PAUSE_NOTICE, paper_orders_paused, settled_on
from zucai.scoreboard.score import (
    enrich_prior_disclosures,
    formal_group,
    formal_model_periods,
    formal_period_label,
    has_goal_periods,
)
from zucai.sfc_digest import published_reports
from zucai.sfc_digest import section as sfc_section
from zucai.sources.base import _atomic_write
from zucai.stats_failures import REASON_CODES, reason_label
from zucai.stats_progress import progress_line
from zucai.stats_release import RELEASE_ASSET_LIMIT, validate_tag
from zucai.stats_schedule import archive_failure_line, daily_summary_lines, rejected_rows_line
from zucai.upset_review import sfc_known_outcomes, sfc_prematch_rows
from zucai.web_research_digest import section as web_research_section

LOG = logging.getLogger(__name__)
DISCLAIMER = "非购买建议 · BET 禁用"
ACCOUNTS = {
    "A": "单场固定额",
    "B": "单场四分之一凯利",
    "C": "热门对照组",
    "D": "二串一",
    "E": "三串一",
}


def _switch_lines(switch, batch, today):
    if not switch or batch.get("formal_fallback_reason"):
        return []
    released, model = switch
    day = _day(released)
    if not 0 <= (today - day).days < 7:
        return []
    when = f"{day.month} 月 {day.day} 日起"
    if model.name == GOAL_PRICING:
        return [
            f"{when}，日报里的预测来自新模型（进球定价，版本 {model.version}）；"
            "旧模型在后台运行，每周五对一次成绩。",
            "",
        ]
    return [
        f"{when}，日报里的预测换回旧模型（Dixon–Coles）；进球定价在后台运行，每周五对一次成绩。",
        "",
    ]


def _hand_list_lines(archive, batch, today):
    """Only the latest published official batch can supply today's optional census."""
    if (
        not batch.get("goal_pricing_path")
        or not (batch.get("formal_model_version") or "").startswith("t164")
        or _day(batch["generated_utc"]) != today
    ):
        return []
    labels = {
        "adjustments": "官方调整",
        "conferences": "美职分区名单",
        "league_tables": "积分榜",
        "venues": "中立场表",
    }
    try:
        path = _path(archive, batch["goal_pricing_path"])
        lists = json.loads(path.read_bytes())["hand_lists"]
        total, counts = lists["problems"], lists["problem_counts"]
        if type(total) is not int or total <= 0 or not isinstance(counts, dict):
            return []
        if any(type(counts[key]) is not int or counts[key] < 0 for key in labels):
            return []
    except (KeyError, OSError, TypeError, ValueError):
        return []
    detail = "，".join(f"{label} {counts[key]}" for key, label in labels.items())
    return [f"手写名单与积分榜要处理 {total} 条：{detail}。", ""]


def _published_score_view(archive, summary, scored, forecast_rows, runs, periods, at):
    """Revalidate cumulative views against the official receipts visible to this report."""
    from zucai.scoreboard.score import (
        published_score_keys,
        summarize_formal_scores,
        summarize_scores,
    )

    if not summary:
        return summary
    summary = dict(summary, audit=dict(summary["audit"]))
    scored_keys = {row["record_id"] for row in scored}
    previous_scored = set(summary["audit"]["active_keys"]) & scored_keys
    eligible_keys = published_score_keys(scored, forecast_rows, at)
    summary["audit"]["active_keys"] = [
        key
        for key in summary["audit"]["active_keys"]
        if key not in scored_keys or key in eligible_keys
    ]
    corrected = set(summary["audit"]["active_keys"]) & scored_keys != previous_scored
    split = has_goal_periods(periods)
    was_split = "by_formal_model" in summary.get("probability", {})
    if split or was_split:
        if split:
            summary["formal_model_periods"] = periods
        else:
            summary.pop("formal_model_periods", None)
        future = _instant(summary["as_of_utc"]) > at
        if future:
            summary["audit"]["active_keys"] = sorted(eligible_keys)
        groups = summary.get("probability", {}).get("by_formal_model", {})
        if corrected or split != was_split or future or (split and groups.keys() != periods.keys()):
            active = set(summary["audit"]["active_keys"])
            summary["probability"] = summarize_formal_scores(
                scored,
                at,
                active_keys=active,
                forecast_rows=forecast_rows,
                periods=periods,
                runs=runs,
            )
            if "market_scores" in summary:
                from zucai.scoreboard.command import _read_markets
                from zucai.scoreboard.markets import summarize_formal_markets

                eligible = [
                    row
                    for row in scored
                    if row["record_id"] in active and _instant(row["available_utc"]) <= at
                ]
                summary["market_scores"] = summarize_formal_markets(
                    _read_markets(archive, summary)[0],
                    eligible,
                    periods,
                )
    elif corrected:
        # This archived aggregate uses the original scores, including revoked publications.
        summary.pop("market_scores", None)
        probability = summarize_scores(
            scored,
            at,
            active_keys=summary["audit"]["active_keys"],
            forecast_rows=forecast_rows,
        )
        # A publication correction can remove scores, never the tracked league.
        # Preserve the original zero-sample rows and reset any newly empty one.
        empty = summarize_scores([], at)["total"]
        for league, values in summary["probability"]["leagues"].items():
            probability["leagues"].setdefault(
                league,
                values
                if values["n"] == 0
                else {
                    **values,
                    **empty,
                    "prospective_verified": False,
                    "drift": {
                        "warning": False,
                        "four_weeks_draw_bias": False,
                        "last_100_log_loss": False,
                        "weeks": [],
                    },
                },
            )
        summary["probability"] = probability
        summary["gates"] = dict(
            summary.get("gates", {}),
            prospective_verified=any(
                value["prospective_verified"]
                for value in summary["probability"]["leagues"].values()
            ),
        )
    return summary


def _settlement_sections(scored, summary, batches, yesterday, repository, *, forecast_hashes=None):
    names = {
        (batch["batch_id"], row["match_id"]): {
            **row,
            **{key: batch[key] for key in ("batch_id", "generated_utc")},
            "forecast_path": path,
            "forecast_sha256": (forecast_hashes or {}).get(path),
        }
        for _, path, batch in batches
        for row in batch["predictions"]
    }
    active = set((summary or {}).get("audit", {}).get("active_keys", []))
    rows = [
        row
        for row in scored
        if row["record_id"] in active and _day(row["available_utc"]) == yesterday
    ]
    lines = ["## 昨日结算", ""]
    periods = (summary or {}).get("formal_model_periods", {})
    probability = (summary or {}).get("probability", {})
    if has_goal_periods(periods):
        for name, period in periods.items():
            lines.extend([f"### {formal_period_label(name, period)}", ""])
            group = [row for row in rows if formal_group(row, periods) == name]
            lines.extend(
                _settlement_group(
                    group,
                    names,
                    probability.get("by_formal_model", {}).get(name, {}),
                    yesterday,
                    repository,
                )
            )
    else:
        lines.extend(_settlement_group(rows, names, probability, yesterday, repository))
    if not has_goal_periods(periods):
        lines.extend([_paper_profit_line(summary), ""])
    return lines


def _paper_profit_line(summary, *, old_model=False):
    accounts = (summary or {}).get("accounts", {}).get("1.05", {})
    status = (
        "已达成（原记分板标记）"
        if (summary or {}).get("gates", {}).get("simulated_profit_evidence")
        else "证据不足"
    )
    label = "旧模型纸面账户 · " if old_model else ""
    return (
        f"- {label}模拟盈利证据（A / 1.05）：已结 {accounts.get('A', {}).get('settled', '未提供')} "
        f"/ 500；{status}。样本进度不替代其余门槛，BET 保持禁用。"
    )


def _settlement_group(rows, names, probability, yesterday, repository):
    lines = []
    lines.extend(
        [
            f"北京日 {yesterday}；按赛果可知时间 available_utc 归日，"
            "只列记分板 active_keys 中的原评分。",
            f"来源：{_link('scoreboard/scored.jsonl', repository)}；"
            f"汇总：{_link('scoreboard/summary.json', repository)}。",
            "",
            "| 比赛 / 记录 ID | 冻结胜 / 平 / 负 | 实际结果 | LogLoss | Brier |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    enriched = enrich_prior_disclosures(rows, names.values())
    for row in enriched:
        match = names.get((row["batch_id"], row["match_id"]), row)
        actual = {"h": "主胜", "d": "平局", "a": "客胜"}[row["actual"]]
        disclosure = prior_label(
            {
                **{key: match.get(key) for key in ("home", "away")},
                "prior_disclosure": row["prior_disclosure"],
            }
        )
        triple = _probabilities(row)
        if disclosure:
            triple += "；" + _text(disclosure)
        lines.append(
            f"| {_match(match)} / {_text(row['record_id'])} | {triple} "
            f"| {row['home_goals']}:{row['away_goals']} {actual} "
            f"| {_text(row['model']['log_loss'])} | {_text(row['model']['brier'])} |"
        )
    if note := prior_footnote(enriched):
        lines.extend(["", _text(note)])
    if not rows:
        lines.extend(["| 昨日无已结算场次 | — | — | — | — |", ""])
    else:
        # Average the frozen losses before display rounding; never rescore probabilities.
        losses = {key: fmean(row["model"][key] for row in rows) for key in ("log_loss", "brier")}
        lines.extend(
            [
                "",
                f"当日 LogLoss：{_number(losses['log_loss'])}；"
                f"当日 Brier：{_number(losses['brier'])}"
                f"（由当日 {len(rows)} 场逐场评分平均，非记分板原字段）。",
                "逐场评分原值照录，日均仅展示舍入至四位小数。",
            ]
        )
    total = probability.get("total", {})
    model = total.get("model", {})
    lines.extend(
        [
            f"累计样本：{total.get('n', '未提供')}；累计 LogLoss："
            f"{_number(model.get('log_loss'))}；累计 Brier：{_number(model.get('brier'))}。",
            "",
        ]
    )
    for league, values in sorted(probability.get("leagues", {}).items()):
        status = "已达成（原记分板标记）" if values.get("prospective_verified") else "证据不足"
        lines.append(f"- {_text(league)}：前瞻样本 {values['n']} / 200；{status}。")
    return lines


def _account_sections(ledger, summary, yesterday, repository):
    lines = [
        "## 虚拟账户（1.05 档）",
        "",
        f"来源：{_link('scoreboard/summary.json', repository)} accounts.1.05；"
        f"{_link('scoreboard/ledger.jsonl', repository)}。",
        "资金为虚拟资金；投入仅指已结注单，盈亏为记分板原返还减原已结投入；回报率照录原值。"
        "昨日注单指昨日生成或昨日结算，注额与 SP 均照录冻结值。",
        "",
        "| 账户 | 已结 / 投入 / 盈亏 / 回报率 | 当前资金 / 可用现金 | 昨日注单与结果 |",
        "| --- | --- | --- | --- |",
    ]
    accounts = (summary or {}).get("accounts", {}).get("1.05", {})
    for key, name in ACCOUNTS.items():
        values = accounts.get(key, {})
        tickets = []
        for ticket in ledger:
            if (
                ticket.get("record_type") != "ticket"
                or ticket["account"] != key
                or ticket["threshold"] != "1.05"
            ):
                continue
            settlement = ticket.get("settlement") or {}
            settled = settlement.get("settled_utc")
            if _day(ticket["decision_utc"]) != yesterday and (
                not settled or _day(settled) != yesterday
            ):
                continue
            legs = " × ".join(
                f"{_match(leg)} { {'h': '主胜', 'd': '平局', 'a': '客胜'}[leg['selection']] }"
                f" SP={_text(leg['sp'])}"
                for leg in ticket["legs"]
            )
            status = {"won": "中", "lost": "未中"}.get(settlement.get("status"), "待结")
            replay = "（历史补记）" if ticket.get("replayed") else ""
            tickets.append(
                f"{_text(ticket['record_id'])}{replay}：{legs}；"
                f"注额 {_number(ticket['stake'], 2)}；{status}；"
                f"返还 {_number(settlement.get('return'), 2)}；"
                f"盈亏 {_number(settlement.get('profit'), 2)}"
            )
        detail = "；".join(tickets) or ("无已归档的昨日注单" if summary else "尚无记分板")
        invested, returns = values.get("settled_stakes"), values.get("returns")
        profit = None if invested is None or returns is None else returns - invested
        lines.append(
            f"| {key} {_text(values.get('name', name))} | "
            f"已结 {values.get('settled', '未提供')} 注，投入 {_number(invested, 2)}，"
            f"盈亏 {format(profit, '+.2f') if profit is not None else '未提供'}，"
            f"回报率 {_number(values.get('roi'), 2, percent=True)} | "
            f"{_number(values.get('current_funds'), 2)} / "
            f"{_number(values.get('available_cash'), 2)} | {detail} |"
        )
    return lines + [""]


def _paper_sections(ledger, summary, pending, previous, at, repository, *, paused):
    day = _day(at)
    profit_line = (
        [_paper_profit_line(summary, old_model=True), ""]
        if has_goal_periods((summary or {}).get("formal_model_periods", {}))
        else []
    )
    if not paused:
        return [
            *_account_sections(ledger, summary, day - timedelta(days=1), repository),
            *profit_line,
            *pending_sections(pending, ledger, previous, at),
        ]
    lines = ["## 虚拟账户（1.05 档）", "", PAPER_PAUSE_NOTICE, "", *profit_line]
    tickets = [r for r in ledger if r.get("record_type") == "ticket" and r["threshold"] == "1.05"]
    for ticket in settled_on(tickets, day, as_of=at):
        settlement = ticket["settlement"]
        lines.append(
            f"- 今日结算：账户 {_text(ticket['account'])}，{_text(ticket['record_id'])}；"
            f"返还 {_number(settlement['return'], 2)}，盈亏 {_number(settlement['profit'], 2)}。"
        )
    active = {account: rows for account, rows in pending.items() if rows}
    if active:
        lines.extend(pending_sections(active, ledger, previous, at))
    return lines


def _stats_release_usage_line(stats):
    record = stats.get("release_usage") if isinstance(stats, dict) else None
    if isinstance(record, dict):
        tag, used = record.get("tag"), record.get("used")
        if (
            isinstance(tag, str)
            and tag.startswith("stats-raw-")
            and type(used) is int
            and 0 <= used <= RELEASE_ASSET_LIMIT
        ):
            try:
                validate_tag(tag)
            except ValueError:
                pass
            else:
                return f"- 技术附件库：`{tag}` 已用 {used} / {RELEASE_ASSET_LIMIT}。"
    return "- 技术附件库：缺失。"


def _anomaly_sections(
    feed,
    summary,
    quota,
    repository,
    coverage=None,
    *,
    goal_pricing=False,
    national=(),
    run_id=None,
    at=None,
):
    lines = [
        "## 异常与采集记录",
        "",
        f"来源：{_link('feed_manifest.json', repository)} collection。",
        "",
        *national,
    ]
    collection = daily_collection(feed.get("collection", {}))
    for source in ("jc", "fd", "fdorg", "apif"):
        record = collection.get(source, {})
        details = [record["reason"]] if record.get("reason") else []
        details.extend(record.get("errors", []))
        reason = "；".join(_text(detail) for detail in details) or "未记录原因"
        lines.append(
            f"- {source}：{_text(record.get('status'))}；疑似重复 "
            f"{_text(record.get('suspected_duplicates'))}；"
            f"单行拒收 {_text(record.get('rejected_rows'))}；{reason}。"
            + (
                f" 未绑定暂缓 {record['held_unbound']}（不计异常）。"
                if record.get("held_unbound")
                else ""
            )
        )
        if source == "apif" and run_id is not None and at is not None:
            doubts = _current_collection_record(record, run_id, at).get("score_doubts")
            if type(doubts) is int and doubts > 0:
                lines[-1] += f" 比分对不上 {doubts} 场，待核。"
    apif = collection.get("apif", {})
    # Legacy/manual archives can lack quota metadata; preserve the fallback's provenance.
    if quota:
        lines.append(
            f"- 配额快照来源：{_link('state/api_football_quota.json', repository)}；"
            f"UTC 日 {_text(quota.get('date_utc'))}（不是当前实时余额）。"
        )
    lines.append(
        f"- apif 配额剩余：{_text(apif.get('remaining_quota', quota.get('remaining')))}；"
        f"plan：{_text(apif.get('plan', quota.get('plan')))}；"
        f"limit_day：{_text(apif.get('limit_day', quota.get('limit_day')))}。"
    )
    lines.append(_stats_release_usage_line(collection.get("stats")))
    if not summary:
        lines.append("- 尚无记分板；结算、账户与门槛数字未提供，证据不足。")
    elif summary.get("audit", {}).get("result_corrections") or summary.get("audit", {}).get(
        "settlement_corrections"
    ):
        lines.append("- 记分板记录了赛果或结算更正，请查看原 summary.json 的 audit。")
    if coverage is not None:
        lines.extend(
            [
                "",
                "### 技术数据覆盖率",
                "",
                f"来源：{_link('state/stats_coverage.json', repository)}；"
                f"观测 UTC：{_text(coverage.get('observed_utc'))}。数字照录归档，不重算覆盖率。",
                "",
                "| 联赛 / 赛季 / 端点 / 阶段 | 应取 | 已取 | 有效 | 空值 | 失败 | 未支持 "
                "| captured 行数 |",
                "| --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for row in coverage["rows"]:
            scope = " / ".join(
                _text(row.get(key)) for key in ("league", "season", "endpoint", "phase")
            )
            counts = " | ".join(
                _text(row.get(key))
                for key in ("expected", "fetched", "valid", "null", "failed", "unsupported")
            )
            lines.append(f"| {scope} | {counts} | {_text(row.get('captured_rows'))} |")
        lines.append(
            "captured 按联赛季端点的存储行版本计数，同范围不同阶段不相加；旧快照未记录则显示缺失。"
        )
        injuries = coverage.get("injuries")
        if injuries is not None:
            lines.extend(
                [
                    "",
                    (
                        "伤停入库（存储版本数；逐场使用情况见赛前缺阵一览）："
                        if goal_pricing
                        else "伤停入库（存储版本数；不进入正式预测）："
                    ),
                    "",
                    "| captured | backfilled | 已关联 / 总行数 | 关联率 |",
                    "| --- | --- | --- | --- |",
                    f"| {_text(injuries.get('captured_rows'))} | "
                    f"{_text(injuries.get('backfilled_rows'))} | "
                    f"{_text(injuries.get('linked_rows'))} / {_text(injuries.get('total_rows'))} | "
                    f"{_text(injuries.get('linkage_rate'))} |",
                    "空接口或没有名单表示缺失，不能解读为没有伤停。",
                ]
            )
    lines.extend(["", "仅转述冻结数据；缺失不填零，门槛标记不授予 BET 权限。", ""])
    return lines


def _sales_catalog_with_backup(archive, feed, catalog, forecast_rows, at):
    from zucai.forecast_coverage import with_backup_catalog
    from zucai.jc_fixture_backup import STATE_FILE, visible_at
    from zucai.jc_fixture_backup import read_state as read_backup_state

    state = read_backup_state(archive) if STATE_FILE in feed["files"] else {}
    reconciled = [row for row in state.get("reconciled", []) if _instant(row["observed_utc"]) <= at]
    restored = {row["match_id"] for row in reconciled}
    replacement_reasons = {
        row["match_id"]: "官方赛程未确认在售，备用预测已退出当前展示"
        for row in reconciled
        if row.get("retained") is False
    }
    replacement_reasons.update(
        {
            row["match_id"]: "官方更正主客队或赛事后暂无一致的冻结预测"
            for row in reconciled
            if row.get("identity_changed") is True
        }
    )
    observed = [
        row
        for row in forecast_rows
        if row.get("jc_backup")
        and _instant(row["generated_utc"]) <= at
        and row["match_id"] not in restored
    ]
    historical = {
        row["match_id"]: row["jc_backup"]
        for row in sorted(observed, key=lambda row: _instant(row["generated_utc"]))
    }
    active = {
        **historical,
        **{
            match_id: row
            for match_id, row in state.get("active", {}).items()
            if visible_at(row, at)
        },
    }
    backup = feed.get("collection", {}).get("jc_backup") or {}
    gaps = (
        backup.get("gaps", [])
        if backup.get("observed_utc") and _instant(backup["observed_utc"]) <= at
        else []
    )
    if active or gaps:
        catalog = with_backup_catalog(catalog, active, gaps, at)
    return catalog, replacement_reasons


def _stats_reasons(codes):
    if not isinstance(codes, list):
        return []
    return sorted({code for code in codes if isinstance(code, str) and code in REASON_CODES})


def _current_collection_record(record, run_id, at):
    if not isinstance(record, dict) or record.get("run_id") != run_id:
        return {}
    try:
        observed = _instant(record.get("observed_utc"))
    except (TypeError, ValueError):
        return {}
    return record if observed <= at else {}


def _collection_states(collection):
    sources = {
        "jc": "竞彩",
        "fd": "football-data 英国站",
        "fdorg": "football-data.org",
        "apif": "API-Football",
    }
    states = {"complete": "完整", "partial": "不完整", "failure": "失败", "failed": "失败"}
    parts = []
    for key, label in sources.items():
        row = collection.get(key, {})
        status = row.get("status")
        text = states.get(status, "未记录")
        if status == "skipped":
            reason = row.get("reason") or "未记录原因"
            if reason == "本 UTC 自然周已成功采集全部已核验 FD 范围":
                reason = "本周已采齐"
            text = f"本班不采（{_text(reason)}）"
        parts.append(f"{label} {key}={text}")
    return " / ".join(parts)


def _archive_lines(note, label, run_id, at):
    """Only the retry's own digest announces recovery. A skipped step cannot clear it."""
    if not note or note["date_beijing"] != _day(at).isoformat():
        return [], False
    current = _current_collection_record(note, run_id, at)
    lines = []
    failed_now = False
    for failure in note["failures"]:
        observed = _instant(failure["observed_utc"])
        if observed > at or _day(observed) != _day(at):
            continue
        when = observed.astimezone(BEIJING).strftime("%H:%M")
        if note["recovered"]:
            if current:
                saved = _instant(current["observed_utc"]).astimezone(BEIJING).strftime("%H:%M")
                lines.append(f"技术统计采集：{label} {when} 那班没存上，{saved} 这班已补上。")
            continue
        this_run = failure["run_id"] == run_id
        failed_now |= this_run
        which = "这一班" if this_run else f"{when} 那班"
        lines.append(archive_failure_line(label, failure, which))
    if current and current["rejected_rows"]:
        lines.append(rejected_rows_line(label, current))
    return lines, failed_now


def _stats_collection_warnings(collection, report, *, run_id, at, tail=None):
    report = report if isinstance(report, dict) else {}
    injuries = _current_collection_record(report.get("daily_injuries"), run_id, at)
    statistics = _current_collection_record(report.get("daily_statistics"), run_id, at)
    injury_lines = daily_summary_lines(injuries, None)
    statistic_lines = daily_summary_lines(None, statistics)
    lines = [*injury_lines, *statistic_lines]
    if line := progress_line(report.get("stats_progress"), tail, at):
        lines.append(line)
    reported = {
        code
        for record, notes in ((injuries, injury_lines), (statistics, statistic_lines))
        if notes
        for code in _stats_reasons(record.get("reason_codes"))
    }
    for provider, label in (("apif", "API-Football"), ("fd", "FD")):
        note = report.get("daily_archives", {}).get(provider)
        archive_lines, failed_now = _archive_lines(note, label, run_id, at)
        lines.extend(archive_lines)
        if failed_now:
            continue
        row = (collection or {}).get(provider, {})
        status = {"failure": "失败", "failed": "失败", "partial": "不完整"}.get(row.get("status"))
        if status is None:
            continue
        try:
            codes = json.loads(row.get("reason_codes") or "[]")
        except (TypeError, ValueError):
            codes = []
        reasons = _stats_reasons(codes)
        if status == "不完整" and reasons:
            covered = reported.copy() if provider == "apif" else set()
            if _current_collection_record(note, run_id, at).get("rejected_rows"):
                covered.add("INGEST_REJECTED")
            reasons = [code for code in reasons if code not in covered]
            if not reasons:
                continue
        reason = "、".join(map(reason_label, reasons)) or reason_label("COLLECTION_FAILED")
        lines.append(f"技术统计采集：{label} {status}（{reason}）。")
    return lines


def _apif_subscription_warning(quota, at):
    try:
        expires = utc_stamp(quota.get("subscription_expires_utc"))
        observed = utc_stamp(quota.get("subscription_observed_utc"))
        expiry_day = _day(expires)
    except (ValueError, OverflowError):
        return None
    if observed > at:
        return None
    if expires <= at:
        return "接口订阅已到期"
    days = (expires - at).days
    if days < 7:
        return f"接口订阅还有 {days} 天到期（到期日 {expiry_day}）"
    return None


def _visible_apif_quota_drop(quota, at):
    recheck = quota.get("quota_drop_recheck")
    if not isinstance(recheck, dict) or recheck.get("date_utc") != at.date().isoformat():
        return None
    incident = recheck.get("incident")
    if not isinstance(incident, dict):
        return None
    stamp = incident.get("detected_utc")
    try:
        detected = utc_stamp(stamp)
    except ValueError:
        return None
    if detected > at or detected.date() != at.date():
        return None
    previous, header, used = (
        incident.get("previous_limit_day"),
        incident.get("header_limit_day"),
        incident.get("local_used"),
    )
    if type(header) is not int or header <= 0 or type(used) is not int or used < header:
        return None
    if previous is not None and (type(previous) is not int or previous <= header):
        return None

    latest = {}
    checked = detected
    events = recheck.get("events")
    if isinstance(events, list):
        for event in events:
            if not isinstance(event, dict) or event.get("detected_utc") != stamp:
                continue
            try:
                observed = utc_stamp(event.get("at_utc"))
            except ValueError:
                continue
            if checked <= observed <= at:
                latest, checked = event, observed
    return incident, latest, checked


def _apif_quota_drop_warning(incident, latest, checked):
    outcome = latest.get("outcome")
    limit = latest.get("limit_day")
    time = checked.astimezone(BEIJING).strftime("%H:%M")
    if outcome == "restored" and type(limit) is int and limit > 0:
        return f"接口额度 {time} 已恢复（复核结果 {limit:,} 次）。"

    header = incident["header_limit_day"]
    previous = incident.get("previous_limit_day")
    usual = f"（平时 {previous:,} 次）" if previous is not None else ""
    message = (
        f"接口额度：接口报每天只有 {header:,} 次{usual}，今天已用 {incident['local_used']:,} 次，"
    )
    if outcome == "confirmed_drop" and type(limit) is int and limit > 0:
        result = "仍是" if limit == header else "是"
        return f"{message}接口采集已停；上次复核 {time}，结果{result} {limit:,} 次。"
    if outcome == "status_failed":
        return f"{message}接口采集已停；上次复核 {time}，未能核实额度。"
    return f"{message}接口采集暂停，等待复核结果。"


def _apif_quota_warnings(quota, report, *, run_id, at):
    lines = []
    if subscription := _apif_subscription_warning(quota, at):
        lines.extend([subscription, ""])
    report = _current_collection_record(report, run_id, at)
    covered_limits = ()
    covered_previous = None
    if recheck := _visible_apif_quota_drop(quota, at):
        incident, latest, checked = recheck
        lines.extend([_apif_quota_drop_warning(incident, latest, checked), ""])
        if (
            latest.get("outcome") != "restored"
            and report
            and _instant(report["observed_utc"]) >= utc_stamp(incident["detected_utc"])
        ):
            covered_limits = (incident["header_limit_day"], latest.get("limit_day"))
            covered_previous = incident.get("previous_limit_day")
    drop = report.get("quota_limit_drop")
    if isinstance(drop, dict):
        previous, current = drop.get("previous"), drop.get("current")
        if (
            type(previous) is int
            and type(current) is int
            and 0 < current < previous
            and (previous != covered_previous or current not in covered_limits)
        ):
            lines.extend([f"接口每日额度由 {previous:,} 变为 {current:,}", ""])
    blocked = report.get("quota_blocked")
    if isinstance(blocked, dict):
        used, limit = blocked.get("used"), blocked.get("limit_day")
        if (
            type(used) is int
            and used >= 0
            and type(limit) is int
            and limit > 0
            and limit not in covered_limits
        ):
            requests = report.get("requests")
            partial = blocked.get("partial") is True or (type(requests) is int and requests > 0)
            capture = "未采集完整" if partial else "没有采集"
            lines.extend([f"接口数据本班{capture}：额度不足（已用 {used:,}，上限 {limit:,}）", ""])
    return lines


def generate(
    archive,
    out,
    *,
    now=None,
    run_id="local",
    repository=None,
    jc_sync_status=None,
    jc_sync_run_id=None,
    jc_publish_status=None,
    require_notified_history=False,
    watchdog_token=None,
    stats_collection=None,
    weekly_scorecard=None,
):
    """Return dated Markdown path; the only permitted in-archive output is daily/."""
    archive, out = Path(archive).absolute(), Path(out).absolute()
    for path in (archive, out):
        if any(part.is_symlink() for part in (path, *path.parents)):
            raise ValueError("摘要路径不允许符号链接")
    archive, out = archive.resolve(), out.resolve()
    if out.is_relative_to(archive) and out != archive / "daily":
        raise ValueError("归档内只允许写 daily/，不可覆盖输入")
    if repository:
        from zucai.digest_notify import validate_repository

        validate_repository(repository)
    at = _instant(now or datetime.now(UTC))
    today = _day(at)
    feed = archive_info(archive)
    originals = scan_originals(archive)
    manifest = verify_forecasts(archive, allow_unknown_odds_time=True)
    scored, ledger, summary, _ = read_state(archive)
    # Experimental scores share the append-only score file but never the original
    # yesterday totals, paper ledger or production evidence gates.
    scored = [r for r in scored if r.get("validation_status") != "experimental_unadopted"]
    from zucai.forecast_publication import publication_times
    from zucai.scoreboard.experimental import render_experiments
    from zucai.scoreboard.weekly import digest_card
    from zucai.season_refresh import directory_alerts
    from zucai.standings_weekly import digest as standings_digest

    pending_history = {}
    publications = publication_times(archive, manifest, pending=pending_history)
    collection = feed.get("collection", {})
    stats_warnings = _stats_collection_warnings(
        stats_collection,
        collection.get("stats"),
        run_id=run_id,
        at=at,
        tail=collection.get("stats_tail"),
    )
    experiment_details, experiment_warnings = experimental_activity(
        archive, manifest, at, publications=publications
    )
    batches, forecast_rows, formal_batches = [], [], []
    for run in (manifest or {}).get("runs", {}).values():
        for day, entry in run["forecasts"].items():
            if _instant(entry["generated_utc"]) <= at:
                path = entry["path"] + "/forecast.json"
                batch = load_frozen_batch(archive, entry, allow_unknown_odds_time=True)
                batch["predictions"] = formal_predictions(batch)
                context = formal_row_context(batch)
                formal_batches.append(
                    (path, dict(batch, goal_pricing_path=entry.get("goal_pricing_path")))
                )
                forecast_rows.extend(
                    {
                        **row,
                        **context,
                        **{
                            key: batch[key]
                            for key in ("batch_id", "generated_utc", "as_of_utc", "mode")
                        },
                        "published_utc": publications.get(path, {}).get("published_utc"),
                        "forecast_path": path,
                        "forecast_sha256": manifest["files"][path],
                    }
                    for row in batch["predictions"]
                )
                batch = jc_digest_batch(batch, spillover=day in run.get("jc_extra_dates", []))
                if batch is not None:
                    batches.append((day, path, batch))
    formal_batch, switch = formal_report_context(formal_batches, publications, at)
    selection = frozen_formal_model(formal_batch)
    goal_pricing = selection.name == GOAL_PRICING
    sfc_reports = published_reports(archive, at, pending_history=pending_history)
    sfc_frozen = sfc_prematch_rows(sfc_reports, at, by_model=True)
    result_matches = archived_matches(
        archive, feed, additional_ids={r["match_id"] for r in sfc_frozen.values()}
    )
    matches = {key: row for key, row in result_matches.items() if row["source"] == "jc"}
    # No rows known at the cutoff means no evidence, not a checked empty scope.
    # Only scoped_catalog below may produce [] after usable evidence was found.
    sales_catalog = audit_rows(archive, feed, "jc_catalog", at, all_shards=True)
    official_catalog = sales_catalog
    sales_catalog, backup_replacement_reasons = _sales_catalog_with_backup(
        archive, feed, sales_catalog, forecast_rows, at
    )
    national_header, national_anomalies = national_digest_lines(archive, feed, sales_catalog, at)
    display_batches = batches
    if backup_replacement_reasons:
        # Official identity corrections affect display after they become known.
        # The original prediction, even if no longer applicable, remains frozen.
        display_batches = [
            (
                day,
                path,
                dict(
                    batch,
                    predictions=[
                        row
                        for row in batch["predictions"]
                        if not (
                            row.get("jc_backup") and row["match_id"] in backup_replacement_reasons
                        )
                    ],
                ),
            )
            for day, path, batch in batches
        ]
    catalog = sales_catalog or None
    skipped = audit_rows(archive, feed, "jc_skipped", at, all_shards=True)
    kickoffs = {
        row["match_id"]: row["kickoff_utc"]
        for row in sorted(
            latest_catalog_rows(sales_catalog), key=lambda r: _instant(r["captured_utc"])
        )
        if not row.get("jc_backup_gap") and kickoff_day(row) is not None
    }
    current_batches = display_batches
    if switch or any(batch.get("formal_model") == GOAL_PRICING for _, batch in formal_batches):
        current_batches = [
            entry
            for entry in display_batches
            if frozen_formal_model(entry[2]) == selection
            and (stamp := publications.get(entry[1], {}).get("published_utc"))
            and _instant(stamp) <= at
        ]
    exclusions = frozen_exclusions(current_batches, at, kickoffs=kickoffs)
    if catalog is not None:
        from zucai.digest_context import scoped_catalog

        catalog = scoped_catalog(catalog, at)
        # Enrichment by exact archived ID only; never name matching.
        for row in catalog:
            if row["match_id"] in matches:
                matches[row["match_id"]].setdefault("business_date", row["business_date"])
    published_jc = {}
    latest, observations = frozen_rows(
        display_batches,
        matches,
        at,
        forecast_hashes=(manifest or {}).get("files", {}),
        publications=publications,
        kickoffs=kickoffs,
        published_jc=published_jc if current_batches is not display_batches else None,
    )
    current_latest = latest
    if current_batches is not display_batches:
        current_latest, _ = frozen_rows(
            current_batches,
            matches,
            at,
            forecast_hashes=manifest["files"],
            publications=publications,
            kickoffs=kickoffs,
        )
    from zucai.digest_context import prediction_window

    runs = list((manifest or {}).get("runs", {}).values())
    periods = formal_model_periods(runs, publications, at, with_times=True)

    summary = _published_score_view(archive, summary, scored, forecast_rows, runs, periods, at)
    window = prediction_window(current_batches, at, catalog)
    from zucai.digest_absences import section as absences_section
    from zucai.publication_history import publication_updates

    absences_lines, absences_hashes = absences_section(
        archive,
        at,
        manifest=manifest,
        publications=publications,
        latest=current_latest,
        planned_days=window["planned_dates"],
        batches=current_batches,
        kickoffs=kickoffs,
        spillover=window["spillover"],
    )
    research_lines, research_hashes = (
        ([], {}) if goal_pricing else web_research_section(archive, at, kickoffs=kickoffs)
    )
    sfc_lines = sfc_section(
        archive,
        feed,
        summary,
        at,
        lambda path: _link(path, repository),
        reports=sfc_reports,
        formal_model=selection,
        run_id=run_id if run_id != "local" else None,
    )
    history_updates = publication_updates(archive, pending_history)
    input_hashes = source_hashes(archive)
    watchdog = read_watchdog(at, repository, watchdog_token)
    if archive / "feed_manifest.json" in history_updates:
        input_hashes["feed_manifest.json"] = hashlib.sha256(
            history_updates[archive / "feed_manifest.json"]
        ).hexdigest()
    inputs = {
        **input_hashes,
        **({"web_research": research_hashes} if research_hashes else {}),
        **({"absences": absences_hashes} if absences_hashes else {}),
        **({"stats_collection": stats_warnings} if stats_warnings else {}),
        "jc_sync_status": jc_sync_status,
        "jc_sync_run_id": jc_sync_run_id,
        "jc_publish_status": jc_publish_status,
        "repository": repository,
        "require_notified_history": require_notified_history,
        "watchdog": watchdog,
    }
    previous, update, version_id = version_context(
        archive, out, today, at, run_id, inputs, require_notified=require_notified_history
    )
    from zucai.digest_context import observed_results
    from zucai.scoreboard.paper import account_statistics, profit_evidence, publication_view

    paper_forecasts = [
        {
            **row,
            **formal_row_context(batch),
            **{key: batch[key] for key in ("batch_id", "generated_utc", "as_of_utc", "mode")},
            "published_utc": publications.get(path, {}).get("published_utc"),
            "forecast_path": path,
            "forecast_sha256": (manifest or {}).get("files", {}).get(path),
        }
        for _, path, batch in batches
        for row in batch["predictions"]
    ]
    ledger, paper_audit = publication_view(paper_forecasts, observed_results(matches), ledger, at)
    if summary and paper_audit["filtered_in_memory"]:
        summary["accounts"] = account_statistics(ledger, at)
        summary["gates"] = dict(
            summary.get("gates", {}),
            simulated_profit_evidence=profit_evidence(summary["accounts"]["1.05"]["A"]),
        )
    pending = pending_tickets(ledger, at)
    from zucai.digest_parlay import section as parlay_section

    paper_run = max(
        (run for run in runs if _instant(run["generated_utc"]) <= at),
        key=lambda run: (_instant(run["generated_utc"]), run["run_id"]),
        default=formal_batch,
    )
    orders_paused = paper_orders_paused(paper_run) or paper_orders_paused(formal_batch)
    parlay_lines, parlay_pending, parlay_versions = parlay_section(
        archive,
        manifest,
        summary,
        at,
        repository,
        matches=matches,
        previous=previous,
        formal_run=formal_batch,
        orders_paused=orders_paused,
    )
    quota_path = "state/api_football_quota.json"
    quota = (
        json.loads(_path(archive, quota_path).read_bytes()) if quota_path in feed["files"] else {}
    )
    coverage_path = "state/stats_coverage.json"
    coverage = (
        json.loads(_path(archive, coverage_path).read_bytes())
        if coverage_path in feed["files"]
        else None
    )
    if coverage is not None and (
        not isinstance(coverage, dict)
        or coverage.get("version") != 1
        or not isinstance(coverage.get("rows"), list)
        or any(not isinstance(row, dict) for row in coverage["rows"])
    ):
        raise ValueError("技术覆盖率快照格式无效")
    collection = daily_collection(feed.get("collection", {}))
    states = _collection_states(collection)
    sheet = latest_coverage(
        archive,
        manifest,
        at,
        feed=feed,
        publications=publications,
        forecast_rows=forecast_rows,
        formal_model=selection,
    )
    coverage_header, coverage_lines = coverage_sections(sheet, repository, formal_only=goal_pricing)
    # Older runs may not have a coverage sheet. Never borrow the clock of a different run.
    frozen_at = formal_batch
    if sheet and sheet["coverage_as_of_utc"] == formal_batch.get("as_of_utc"):
        frozen_at = sheet
    earlier = earlier_model_rows(published_jc, current_latest, exclusions, frozen_at)
    if goal_pricing:
        experiment_lines = ["", "## 实验模型", "", "实验线在后台运行，成绩见每周成绩单。", ""]
        experiment_details = []
    else:
        experiment_lines = render_experiments(
            (summary or {}).get("experiments"), include_comparison=False
        ).splitlines()
        if experiment_details and not experiment_lines:
            experiment_lines = ["", "## 实验模型"]
    displayed_ids = set()
    training_run = (manifest or {}).get("runs", {}).get(run_id)
    pending_teams = []
    try:
        pending_teams = pending_name_lines(archive, feed, at, run_id=run_id, daily=True)
        team_summary, *team_details = team_lines(archive, feed, at, run_id=run_id)
    except Exception as exc:  # The rest of the report must still come out.
        LOG.error("新冒出来的队这一节没写成（%s：%s），别的照旧", type(exc).__name__, exc)
        team_summary, team_details = "新冒出来的队这一节没写成，别的照旧。", []
    weekly_lines = []
    if card := digest_card(archive, weekly_scorecard, today):
        weekly_lines.append(f"本周成绩单已出。{_link(card, repository)}")
    lines = [
        DISCLAIMER,
        f"<!-- zucai-daily:{today} -->",
        "",
        f"# 每日摘要 {today}（北京时间）",
        "",
        *weekly_lines,
        team_summary,
        *formal_fallback_lines(formal_batch if formal_batch else training_run),
        *_switch_lines(switch, formal_batch, today),
        *_hand_list_lines(archive, formal_batch, today),
        *national_header,
        watchdog_line(watchdog),
        "",
        *_apif_quota_warnings(quota, collection.get("apif"), run_id=run_id, at=at),
        *training_cup_exclusion_lines(training_run, at),
        *(
            [f"存档原件校验不符：{originals['mismatch_count']} 份。"]
            if originals["mismatch_count"]
            else []
        ),
        *training_failure_lines(training_run, at),
        *training_placeholder_lines(training_run, at),
        *stats_warnings,
        *([] if goal_pricing else experiment_warnings),
        *coverage_header,
        f"本日第 {update} 次更新；本次 run ID：{_text(run_id)}；摘要生成 UTC：{at.isoformat()}。",
        *header_lines(
            feed,
            latest,
            matches,
            at,
            run_id=run_id,
            jc_sync_status=jc_sync_status,
            jc_sync_run_id=jc_sync_run_id,
            jc_publish_status=jc_publish_status,
        ),
        f"采集状态：{states}。",
        daily_line(archive, feed, official_catalog, coverage, at),
        *directory_alerts(archive, feed, at),
        *(missed_date_lines(archive, at) if MISSED_DATES_FILE in feed["files"] else []),
        *pending_teams,
        *team_details,
        *([] if DAILY_FILE in feed["files"] else review_lines(archive, feed, today)),
        *filter(None, [standings_digest(archive, at)]),
        f"采集归档 UTC：{_text(feed.get('created_utc'))}；"
        f"记分板截点 UTC：{_text((summary or {}).get('as_of_utc'))}。",
        *digest_sizes.size_lines(archive),
        "缺失状态不推断为成功；以下均为已归档快照，不代表实时信息。",
        *daily_picks.section(archive, at, selection),
        *monthly_render.section(archive, at, repository),
        "",
        *coverage_lines,
        *jc_sales_day_section(
            sales_catalog,
            skipped,
            current_latest | earlier,
            exclusions,
            today,
            window=window,
            backup_replacement_reasons=backup_replacement_reasons,
            goal_pricing=goal_pricing,
        ),
        *_forecast_sections(
            current_batches,
            today,
            repository,
            now=at,
            matches=matches,
            displayed_ids=displayed_ids,
            latest=current_latest,
            kickoffs=kickoffs,
            exclusions=exclusions,
            runs=(manifest or {}).get("runs", {}),
            catalog=catalog,
            sfc_issues=archived_sfc_issues(archive, feed, at),
            marked=daily_picks.marked(archive, at),
        ),
        *absences_lines,
        *market_status_section(
            [
                row
                for day, _path, batch in current_batches
                if day == today.isoformat()
                for row in batch.get("predictions", [])
            ]
        ),
        *research_lines,
        *sfc_lines,
        *parlay_lines,
        *review_sections(
            latest,
            observations,
            matches,
            scored,
            summary,
            catalog,
            skipped,
            at,
            displayed_ids=displayed_ids,
            window=window,
            exclusions=exclusions,
            formal_periods=periods,
            sfc_upsets=sfc_known_outcomes(sfc_frozen, result_matches, at),
            upset_matches=result_matches,
            repository=repository,
        ),
        *_settlement_sections(
            scored,
            summary,
            batches,
            today - timedelta(days=1),
            repository,
            forecast_hashes=(manifest or {}).get("files", {}),
        ),
        *_paper_sections(ledger, summary, pending, previous, at, repository, paused=orders_paused),
        *experiment_lines,
        *experiment_details,
        *_anomaly_sections(
            feed,
            summary,
            quota,
            repository,
            coverage,
            goal_pricing=goal_pricing,
            national=national_anomalies,
            run_id=run_id,
            at=at,
        ),
        *(experiment_warnings if goal_pricing else []),
    ]
    text = "\n".join(lines)
    if "建议购买" in text or "推荐" in text:
        raise ValueError("来源文本含禁止的购买措辞，请检查原归档；未发布摘要")
    out.mkdir(parents=True, exist_ok=True)
    dated = _path(out, today.isoformat() + ".md")
    version_path = _path(out, f"{today}/{version_id}")
    version_markdown = version_path.with_suffix(version_path.suffix + ".md")
    version_json = version_path.with_suffix(version_path.suffix + ".json")
    receipt = {
        "schema_version": 1,
        "date": today.isoformat(),
        "run_id": run_id,
        "version_id": version_id,
        "generated_utc": at.isoformat(),
        "update_number": update,
        "inputs": inputs,
        "pending": pending,
        "parlay_pending": parlay_pending,
        "parlay_versions": parlay_versions,
        "previous_version": previous["version_id"] if previous else None,
        "markdown_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }
    content = {
        dated: text.encode("utf-8"),
        _path(out, "latest.md"): text.encode("utf-8"),
        version_markdown: text.encode("utf-8"),
        version_json: (
            json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        ).encode("utf-8"),
    }
    for path in (version_markdown, version_json):
        if path.exists() and path.read_bytes() != content[path]:
            raise ValueError("不可覆盖已有日报版本")
    content.update(history_updates)
    paths = list(content)
    backups = {path: path.read_bytes() if path.exists() else None for path in paths}
    directory_existed = version_path.parent.exists()
    try:
        for path in paths:
            path.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write(path, content[path])
    except BaseException:
        for path, raw in backups.items():
            if raw is None:
                path.unlink(missing_ok=True)
            else:
                _atomic_write(path, raw)
        if not directory_existed and version_path.parent.exists():
            version_path.parent.rmdir()
        raise
    LOG.info("摘要已生成：%s", paths[0])
    return paths[0]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path, help="daily 输出目录")
    parser.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", "local"))
    parser.add_argument("--repository", default=os.environ.get("GITHUB_REPOSITORY"))
    parser.add_argument("--jc-sync-status", choices=("success", "failure", "cancelled", "skipped"))
    parser.add_argument("--jc-sync-run-id")
    parser.add_argument(
        "--jc-publish-status", default=os.environ.get("SPORTTERY_PUBLISH_STATUS") or None
    )
    parser.add_argument("--require-notified-history", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        generate(
            args.archive,
            args.out,
            run_id=args.run_id,
            repository=args.repository,
            jc_sync_status=args.jc_sync_status,
            jc_sync_run_id=args.jc_sync_run_id,
            jc_publish_status=args.jc_publish_status,
            require_notified_history=args.require_notified_history,
            weekly_scorecard=os.environ.get("WEEKLY_SCORECARD") or None,
            watchdog_token=os.environ.get("GITHUB_TOKEN")
            if os.environ.get("GITHUB_ACTIONS") == "true"
            else None,
            stats_collection={
                key: {
                    "status": os.environ.get(f"STATS_{label}_STATUS"),
                    "reason_codes": os.environ.get(f"STATS_{label}_REASON_CODES"),
                }
                for key, label in (("apif", "APIF"), ("fd", "FD"))
            },
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        LOG.error("摘要未生成：%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
