"""Read frozen, as-of absence evidence for a standalone daily-report section."""

import hashlib
import json
import logging
from collections import Counter
from pathlib import Path
from urllib.parse import quote

from zucai.absences import (
    LISTED,
    MATCH_NOT_LISTED,
    NOT_MENTIONED,
    OTHER_SIDE_LISTED,
    SIDES,
    formal_used_roster,
    select_web_document,
    trusted,
    validate_apif_document,
    web_enable_time,
)
from zucai.digest_display import BEIJING, _day, _instant, _match, _text
from zucai.forecast_archive import _path
from zucai.formal_model import GOAL_PRICING, frozen_formal_model, model_uses_absences

LOG = logging.getLogger(__name__)
_DEFAULT = object()
REASONS = {
    "rows_restore_failed": "行表恢复失败",
    "fixture_identity_missing": "接口比赛身份缺失",
    "capture_receipt_missing": "缺少整页采集凭证",
    "ambiguous_capture_time": "整页采集时刻无法区分",
    "same_day_content_conflict": "同日有内容冲突的整页",
    "incomplete_capture": "整页采集或凭证不完整",
    "backfilled_not_known": "只有赛后回填记录",
    "capture_rows_missing": "凭证对应的名单行缺失",
    "ambiguous_player_status": "同一球员有冲突状态",
    "fixture_identity_ambiguous": "接口索引有多个对应场次",
    "fixture_identity_mismatch": "接口索引与比赛身份不符",
    "not_known_before_cutoff": "伤停记录在截点前不可知",
    "fixture_absent_from_capture": "页内没有本场",
    "empty_capture": "整页未列出任何场次",
    "team_absent_from_capture": "页内有本场但未列出该队",
    "unresolved_injury_identity": "伤停身份未能对应",
    "no_verified_list_before_cutoff": "截点前没有可用名单",
    "no_injury_source_for_league": "该联赛没有接口伤停来源",
    "read_time_team_identity_ambiguous": "接口球队编号对应不唯一",
    "read_time_team_identity_missing": "接口球队编号未对上",
    "read_time_fixture_ambiguous": "同页有多场符合条件",
    "read_time_kickoff_mismatch": "开球时间相差超过 3 小时",
    "read_time_identity_conflict": "伤停记录身份冲突",
    "read_time_unexpected_team": "接口场次出现第三支球队",
    "identity_not_confirmed": "联网来源未同时提及两队",
    "no_info": "联网来源未提及缺阵",
    "unparsed:no_valid_lines": "联网响应未解析出合格条目",
    "unparsed:truncated": "联网响应截断",
    "budget_exhausted": "联网预算已到上限",
}


def _reason(code):
    if code in REASONS:
        return REASONS[code]
    if code and code.startswith("provider_failed:"):
        return "联网接口请求失败"
    return "名单未通过采集证据检查"


def _json_bytes(archive, path):
    content = _path(archive, path).read_bytes()
    return json.loads(content), hashlib.sha256(content).hexdigest()


def _apif(archive, match, run, path, parent, publications, files, now, cache):
    if path is None:
        return None
    receipt = publications.get(path)
    if not receipt:
        return None
    try:
        published = _instant(receipt["published_utc"])
        if not published <= now or published >= _instant(match["kickoff_utc"]):
            return None
        cache_key = (path, match["batch_id"], match["as_of_utc"])
        if cache_key not in cache:
            document, sha = _json_bytes(archive, path)
            batch = {k: match[k] for k in ("batch_id", "as_of_utc")} | frozen_formal_model(
                parent
            ).fields()
            if "metric_profile" in parent:
                batch["metric_profile"] = parent["metric_profile"]
            if sha != files[path] or _instant(document["generated_utc"]) > published:
                return None
            cache[cache_key] = validate_apif_document(document, batch, run), sha
        document, sha = cache[cache_key]
        item = document["matches"].get(match["match_id"])
        if item is None:
            return None
        primary = publications.get(match["forecast_path"], {})
        # Older T148 files always said false. A shared publication identifies the original input.
        original = item["model_used"]
        if primary.get("commit") and receipt.get("commit"):
            original = (primary["commit"], primary.get("ref")) == (
                receipt["commit"],
                receipt.get("ref"),
            )
        return item, path, sha, original
    except (OSError, TypeError, ValueError, KeyError, AttributeError, OverflowError):
        LOG.warning("接口缺阵冻结件无法读取")
        return None


