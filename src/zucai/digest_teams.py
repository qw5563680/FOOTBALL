"""Render the daily names from the archived lists, including unresolved older teams."""

import json
from collections import Counter
from datetime import date

from zucai.digest_aliases import current_program
from zucai.digest_display import _day, _instant, _text
from zucai.forecast_archive import _path
from zucai.identity_review import DAILY_FILE, _read


def _pending(archive, feed, at):
    path = "state/alias_candidates/jc.json"
    if path not in feed["files"]:
        return
    queue = json.loads(_path(archive, path).read_bytes())
    for league, names in queue.items():
        for name, r in names.items():
            seen = [
                _instant(e["captured_utc"])
                for e in r.get("evidence", [])
                if e.get("captured_utc") and _instant(e["captured_utc"]) <= at
            ]
            if not seen or r.get("status") != "pending":
                continue
            yield str(r.get("team_id")), league, name, _day(min(seen))


def _age(day, today):
    return "" if day == today else f"（第 {(today - day).days + 1} 天）"


def _label(r):
    provider = r["provider"]
    number = r["number"]
    if provider == "fd":
        return f"football-data 原名{number}"
    if provider == "jc-full":
        return "竞彩"
    return f"{'接口' if provider == 'apif' else 'football-data.org'}编号 {number}"


def team_lines(archive, feed, at):
    today = _day(at)
    rows = list(_read(_path(archive, DAILY_FILE))) if DAILY_FILE in feed["files"] else []
    program = current_program(archive, feed)
    recognised = {tid for tid, row in program.items() if not row["reason"]}
    new = {}
    listed = set()
    unsold = Counter()
    history = 0
    lines = []
    pending = {tid: (league, name, day) for tid, league, name, day in _pending(archive, feed, at)}
    for r in rows:
        kind = r["kind"]
        day = date.fromisoformat(r["first_seen"])
        if day > today or kind == "hidden":
            continue
        if kind == "unsold":
            unsold[r["league"]] += 1
            continue
        if kind == "history":
            history += 1
            continue
        tid = r["team_id"]
        key = tid or (r["provider"], r["league"], r["number"])
        if tid in pending:
            day = min(day, pending[tid][2])
        witnessed = (
            tid in recognised
            and program[tid]["provider"] == r["provider"]
            and program[tid]["number"] == r["number"]
        )
        if witnessed:
            kind = "auto"
        if kind == "auto" and not witnessed and r["recognised"] != today.isoformat():
            continue
        listed.add(key)
        if day == today:
            # Multiple competitions can produce several lines about one club.
            # Show all the groups and count the club once, with open questions first.
            if key not in new or kind == "review" or new[key] == "auto":
                new[key] = kind
        label = f"{_text(r['name'])}（{_text(r['league'])}，{_text(_label(r))}）"
        if kind == "auto":
            if witnessed:
                continue  # The original JC notice below carries the actual witness.
            action = "程序自己认了"
            step = ""
        elif kind == "wait":
            action = "等数据"
            step = "。不用做，等轮次数据"
        else:
            action = "要你看"
            step = "。请看证据，确认是不是同一支队"
        lines.append(
            f"- {action}{_age(day, today)}，{label}。{_text(r['reason'])}，"
            f"例子 {_text(r['example'])}{step}。"
        )
    for tid, (league, name, day) in pending.items():
        if tid in listed:
            continue
        kind = "auto" if tid in recognised else "review"
        if day == today:
            new[tid] = kind
        if kind == "review":
            lines.append(
                f"- 要你看{_age(day, today)}，{_text(name)}（{_text(league)}，竞彩）。"
                "简称还没核实，请看下面的比赛证据，确认是不是同一支队。"
            )
    counts = Counter(new.values())
    n = sum(counts.values())
    header = (
        f"今天新冒出来 {n} 支队：程序自己认了 {counts['auto']} 支，"
        f"要你看 {counts['review']} 支，等数据 {counts['wait']} 支。"
        if n
        else "今天没有新冒出来的队。"
    )
    if unsold or history:
        totals = [f"{_text(league)} {count} 支" for league, count in sorted(unsold.items())]
        if history:
            totals.append(f"只补历史的赛事共 {history} 支")
        lines.append(f"竞彩没卖的新编号，{'、'.join(totals)}。名字见 `{DAILY_FILE}`。")
    notice = feed.get("collection", {}).get("jc", {}).get("merge_notice")
    if notice:
        lines.append(_text(notice))
    return [header, *lines]
