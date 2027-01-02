"""SFC14 frozen-report diagnostics, without money, prizes or model changes."""

import json
from collections import Counter
from statistics import fmean

from zucai.cloud_feeds import digest
from zucai.digest_context import archived_sfc_issues
from zucai.forecast_archive import _path
from zucai.formal_model import DIXON_COLES, GOAL_PRICING, frozen_formal_model
from zucai.prediction_disclosure import prior_disclosure
from zucai.report.sfc import (
    disclosed_rows,
    fixture_lineup,
    pick_nine_multi_plan,
    requires_frozen_lineup,
)
from zucai.scoreboard.score import (
    formal_group,
    formal_period_label,
    has_goal_periods,
    instant,
    outcome,
    periods_for_stamps,
    result_reason,
)
from zucai.sfc_okooo_names import is_okooo
from zucai.sfc_reports import read_reports
from zucai.sfc_sequence import known_official, period_windows, verification_at
from zucai.sources.sporttery import BEIJING


def read_settled(archive, summary):
    path = _path(archive, "sfc/settled.jsonl")
    sha = (summary or {}).get("sfc", {}).get("settled_sha256")
    if not path.exists():
        if sha:
            raise ValueError("SFC 结算记录缺失")
        return [], b""
    if not sha or digest(path) != sha:
        raise ValueError("SFC 结算 SHA256 不符")
    raw = path.read_bytes()
    if raw and not raw.endswith(b"\n"):
        raise ValueError("SFC 结算 JSONL 缺少行终止符")
    rows = [json.loads(line) for line in raw.splitlines()]
    if len({r["issue_no"] for r in rows}) != len(rows):
        raise ValueError("SFC 结算期号重复")
    return [_disclosed_settlement(archive, row) for row in rows], raw


def _prior_groups(rows):
    groups = {
        key: dict(n=0, evaluated=0, hits=0)
        for key in ("default_strength", "known_teams", "unrecorded")
    }
    for row in rows:
        used = prior_disclosure(row)["used"]
        key = (
            "default_strength" if used is True else "known_teams" if used is False else "unrecorded"
        )
        groups[key]["n"] += 1
        groups[key]["evaluated"] += row.get("single_hit") is not None
        groups[key]["hits"] += row.get("single_hit") is True
    return groups


def _referenced_report(archive, record):
    """Read only the report whose bytes were recorded by settlement."""
    name = record.get("report_path")
    if name and record.get("report_sha256"):
        path = _path(archive, name)
        if path.exists():
            if digest(path) != record["report_sha256"]:
                raise ValueError("SFC 结算引用报告 SHA256 不符")
            report = json.loads(path.read_bytes())
            if report.get("issue_no") == record["issue_no"]:
                return report
    return None


def _disclosed_settlement(archive, record):
    """Recover exact old-report evidence in memory; never rewrite settled JSONL rows."""
    original = {}
    model_fields = {}
    if report := _referenced_report(archive, record):
        original = {(row["seq"], row["match_id"]): row for row in disclosed_rows(report)}
        formal = frozen_formal_model(report.get("forecast_batch", {}))
        if formal.name == GOAL_PRICING:
            model_fields = formal.fields()
    rows = []
    for row in record["rows"]:
        source = original.get((row["seq"], row["match_id"]))
        evidence = prior_disclosure(row)
        if source is not None and all(
            source.get(key) == row.get(key) for key in ("probabilities", "top_outcome")
        ):
            source_evidence = prior_disclosure(source)
            if evidence["used"] is not True or source_evidence["used"] is True:
                evidence = source_evidence
        rows.append({**row, "prior_disclosure": evidence})
    return {**record, **model_fields, "rows": rows, "prior_groups": _prior_groups(rows)}


def prior_group_text(groups):
    if groups is None:
        return "默认实力分层：旧结算未记录分层依据。"
    labels = {
        "default_strength": "使用默认实力",
        "known_teams": "双方已知",
        "unrecorded": "默认实力使用情况未记录",
    }
    return (
        "默认实力分层："
        + "；".join(
            f"{label} {groups[key]['n']} 场（已计分 {groups[key]['evaluated']}、"
            f"命中 {groups[key]['hits']}）"
            for key, label in labels.items()
        )
        + "。"
    )


