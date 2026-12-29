"""Read-only SFC section for the daily digest."""

from datetime import timedelta

from zucai.digest_context import archived_sfc_issues
from zucai.formal_model import GOAL_PRICING, frozen_formal_model
from zucai.identity_pending import pending_label
from zucai.prediction_disclosure import prior_footnote, prior_label
from zucai.report.render import BEIJING, _beijing, _md, _percent, _timestamp
from zucai.report.sfc import (
    OPTIONS,
    _unmapped_reason,
    bridge_decisions,
    bridge_notice,
    disclosed_rows,
    fixture_lineup,
    hit_line,
    own_fixture_note,
    pick_nine_diagnostics,
    pick_nine_multi_lines,
    requires_frozen_lineup,
    unconfirmed_mapping_status,
)
from zucai.scoreboard.sfc import prior_group_text, read_settled
from zucai.sfc_okooo_names import is_okooo
from zucai.sfc_publication import deadline_message, deadline_status, resolve_publications
from zucai.sfc_reports import read_reports
from zucai.sfc_sequence import known_official, period_windows, sequence, verification_at
from zucai.sources.sfc import carried_sources
from zucai.upset import cell as upset_cell

_TEAM_SIDES = {"home": "主队", "away": "客队"}
_LINEUP_CONFLICT = (
    "官方公告和{source}的场序或主客队不一致。因此本期不展示单选、复式和任九，等两边核对一致后恢复。"
)


def published_reports(archive, now, *, pending_history=None):
    return resolve_publications(
        archive,
        read_reports(archive, include_unconfirmed=True),
        now=now,
        pending_history=pending_history,
    )


