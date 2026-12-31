"""Read-only presentation of archived JC name candidates and resolutions."""

import csv
import io
import json
import re

from zucai.digest_display import BEIJING, _day, _text
from zucai.forecast_archive import _path
from zucai.predict.goal_pricing.new_teams import LIST, SCORE
from zucai.scoreboard.score import instant
from zucai.sources.sporttery_aliases import JC_OTHER_NAME_USES

_APPROVAL = re.compile(
    r"https://github\.com/qw5563680/FOOTBALL/pull/([1-9][0-9]*)"
    r"(?:#issuecomment-[1-9][0-9]*)?"
)
_REVIEW_STEPS = {
    "duplicate": "处置结论为重复，等所有者批准对照并确认合并",
    "unresolved": "处置结论未决，待审查者补证复核",
}


def _resolution_reason(resolution):
    if resolution.get("basis") == "approved_api_binding":
        reason = f"已有获批接口绑定 {_text(resolution.get('binding'))}"
    else:
        reason = f"获批队名对照已合并至 {_text(resolution.get('canonical'))}"
    links = resolution.get("approval_pr")
    if isinstance(links, str):
        links = [links]
    for link in links if isinstance(links, list) else ():
        if isinstance(link, str) and (match := _APPROVAL.fullmatch(link)):
            reason += f" [批准 #{match[1]}]({link})"
    if resolution.get("approval_source"):
        reason += f"（依据 {_text(resolution['approval_source'])}）"
    return reason


def _program_step(row):
    """What the program did with a new lottery team by itself, and by which match."""
    if row["reason"] not in ("", SCORE):
        return f"程序没认上（{row['reason']}），先当没有老比赛的队算"
    source = "接口" if row["provider"] == "apif" else "football-data.org"
    club = f"{source} {row['number']} 号"
    if not re.match(r"(?:apif|fdorg):", row["borrowed_name"]):
        club += f"（库里叫{_text(row['borrowed_name'])}）"
    kickoff = instant(row["kickoff_utc"]).astimezone(BEIJING)
    place = "主场" if row["side"] == "home" else "客场"
    match = f"{kickoff:%m-%d %H:%M} {place}对{_text(row['rival'])}"
    if row["reason"]:
        return (
            f"程序不认{club}：{match}，踢完比分对不上（竞彩 {row['score']}，"
            f"{source} {row['provider_score']}），先前认过的也撤了，不拿它的老比赛算；Claude 去查"
        )
    if row["score"] and row["provider_score"]:
        return f"程序认成{club}：{match}，踢完比分也一样（{row['score']}），正式认下"
    later = "踢完再对比分"
    if row["score"] or row["provider_score"]:
        missing = source if row["score"] else "竞彩"
        later = f"踢完了，{missing}的比分还没记下来，先不能对"
    return (
        f"程序先认成{club}，拿它的老比赛算：{match}这一场，开球一样、对手认得、"
        f"主客没反、只有一种对法；{later}"
    )


def current_program(archive, feed):
    if LIST in feed["files"]:
        text = _path(archive, LIST).read_text(encoding="utf-8")
        # A later top-up changes the run of the feed, but reads no new matches.
        collection = feed.get("collection", {})
        runs = {part.get("run_id") for key in ("apif", "jc") if (part := collection.get(key))}
        return {
            row["team_id"]: row
            for row in csv.DictReader(io.StringIO(text, newline=""), strict=True)
            if row["run_id"] in (runs or {feed.get("run")})
        }
    return {}


def collection_days(feed, at, run_id):
    """The first and last day of this run's own collection, else the day of the report.

    A run that collects before midnight writes its report after it.
    """
    parts = [feed.get("collection", {}).get(key) or {} for key in ("apif", "jc")]
    days = [
        _day(part["observed_utc"])
        for part in parts
        if run_id and part.get("run_id") == run_id and part.get("observed_utc")
    ] or [_day(at)]
    return min(days), max(days)


def pending_name_lines(archive, feed, now, *, run_id=None, daily=False):
    """List pending entries and the name decisions made in this collection."""
    path = "state/alias_candidates/jc.json"
    candidates = json.loads(_path(archive, path).read_bytes()) if path in feed["files"] else {}
    at = instant(now)
    feed_run = feed.get("run")
    program = current_program(archive, feed)
    since, today = collection_days(feed, at, run_id)
    pending, resolved, named = [], [], set()
    for league, names in sorted(candidates.items()):
        for name, entry in sorted(names.items()):
            observations = [
                row
                for row in entry.get("evidence", [])
                if row.get("captured_utc") and instant(row["captured_utc"]) <= at
            ]
            if not observations:
                continue
            review = entry.get("review") or {}
            resolution = entry.get("resolution") or {}
            applied = resolution.get("recorded_utc") or review.get("recorded_utc")
            label = f"{_text(name)}（{_text(league)}）"
            if entry.get("status") == "resolved" and applied and instant(applied) <= at:
                if feed_run and resolution.get("run_id") == feed_run and run_id in (None, feed_run):
                    resolved.append(f"- {label}：{_resolution_reason(resolution)}。")
                continue
            if entry.get("status") != "pending" and not (applied and instant(applied) > at):
                continue
            first = min(
                observations,
                key=lambda row: (instant(row["captured_utc"]), row.get("match_id", "")),
            )
            reviewed = review.get("recorded_utc")
            conclusion = review.get("conclusion") if reviewed and instant(reviewed) <= at else None
            team_id = str(entry.get("team_id"))
            row = program.get(team_id)
            named.add(team_id)
            steps = [_REVIEW_STEPS[conclusion]] if conclusion in _REVIEW_STEPS else []
            if row is not None and (not steps or row["reason"] in ("", SCORE)):
                steps.append(_program_step(row))
            step = "；".join(steps) or "从未处置，待审查者核对"
            detail = f"- {label}，首次比赛 {_text(first.get('match_id'))}：{step}。"
            if daily and (row is None or row["reason"]):
                day = _day(first["captured_utc"])
                age = f"（第 {(today - day).days + 1} 天）" if day < since else ""
                action = (
                    "请看证据，确认是不是同一支队"
                    if conclusion not in _REVIEW_STEPS
                    else "请按上面的处置结论跟进"
                )
                detail += f"要你看{age}，{action}。"
            pending.append(detail)

    lines = []
    if pending:
        lines += [f"竞彩待核新队名 {len(pending)} 个。", "", *pending, ""]
    # Names outside the queue are forecast with the borrowed matches too, so say so.
    others = [
        f"- {_text(row['name'])}（{_text(row['league'])}）：{_program_step(row)}。"
        for team_id, row in program.items()
        if team_id not in named and row["reason"] in ("", SCORE)
    ]
    if others:
        lines += [f"不在待核名单上、程序认过的队 {len(others)} 支。", "", *others, ""]
    if resolved:
        lines += [f"本班自动出队 {len(resolved)} 个。", "", *resolved, ""]
    if JC_OTHER_NAME_USES in feed["files"]:
        first_uses = json.loads(_path(archive, JC_OTHER_NAME_USES).read_bytes())
        batch = run_id or feed.get("collection", {}).get("jc", {}).get("run_id") or feed_run
        notices = [
            f"- 竞彩写作『{_text(raw_name)}』，按已批准的对照记在『{_text(canonical)}』名下。"
            for canonical, names in sorted(first_uses.items())
            for raw_name, first in sorted(names.items())
            if batch and first["run_id"] == batch and instant(first["captured_utc"]) <= at
        ]
        if notices:
            lines += [*notices, ""]
    return lines