def _settle_pick_nine(archive, reports, results, at, feed):
    """Grade only the latest proven timely report and only its nine selected legs."""
    feed = feed or {"files": {}}
    issues = {issue["issue_no"]: issue for _, issue in archived_sfc_issues(archive, feed, at)}
    collection = (feed.get("collection") or {}).get("sfc") or {}
    windows = period_windows(issues.values(), collection.get("official_schedule", {}), at)
    latest = {}
    for path, report in reports:
        if report.get("sale_state") != "published_before_deadline" or not report.get(
            "publication_evidence"
        ):
            continue
        number = report["issue_no"]
        issue = issues.get(number, {})
        check = verification_at(issue.get("official_verification"), at)
        if any(
            diff.get("status") == "conflict" and diff.get("field") in {"seq", "home", "away"}
            for diff in check.get("differences", ())
        ) or (issue and is_okooo(issue.get("source_url")) != is_okooo(report["source"].get("url"))):
            continue
        end = report["source"]["sale_end_utc"]
        current_end = known_official(check).get("sale_end_utc") or windows.get(number, {}).get(
            "sale_end_utc"
        )
        if (
            issue
            and requires_frozen_lineup(issue, check, current_end or end, at)
            and (
                fixture_lineup(issue["snapshot"], include_state=False)
                != fixture_lineup(report["rows"], include_state=False)
            )
        ):
            continue
        if not instant(report["published_utc"]) < min(instant(end), instant(current_end or end)):
            continue
        if instant(current_end or end) > at:
            continue
        version = (instant(report["generated_utc"]), path, report)
        if number not in latest or version[:2] > latest[number][:2]:
            latest[number] = version

    settled = {}
    for number, (generated, path, report) in sorted(latest.items()):
        if not (plan := pick_nine_multi_plan(report)):
            continue
        published = instant(report["published_utc"])
        rows = {row["seq"]: row for row in report["rows"]}
        outcomes, observed = [], []
        for leg in plan["selections"]:
            row = rows[leg["seq"]]
            identity = row.get("matched_identity")
            result = results.get(row["match_id"])
            if not identity or result_reason({**identity, "generated_utc": generated}, result, at):
                break
            kickoff = instant(identity["kickoff_utc"])
            if (
                kickoff != instant(row["kickoff_utc"])
                or max(generated, published) >= kickoff
                or instant(result["available_utc"]) <= kickoff
            ):
                break
            outcomes.append(outcome(result) in leg["outcomes"])
            observed.append(result["available_utc"])
        else:
            name = path + "/sfc.json"
            settled[number] = {
                "all_hit": all(outcomes),
                "settled_utc": max(observed, key=instant),
                "report_path": name,
                "report_sha256": digest(_path(archive, name)),
                "candidate_path": report["publication_evidence"]["candidate_path"],
            }
    return settled