def section(
    archive,
    feed,
    summary,
    now,
    link,
    *,
    pending_history=None,
    reports=None,
    run_id=None,
    formal_model=None,
):
    if reports is None:
        reports = published_reports(archive, now, pending_history=pending_history)
    settled, _ = read_settled(archive, summary)
    states = archived_sfc_issues(archive, feed, now)
    collected = feed.get("collection", {}).get("sfc") or {}
    decisions = bridge_decisions(collected, now)
    pending_short_names = _pending_short_name_lines(collected, now, run_id)
    if collected.get("official_checked_at") and _timestamp(collected["official_checked_at"]) <= now:
        # The run status describes the due period. The root can be a different
        # period, with its own decision about whether to use the archived check.
        partial = collected.get("status") == "partial"
        states = [
            (name, {**issue, "official_verification": _incomplete_check(issue, collected, now)})
            if decisions.get(issue["issue_no"], "kept" if partial else None) == "kept"
            else (name, issue)
            for name, issue in states
        ]
    by_number = {issue["issue_no"]: (name, issue) for name, issue in states}
    schedule = collected.get("official_schedule", {})
    windows = period_windows([issue for _, issue in states], schedule, now)
    state = sequence(windows.values(), now)
    chosen = state["current"] or state["last_closed"]
    if chosen is None and windows and not state["announced"]:
        # Legacy snapshots can be missing the third-party deadline.
        chosen = max(by_number, key=int, default=None)
    lines = ["## 14 场胜负彩", ""]
    if collected:
        lines += [
            f"采集状态：{_md(collected.get('status', '未记录'))}；"
            + "；".join(_md(e) for e in collected.get("errors", [])),
            "",
        ]
    for number, decision in decisions.items():
        lines += [f"第{_md(number)}期，{bridge_notice(decision)}", ""]
    skipped_match_nums = collected.get("bridge_skipped_match_nums") or []
    observed_at = collected.get("observed_utc")
    if skipped_match_nums and (not observed_at or _timestamp(observed_at) <= now):
        labels = "、".join(_md(number) for number in skipped_match_nums)
        lines += [f"对照页有 {len(skipped_match_nums)} 场没有编号，已跳过：{labels}", ""]
    if collected.get("official_error"):
        visible_source = by_number.get(chosen, (None, {}))[1].get("source_url")
        label = "澳客" if is_okooo(visible_source) else "500网"
        lines += [
            f"官方公告采集待核：{_md(collected['official_error'])}；第三方来源：{label}。",
            "",
        ]
    backup = collected.get("okooo") or {}
    if backup.get("status") == "unavailable":
        lines.append(f"本班澳客不可用：{_md(backup.get('reason') or '未记录原因')}。")
        if number := backup.get("issue_no"):
            if number == chosen and number in by_number:
                lines.append(f"第 {_md(number)} 期继续展示已归档名单。")
            elif number not in by_number:
                lines.append(f"第 {_md(number)} 期未取得完整名单。")
        lines.append("")
    if not windows:
        lines.extend(_pending_lines(collected, now))
        announced = [
            number
            for number, notice in schedule.items()
            if notice.get("observed_utc") and _timestamp(notice["observed_utc"]) <= now
        ]
        if announced:
            return lines + [
                "官方已公布期号 "
                + "、".join(sorted(announced))
                + "。开售与停售时间待核，尚无法确定当前展示期。",
                "",
                *pending_short_names,
            ]
        return lines + ["尚无已归档期次。", "", *pending_short_names]
    if chosen is None:
        if state["announced"]:
            first = state["announced"][0]
            return lines + [
                f"官方已公布第 {first} 期，尚未开售；北京时间 "
                f"{_beijing(windows[first]['sale_start_utc'])} 开售。",
                "",
                *pending_short_names,
            ]
        return lines + ["尚无已归档期次。", "", *pending_short_names]
    if chosen not in by_number:
        reused = chosen in (collected or {}).get("official_reused_schedule", ())
        notice_label = (
            "上次官方公告停售"
            if reused or (collected or {}).get("official_unavailable")
            else "官方公告停售"
        )
        return lines + [
            f"期号：{chosen}；{notice_label}：{_beijing(windows[chosen]['sale_end_utc'])}"
            "（北京时间）。第三方场次快照待采集，官方核对：待核。",
            *_pending_lines(schedule.get(chosen, {}), now),
            "",
            *pending_short_names,
        ]
    name, issue = by_number[chosen]
    if state["current"] is None and state["expected"]:
        next_no = state["expected"][0]
        if next_no in state["announced"]:
            lines += [
                f"下一期 {next_no} 官方已公布，北京时间 "
                f"{_beijing(windows[next_no]['sale_start_utc'])} 开售。",
                "",
            ]
        else:
            lines += [
                f"上一期 {chosen} 已截止。按顺序下一期是 {next_no}，还没有抓到"
                "（来源尚未公布，或本班采集未成功）；抓到后在这里展示。",
                "",
            ]
    pick_nine_settled = (summary or {}).get("sfc", {}).get("pick_nine_multi", {})
    lines.extend(
        _issue_lines(
            name,
            issue,
            reports,
            settled,
            now,
            link,
            pick_nine_settled=pick_nine_settled,
            formal_model=formal_model,
        )
    )
    return lines + pending_short_names


def _pending_short_name_lines(collected, now, run_id):
    observations = collected.get("pending_short_names")
    if not observations or (run_id is not None and collected.get("run_id", run_id) != run_id):
        return []
    observed = collected.get("observed_utc")
    if observed and _timestamp(observed) > now:
        return []
    pending = [entry for entry in observations if _timestamp(entry["observed_utc"]) <= now]
    if not pending:
        return []
    names = {(entry["provider_team_id"], entry["listed_name"]) for entry in pending}
    fixtures = {(entry["issue_no"], entry["seq"]) for entry in pending}
    return [f"还有 {len(names)} 个简称没批准，{len(fixtures)} 场因此没对上。", ""]


def _pending_lines(evidence, now):
    return [
        f"待核调整公告：{_md(entry['source_url'])}；首次发现："
        f"{_beijing(entry['first_observed_utc'])}（北京时间）；首次读取失败：{_md(entry['reason'])}。"
        for entry in evidence.get("pending_amendments", ())
        if _timestamp(entry.get("failed_at_utc", entry["first_observed_utc"])) <= now
    ]