def _match_rows(latest, batches, publications, kickoffs, now, planned_days, spillover):
    selected = dict(latest)
    seen_days = set()
    for frozen_day, path, batch in sorted(
        batches,
        key=lambda entry: (_instant(entry[2]["generated_utc"]), entry[2]["batch_id"]),
        reverse=True,
    ):
        if frozen_day in seen_days or batch.get("input", {}).get("scope") == "sfc_only":
            continue
        receipt = publications.get(path)
        if not receipt or _instant(receipt["published_utc"]) > now:
            continue
        seen_days.add(frozen_day)
        for row in batch["predictions"]:
            match_id = row["match_id"]
            if (
                match_id in selected
                or row["status"] != "excluded"
                or row.get("sfc_only")
                or not row.get("kickoff_utc")
            ):
                continue
            kickoff = _instant(kickoffs.get(match_id, row["kickoff_utc"]))
            if _instant(receipt["published_utc"]) <= now < kickoff:
                selected[match_id] = {
                    **row,
                    "kickoff_utc": kickoff,
                    "forecast_path": path,
                    "batch_id": batch["batch_id"],
                    "as_of_utc": batch["as_of_utc"],
                }
    rows = []
    for row in selected.values():
        kickoff = _instant(row["kickoff_utc"])
        day = _day(kickoff).isoformat()
        if (
            day in planned_days
            and kickoff > now
            and (day not in spillover or row["match_id"] in spillover[day])
        ):
            rows.append(row)
    return sorted(rows, key=lambda row: (_instant(row["kickoff_utc"]), row["match_id"]))


def _listed(source, side):
    return source is not None and source[side]["status"] == LISTED