def settle(archive, results, existing, at, *, feed=None, model_periods=None):
    known = {row["issue_no"] for row in existing}
    reports = read_reports(archive)
    latest = {}
    for path, report in reports:
        end = report["source"]["sale_end_utc"]
        generated = instant(report["generated_utc"])
        if (
            not end
            or report["mode"] != "prematch"
            or generated > at
            or generated >= instant(end)
            or instant(end) > at
            or any(generated >= instant(r["kickoff_utc"]) for r in report["rows"])
        ):
            continue
        key = report["issue_no"]
        if key not in latest or (generated, path) > latest[key][:2]:
            latest[key] = (generated, path, report)
    added = []
    for number, (generated, path, report) in sorted(latest.items()):
        if number in known:
            continue
        rows = []
        for row in disclosed_rows(report):
            identity = row.get("matched_identity")
            result = results.get(row["match_id"])
            if not identity or result_reason({**identity, "generated_utc": generated}, result, at):
                break
            actual = outcome(result)
            rows.append(
                {
                    "seq": row["seq"],
                    "match_id": row["match_id"],
                    "home": identity["home"],
                    "away": identity["away"],
                    "probabilities": row["probabilities"],
                    "top_outcome": row["top_outcome"],
                    "selection": row["selection"],
                    "actual": actual,
                    "home_goals": result["home_goals"],
                    "away_goals": result["away_goals"],
                    "available_utc": result["available_utc"],
                    "single_hit": row["top_outcome"] == actual if row["top_outcome"] else None,
                    "prior_disclosure": prior_disclosure(row),
                }
            )
        if len(rows) != 14:
            continue
        formal = frozen_formal_model(report.get("forecast_batch", {}))
        added.append(
            {
                "issue_no": number,
                **(formal.fields() if formal.name == GOAL_PRICING else {}),
                "report_path": path + "/sfc.json",
                "report_sha256": digest(archive / path / "sfc.json"),
                "report_generated_utc": report["generated_utc"],
                "settled_utc": max((r["available_utc"] for r in rows), key=instant),
                "single_hits": sum(r["single_hit"] is True for r in rows),
                "single_evaluated": sum(r["top_outcome"] is not None for r in rows),
                "combo_all_hit": all(r["actual"] in r["selection"] for r in rows)
                if report["combo"]
                else None,
                "rows": rows,
                "diagnostic": True,
                "bet_allowed": False,
            }
        )
    records = [*existing, *added]
    visible = [
        _disclosed_settlement(archive, r) for r in records if instant(r["settled_utc"]) <= at
    ]
    summary = {
        **_formal_statistics(visible, model_periods or {}),
        "latest": max(visible, key=lambda r: r["issue_no"]) if visible else None,
        "diagnostic": True,
        "bet_allowed": False,
    }
    pick_nine = _settle_pick_nine(archive, reports, results, at, feed)
    if pick_nine:
        summary["pick_nine_multi"] = pick_nine
    _add_multi_statistics(summary, archive, visible, pick_nine)
    return added, summary


def _statistics(records):
    return {
        "issues": len(records),
        "average_single_hits": fmean(r["single_hits"] for r in records) if records else None,
        "hit_distribution": dict(sorted(Counter(str(r["single_hits"]) for r in records).items())),
        "prior_groups": _prior_groups([row for record in records for row in record["rows"]]),
    }


def _formal_statistics(records, periods):
    if not has_goal_periods(periods):
        # Standalone diagnostics may have only the frozen settlements to go on.
        stamps, regular = {}, []
        for record in records:
            version = frozen_formal_model(record).version
            if version:
                stamp = instant(record["report_generated_utc"])
                stamps.setdefault(version, []).append(stamp)
                if not record.get("formal_fallback_reason"):
                    regular.append((stamp, version))
        if not stamps:
            return _statistics(records)
        current = max(regular)[1] if regular else None
        periods = {**periods, **periods_for_stamps(stamps, current)}
    groups = {}
    for name in dict.fromkeys((DIXON_COLES, *periods)):
        group = [r for r in records if formal_group(r, periods) == name]
        period = periods.get(name)
        if period is None:
            if not group:
                continue
            dates = [
                instant(r["report_generated_utc"]).astimezone(BEIJING).date().isoformat()
                for r in group
            ]
            period = {"first_date": min(dates), "last_date": max(dates)}
        groups[name] = {**_statistics(group), "period": period}
    return {"by_formal_model": groups}