def _incomplete_check(issue, collected, now):
    previous = verification_at(issue.get("official_verification"), now)
    okooo = is_okooo(issue.get("source_url"))
    if (
        okooo
        and previous
        and _timestamp(previous["checked_at"]) >= _timestamp(collected["official_checked_at"])
    ):
        return previous
    check = dict(
        status="pending",
        reason="本班第三方采集未完成，使用已归档快照。",
        checked_at=collected["official_checked_at"],
        official={},
    )
    if okooo:
        # A failed refresh cannot clear a lineup conflict on the retained snapshot.
        conflicts = [
            row
            for row in previous.get("differences", ())
            if row.get("status") == "conflict" and row.get("field") in {"home", "away", "seq"}
        ]
        if conflicts:
            check["differences"] = conflicts
            check["reason"] += "已归档对阵冲突仍待重新核对。"
    number = issue["issue_no"]
    notice = collected.get("official_schedule", {}).get(number, {})
    if notice.get("pending_amendments"):
        check["pending_amendments"] = notice["pending_amendments"]
    if collected.get("official_unavailable") or number in collected.get(
        "official_reused_schedule", ()
    ):
        check["last_known_official"] = notice or known_official(previous)
    else:
        check["official"] = notice
    return check


def not_yet_note(rows, end, now, *, from_okooo=False):
    """Say plainly when a period on sale simply has not reached its forecast day.

    Forecasts are frozen for fixtures of the current and the next Beijing day only, so a
    period whose fixtures are further away shows no probability yet. That is a matter of
    timing, not a fault; without this line the empty table reads like one.
    """
    if (
        not end
        or _timestamp(end) <= now
        or not rows
        or any(
            r.get("probabilities")
            or not r.get("kickoff_utc")
            or r.get("kickoff_basis") == "placeholder"
            for r in rows
        )
    ):
        return None
    first = min(_timestamp(r["kickoff_utc"]) for r in rows).astimezone(BEIJING)
    earliest = first.date() - timedelta(days=1)
    if now.astimezone(BEIJING).date() >= earliest:
        return None
    note = (
        f"本期还没到出预测的时候：最早一场在北京时间 {first:%m-%d %H:%M} 开球，"
        f"预测只对当天和次日的比赛生成，最早在 {earliest:%m-%d} 的日报里给出。"
    )
    if not from_okooo:
        note += (
            "表中「未映射」的场次，要等竞彩名单列出这场、或者库里有同一场比赛的其他来源记录，"
            "才能对上；「无模型」是这项赛事还没有模型。"
        )
    return note


def _conflict_line(difference, official_end, provider_end, provider):
    field = difference.get("field")
    if field == "sale_end_utc":
        # Older records can flag a difference without storing both values on the row.
        official = _beijing(difference.get("official", official_end))
        reported = _beijing(difference.get("provider", provider_end))
        return f"- 停售时间（北京时间）：官方公告写『{official}』，{provider}写『{reported}』。"
    label = "场序" if field == "seq" else _TEAM_SIDES.get(field, _md(field))
    if (seq := difference.get("seq")) is not None:
        label = f"第 {_md(seq)} 场{label}"
    line = (
        f"- {label}：官方公告写『{_md(difference.get('official'))}』，"
        f"{provider}写『{_md(difference.get('provider'))}』"
    )
    side = _TEAM_SIDES.get(difference.get("official_side"))
    if side and (seq := difference.get("official_seq")) is not None:
        line += f"；公告里这支队在第 {_md(seq)} 场{side}"
    return line + "。"


def _pick_nine_score_line(settled, number, path, report, now, link):
    visible = {
        issue: record
        for issue, record in settled.items()
        if type(record.get("all_hit")) is bool and _timestamp(record["settled_utc"]) <= now
    }
    current = visible.get(number)
    paths = set()
    if path and report:
        paths = {path + "/sfc.json"}
        if evidence := report.get("publication_evidence"):
            paths.add(evidence["candidate_path"])
    if current and paths.intersection((current["report_path"], current.get("candidate_path"))):
        chosen = number
    else:
        chosen = max((issue for issue in visible if issue < number), default=None)
    if chosen:
        record = visible[chosen]
        result = "9 场全中" if record["all_hit"] else "未全中"
        return f"任九复式复盘 第 {chosen} 期 {result}。来源 {link(record['report_path'])}。"
    return None