def _elapsed(captured, cutoff):
    total = int((_instant(cutoff) - _instant(captured)).total_seconds() // 60)
    hours, minutes = divmod(total, 60)
    parts = [f"{hours} 小时"] if hours else []
    if minutes or not hours:
        parts.append(f"{minutes} 分钟")
    clock = _instant(captured).astimezone(BEIJING).strftime("%m-%d %H:%M")
    return f"{clock}（北京，距截点 {' '.join(parts)}）"


def _side_display(side_data, *, web=False):
    if side_data is None:
        return "未取得：没有冻结名单"
    status = side_data["status"]
    if status != LISTED:
        reason = (
            status
            if status in {OTHER_SIDE_LISTED, MATCH_NOT_LISTED, NOT_MENTIONED}
            else _reason(side_data["reason_code"])
        )
        return f"未取得：{reason}"
    records = [
        row
        for row in side_data["records"]
        if row["status"] == "确定缺阵" and (not web or trusted(row))
    ]
    names = list(dict.fromkeys(_text(row["player_name"] or row["player_id"]) for row in records))
    n = side_data["missing_n"]
    if not names:
        return "该页已列出球员，确定缺阵 0 人"
    body = "、".join(names[:8])
    return f"{body} 等 {n} 人" if n > 8 else body


def _sources(match, apif, web, uses_web):
    cutoff = match["as_of_utc"]
    sources = []
    if apif is not None and apif["page"]:
        sources.append("接口 " + _elapsed(apif["page"]["collected_utc"], cutoff))
    if web is not None and uses_web:
        links = sorted(
            {
                url
                for side in SIDES
                if not _listed(apif, side)
                for person in web[side]["records"]
                if trusted(person)
                for url in person["evidence"]
            }
        )
        citations = " ".join(
            f"[{i}]({quote(url, safe=':/?&=%#@+[],;!~')})" for i, url in enumerate(links, 1)
        )
        sources.append(
            f"联网，来源提及 {_elapsed(web['collected_utc'], cutoff)} {citations}".strip()
        )
    return " / ".join(sources) or "—"


def _model_note(formal, match, apif, web, original):
    if formal.name != GOAL_PRICING:
        return "未计入（正式模型不读伤停）"
    if match.get("status") == "excluded":
        return f"未计入（本场未生成正式预测：{_text(match['reason'])}）"
    if not model_uses_absences(formal):
        return "未计入（这个版本不带伤停）"
    if original and formal_used_roster(formal, match, apif):
        changes = []
        for side in SIDES:
            after = match["team_strengths"][f"{side}_expected_goals"]
            before = after - match["absences"][side]["expected_goals_delta"]
            changes.append(f"{before:.2f}→{after:.2f}")
        return f"已计入：主队预期进球 {changes[0]}，客队 {changes[1]}"
    if any(_listed(apif, side) for side in SIDES):
        return "未计入（这份接口名单未用于本场正式预测）"
    if any(_listed(web, side) for side in SIDES):
        return "未计入（联网名单还没过对照门槛）"
    if (match.get("absences") or {}).get("reason") == "没查到名单，未调整":
        return "没查到名单，未调整"
    return "未计入（缺少与本场正式预测对应的接口名单）"


def _render_row(match, apif, web, model_note):
    numbers, names, uses_web = [], [], False
    for side in SIDES:
        use_web = not _listed(apif, side) and _listed(web, side)
        uses_web |= use_web
        doc = web if use_web else apif if apif is not None else web
        side_data = doc[side] if doc is not None else None
        names.append(_side_display(side_data, web=use_web))
        count = side_data["questionable_n"] if side_data else None
        numbers.append(str(count) if count is not None else "未取得")
    number = _text(match["jc_num"]) if match.get("jc_num") else "—"
    return (
        f"| {number} | {_match(match)} | {names[0]} | {names[1]} | "
        f"主 {numbers[0]} / 客 {numbers[1]} | {_sources(match, apif, web, uses_web)} | "
        f"{model_note} |"
    )


def section(
    archive,
    now,
    *,
    manifest,
    publications,
    latest,
    planned_days,
    batches=(),
    kickoffs=None,
    spillover=None,
    web_enabled_at=_DEFAULT,
):
    """Render the selected matches and return exact hashes of their roster evidence."""
    archive = Path(archive)
    now = _instant(now)
    enabled = (
        web_enable_time()
        if web_enabled_at is _DEFAULT
        else (_instant(web_enabled_at) if web_enabled_at is not None else None)
    )
    manifest = manifest or {}
    entries = {
        entry["path"] + "/forecast.json": (run_id, entry.get("absences_path"), run)
        for run_id, run in manifest.get("runs", {}).items()
        for entry in run["forecasts"].values()
    }
    batches = tuple(batches)
    parents = {path: batch for _, path, batch in batches}
    rows, cache, hashes, unavailable = [], {}, {}, Counter()
    has_goal_rows = False
    api_n = web_n = both_n = 0
    for match in _match_rows(
        latest, batches, publications, kickoffs or {}, now, planned_days, spillover or {}
    ):
        path = match["forecast_path"]
        run_id, absence_path, run = entries.get(path, (None, None, {}))
        parent = parents.get(path, run)
        formal = frozen_formal_model(parent)
        has_goal_rows |= formal.name == GOAL_PRICING
        apif = _apif(
            archive,
            match,
            run_id,
            absence_path,
            parent,
            publications,
            manifest.get("files", {}),
            now,
            cache,
        )
        try:
            web, _ = select_web_document(
                archive, match["match_id"], match["kickoff_utc"], match["as_of_utc"], enabled
            )
        except (ValueError, OSError):
            LOG.warning("联网缺阵冻结件无法读取")
            web = None
        for item in (apif, web):
            if item is not None:
                hashes[item[1]] = item[2]
        a, w = (apif[0] if apif else None), (web[0] if web else None)
        has_api = any(_listed(a, side) for side in SIDES)
        has_web = any(_listed(w, side) for side in SIDES)
        api_n += has_api
        web_n += has_web
        both_n += has_api and has_web
        if not has_api and not has_web:
            reasons = {
                _reason(item[side]["reason_code"])
                for item in (a, w)
                if item is not None
                for side in SIDES
                if item[side]["reason_code"]
            }
            unavailable[
                "、".join(sorted(reasons)) or ("没有冻结名单" if not a and not w else "来源未提及")
            ] += 1
        note = _model_note(formal, match, a, w, apif is not None and apif[3])
        rows.append(_render_row(match, a, w, note))
    if not hashes and not has_goal_rows:
        return [], {}
    n = sum(unavailable.values())
    details = "，".join(f"{key} {count} 场" for key, count in sorted(unavailable.items()))
    if has_goal_rows:
        summary = (
            f"{len(rows)} 场：接口和联网都取得 {both_n} 场，只有接口 {api_n - both_n} 场，"
            f"只有联网 {web_n - both_n} 场，都没取得 {n} 场"
        )
    else:
        summary = f"{len(rows)} 场中接口取得 {api_n} 场，联网取得 {web_n} 场，未取得 {n} 场"
    if details:
        summary += f"（{details}）"
    model_label = "正式模型" if has_goal_rows else "球队模型"
    return [
        "## 赛前缺阵一览",
        "",
        summary + "。",
        "",
        "| 竞彩编号 | 对阵 | 主队缺阵名单 | 客队缺阵名单 | 存疑人数 |"
        f" 来源与采集时间 | {model_label}是否计入 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
        *rows,
        "",
    ], hashes