def _add_multi_statistics(summary, archive, records, pick_nine):
    """Group each settled issue by its own frozen cap, separately for each model."""
    groups = {}
    dates = {}
    for kind, cap_field, candidates in (
        ("sfc", "max_lines", records),
        (
            "pick_nine",
            "pick_nine_max_lines",
            [{"issue_no": issue, **record} for issue, record in pick_nine.items()],
        ),
    ):
        for record in candidates:
            report = _referenced_report(archive, record)
            frozen = report.get("forecast_batch", {}) if report is not None else record
            model = formal_group(
                frozen_formal_model(frozen).fields(), summary.get("by_formal_model", {})
            )
            cap = report.get(cap_field) if report is not None else None
            if type(cap) is not int or cap < 1:
                cap = None
            by_kind = groups.setdefault(model, {"sfc": {}, "pick_nine": {}})
            group = by_kind[kind].setdefault(
                cap, {"max_lines": cap, "issues": 0, "all_hit": 0, "not_generated": 0}
            )
            hit = record.get("combo_all_hit" if kind == "sfc" else "all_hit")
            group["issues"] += 1
            group["all_hit"] += hit is True
            group["not_generated"] += hit is None
            stamp = (report or {}).get("generated_utc") or record.get("report_generated_utc")
            if stamp:
                dates.setdefault(model, []).append(
                    instant(stamp).astimezone(BEIJING).date().isoformat()
                )

    def statistics(model):
        return {
            kind: sorted(
                values.values(), key=lambda row: (row["max_lines"] is None, row["max_lines"] or 0)
            )
            for kind, values in groups.get(model, {"sfc": {}, "pick_nine": {}}).items()
        }

    formal_groups = summary.get("by_formal_model")
    if formal_groups is None and GOAL_PRICING not in groups:
        summary["multi_by_max_lines"] = statistics(DIXON_COLES)
        return
    if formal_groups is None:
        # Preserve existing flat single-pick statistics if only the nine-leg
        # settlement introduces a second formal-model observation.
        formal_groups = summary["by_formal_model"] = {}
        if records:
            formal_groups[DIXON_COLES] = _statistics(records)
    for model in dict.fromkeys((DIXON_COLES, *formal_groups, *groups)):
        if model not in formal_groups and model not in groups:
            continue
        section = formal_groups.setdefault(model, _statistics([]))
        if "period" not in section:
            observed = dates.get(model, [])
            section["period"] = {
                "first_date": min(observed) if observed else None,
                "last_date": max(observed) if observed else None,
            }
        section["multi_by_max_lines"] = statistics(model)


def _render_multi_statistics(section):
    statistics = section.get("multi_by_max_lines", {})
    lines = []
    for kind, label, hit_label in (
        ("sfc", "14 场复式", "全中"),
        ("pick_nine", "任九复式", "九场全中"),
    ):
        groups = statistics.get(kind, [])
        if not groups:
            lines.append(f"{label}：还没有已结的期。")
        for group in groups:
            cap = group["max_lines"]
            limit = f"上限 {cap} 注" if cap is not None else "上限未记录"
            missing = f"，复式未生成 {group['not_generated']} 期" if group["not_generated"] else ""
            lines.append(
                f"{label} · {limit}：已结 {group['issues']} 期，"
                f"{hit_label} {group['all_hit']} 期{missing}。"
            )
    return "\n\n".join(lines) + "\n\n"


def _render_statistics(section):
    avg = section["average_single_hits"]
    average = avg if avg is not None else "未提供"
    distribution = json.dumps(section["hit_distribution"], ensure_ascii=False)
    return (
        f"已结 {section['issues']} 期；平均单选命中：{average} / 14。\n\n"
        f"命中数分布（命中场数:期数）：{distribution}。\n\n"
        + prior_group_text(section.get("prior_groups"))
        + "\n\n"
        + _render_multi_statistics(section)
    )


def render_diagnostics(summary):
    section = summary.get("sfc")
    if section is None:
        return ""
    if groups := section.get("by_formal_model"):
        periods = summary.get("formal_model_periods", {})
        body = "".join(
            f"### {formal_period_label(name, periods.get(name, group['period']))}\n\n"
            + _render_statistics(group)
            for name, group in groups.items()
        )
    else:
        body = _render_statistics(section)
    return (
        "\n## 14 场胜负彩诊断\n\n"
        + body
        + "缺模型场次没有单选首项，逐期同时记录 single_evaluated；复式不可行时全中诊断为空。"
        "仅作诊断，不设资金账户、不估奖金，BET 禁用。\n"
    )