def _issue_lines(
    name, issue, reports, settled, now, link, *, pick_nine_settled=None, formal_model=None
):
    number = issue["issue_no"]
    check = verification_at(issue.get("official_verification"), now)
    okooo = is_okooo(issue.get("source_url"))
    provider = "澳客" if okooo else "500 网"
    official = known_official(check)
    provider_end = issue["sale_end_utc"]
    end = official.get("sale_end_utc") or provider_end
    choices = [
        (path, dict(r))
        for path, r in reports
        if r["issue_no"] == number and _timestamp(r["generated_utc"]) <= now
    ]
    latest_frozen = max(
        choices, key=lambda item: (_timestamp(item[1]["generated_utc"]), item[0]), default=None
    )
    choices = [
        (path, report)
        for path, report in choices
        if is_okooo((report.get("source") or {}).get("url")) == okooo
    ]
    source_choices = choices
    if requires_frozen_lineup(issue, check, end, now):
        # Once the sale has closed, a match flagged as ended is not a lineup change.
        include_state = not end or _timestamp(end) > now
        current = fixture_lineup(issue["snapshot"], include_state=include_state)
        choices = [
            (path, report)
            for path, report in choices
            if fixture_lineup(report["rows"], include_state=include_state) == current
        ]
    awaiting_formal = False
    if formal_model is not None and (not end or _timestamp(end) > now):
        matching = [
            (path, report)
            for path, report in choices
            if frozen_formal_model(report.get("forecast_batch", {})) == formal_model
        ]
        awaiting_formal = bool(choices and not matching)
        choices = matching
    differences = check.get("differences", [])
    conflicts = [d for d in differences if d.get("status") == "conflict"]
    # A stale third-party lineup cannot certify a current set of official selections.
    lineup_conflict = any(d.get("field") in {"home", "away", "seq"} for d in conflicts)
    lineup_reason = _LINEUP_CONFLICT.format(source=provider if okooo else " 500 网")
    if lineup_conflict:
        choices = []
    conflict_lines = (
        [
            "",
            *(
                _conflict_line(d, official.get("sale_end_utc"), provider_end, provider)
                for d in conflicts
            ),
            "",
        ]
        if conflicts
        else []
    )
    if lineup_conflict:
        conflict_lines.extend([lineup_reason, ""])
    timely = [
        (path, report)
        for path, report in choices
        if report["sale_state"] == "published_before_deadline"
        and deadline_status(end, report.get("published_utc")) == "published_before_deadline"
    ]
    path, report = (
        max(timely or choices, key=lambda item: (_timestamp(item[1]["generated_utc"]), item[0]))
        if choices
        else (None, None)
    )
    state = "截止未知" if not end else "已截止" if _timestamp(end) <= now else "未截止"
    deadline = _beijing(end) if end else "未知"
    eligible = bool(timely)
    publication = report or dict(
        sale_state="deadline_unconfirmed", generated_utc=None, published_utc=None, sale_end_utc=end
    )
    if report and report["sale_state"] == "published_before_deadline" and not eligible:
        publication = {
            **report,
            "sale_end_utc": end,
            "sale_state": deadline_status(end, report.get("published_utc")),
        }
    published = _beijing(publication["published_utc"]) if publication["published_utc"] else "未知"
    deadline_source = "官方公告停售" if official.get("sale_end_utc") else "第三方所报截止"
    if check.get("last_known_official"):
        deadline_source = "上次官方公告停售" if official.get("sale_end_utc") else deadline_source
    official_label = {"verified": "已核对", "pending": "待核", "conflict": "冲突"}
    checked = _beijing(check["checked_at"]) if check else None
    frozen_status = (report or {}).get("source", {}).get("official_verification", {}).get("status")
    if report:
        report_line = f"报告生成：{_beijing(report['generated_utc'])}（北京时间）。"
        batch = report.get("forecast_batch", {})
        if batch.get("formal_model") == GOAL_PRICING:
            report_line += (
                f"本期预测来自进球定价（实验，版本 {_md(batch['formal_model_version'])}）。"
            )
    elif latest_frozen:
        frozen_url = (latest_frozen[1].get("source") or {}).get("url")
        if awaiting_formal and not lineup_conflict:
            detail = "本期尚无当前正式模型版本的冻结报告，暂列场次。"
        elif is_okooo(frozen_url) != okooo:
            detail = "当前名单来源与此前冻结报告不同，本期尚无同来源冻结报告。"
        else:
            detail = "场次或主客对阵存在差异，当前展示采用第三方场次快照；"
        report_line = detail + f"历史冻结报告见{link(latest_frozen[0] + '/sfc.json')}。"
    else:
        report_line = "尚无当日冻结报告。"
    rows = disclosed_rows(report) if report else issue["snapshot"]
    backup_note = "本期名单来自备用来源澳客。"
    if okooo and (count := len(carried_sources(rows))):
        backup_note = f"本期名单来自备用来源澳客，其中 {count} 场沿用 500 网上一班的对应。"
    lines = [
        f"期号：{number}；{deadline_source}：{deadline}（北京时间，{state}）。",
        *([backup_note] if okooo else []),
        f"官方核对：{official_label.get(check.get('status'), '待核')}。"
        + _md(check.get("reason") or "本期归档只有第三方来源，尚无官方核对记录。"),
        *_pending_lines(check, now),
        *(
            [f"公告开售：{_beijing(official['sale_start_utc'])}（北京时间）。"]
            if official.get("sale_start_utc")
            else []
        ),
        *(
            [f"本次核对：{checked}（北京时间）；第三方来源：{provider.replace(' ', '')}。"]
            if checked
            else []
        ),
        *(
            [
                f"公告来源：{_md(official['source_url'])}；"
                f"公告版本：{_md(official.get('published_at'))}。"
            ]
            if official.get("source_url")
            else []
        ),
        *(
            [f"第三方所报截止：{_beijing(provider_end)}（北京时间）。"]
            if official.get("sale_end_utc")
            else []
        ),
        *([f"核对差异 {len(differences)} 项，逐场记录见{link(name)}。"] if differences else []),
        *conflict_lines,
        f"来源：{link(path + '/sfc.json') if report else link(name)}；仅作诊断，BET 禁用。",
        report_line,
        *(
            [f"报告冻结时的官方核对：{official_label.get(frozen_status, '待核')}。"]
            if report and check
            else []
        ),
        *(
            [deadline_message(publication) + "。", f"存好时间：{published}（北京时间）。"]
            if not lineup_conflict
            else []
        ),
        "",
        *(
            [
                "| 序号 | 对阵 | 北京开球 | 主胜 | 平 | 客胜 | 单选首项 | 复式项 | 状态 | 爆冷 |",
                "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
            if eligible
            else ["| 序号 | 对阵 | 北京开球 | 状态 |", "| --- | --- | --- | --- |"]
        ),
    ]
    for row in sorted(rows, key=lambda r: r["seq"]):
        p = row.get("probabilities") or {}
        selection = row.get("selection") or (list("hda") if not p else [])
        reason = row.get("reason") or ("模型诊断" if p else "尚无冻结概率")
        if row.get("jc_sale_status") == "not_yet_on_sale":
            reason += "；竞彩未开售"
        note = prior_label(row)
        if note:
            reason += f"；{note}"
        if note := pending_label(row):
            reason += f"；{note}"
        if not p:
            if row.get("match_id") is None:
                if not reason.startswith("未映射："):
                    reason = "未映射：" + (
                        _unmapped_reason(row, row.get("reason") or row.get("mapping"))
                        if okooo
                        else reason
                    )
            elif not reason.startswith("无模型"):
                reason = "无模型：" + reason
        kickoff = _beijing(row.get("kickoff_utc"))
        if row.get("kickoff_basis") == "placeholder":
            kickoff += "（占位开球时间，待核实）"
        values = [
            row["seq"],
            f"{row['home']} VS {row['away']}",
            kickoff,
            *(
                [
                    *[_percent(p.get(k)) for k in "hda"],
                    OPTIONS.get(row.get("top_outcome"), "—"),
                    "+".join(OPTIONS[k] for k in selection) or "—",
                    reason,
                    upset_cell(row, sfc=True),
                ]
                if eligible
                else [
                    reason
                    if okooo and row.get("match_id") is None
                    else unconfirmed_mapping_status(row)
                ]
            ),
        ]
        lines.append("| " + " | ".join(_md(value) for value in values) + " |")
    combo = report["combo"] if eligible else None
    lines += [""]
    forecast = [row for row in rows if row.get("probabilities")] if eligible else []
    if forecast:
        scope = "14 场" if len(forecast) == 14 else f"有预测的 {len(forecast)} 场"
        lines += [
            f"{scope}各取模型最高项：" + hit_line(forecast, report, "14场单选", "全中"),
            "",
        ]
    if not lineup_conflict and (note := not_yet_note(rows, end, now, from_okooo=okooo)):
        lines += [note, ""]
    if eligible and (note := prior_footnote(rows)):
        lines.extend([_md(note), ""])
    if eligible and (note := own_fixture_note(rows, batch=report.get("forecast_batch"))):
        lines.extend([_md(note), ""])
    if combo:
        lines += [
            f"复式 {combo['lines']} 注 / 上限 {report['max_lines']}；"
            f"覆盖概率 {_percent(combo['coverage_probability'])}"
            "（跨场独立近似；无模型场次保留空概率、按三选覆盖）。"
        ]
    elif eligible:
        lines += [
            f"复式未生成：至少 {report['minimum_lines']} 注，超过 "
            f"{report['max_lines']} 注上限；覆盖概率未生成。"
        ]
    lines += [""]
    if not lineup_conflict:
        lines.extend(
            pick_nine_diagnostics(publication if report else None, prior_explained=eligible)
        )
    lines.extend(
        pick_nine_multi_lines(
            publication if report else None,
            unavailable_reason=lineup_reason if lineup_conflict else None,
        )
    )
    previous = [
        r for r in settled if r["issue_no"] < number and _timestamp(r["settled_utc"]) <= now
    ]
    if previous:
        last = max(previous, key=lambda r: r["issue_no"])
        combo_hit = (
            "全中"
            if last["combo_all_hit"] is True
            else "未全中"
            if last["combo_all_hit"] is False
            else "未生成"
        )
        lines += [
            f"上一已结算期 {last['issue_no']}：单选命中 {last['single_hits']} / 14"
            f"（有模型 {last['single_evaluated']} 场）"
            + (f"；复式诊断：{combo_hit}。" if eligible else "。")
        ]
        lines.append(prior_group_text(last.get("prior_groups")))
    else:
        lines += ["上一期命中数：尚无已结算记录。"]
    score_path, score_report = (path, report) if eligible else (None, None)
    if not eligible and not lineup_conflict and number in (pick_nine_settled or {}):
        # An end-of-match flag can hide the forecast without invalidating its settled result.
        final_lineup = fixture_lineup(issue["snapshot"], include_state=False)
        score_path, score_report = max(
            (
                (path, record)
                for path, record in source_choices
                if record["sale_state"] == "published_before_deadline"
                and deadline_status(end, record.get("published_utc")) == "published_before_deadline"
                and fixture_lineup(record["rows"], include_state=False) == final_lineup
            ),
            key=lambda entry: (_timestamp(entry[1]["generated_utc"]), entry[0]),
            default=(None, None),
        )
    if note := _pick_nine_score_line(
        pick_nine_settled or {}, number, score_path, score_report, now, link
    ):
        lines.append(note)
    return lines + [
        "不估奖金、不设资金账户；3+1+0 全包＝无预测，无模型三选不计作单选命中。"
        if eligible
        else "不估奖金、不设资金账户。",
        "",
    ]
