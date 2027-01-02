"""Render the daily names from the archived lists, including unresolved older teams."""

import json
from collections import Counter
from datetime import date

from zucai.digest_aliases import collection_days, current_program
from zucai.digest_display import _day, _instant, _text
from zucai.forecast_archive import _path
from zucai.identity_review import AUTO_FILE, DAILY_FILE, _read

SHOW_DAYS = 7  # Older open questions stay in the file and take one line together.
SHOW_LINES = 20  # A list of approvals or an import can settle hundreds in one day.


def _pending(archive, feed, at):
    path = "state/alias_candidates/jc.json"
    if path not in feed["files"]:
        return
    queue = json.loads(_path(archive, path).read_bytes())
    for names in queue.values():
        for r in names.values():
            seen = [
                _instant(e["captured_utc"])
                for e in r.get("evidence", [])
                if e.get("captured_utc") and _instant(e["captured_utc"]) <= at
            ]
            if not seen or r.get("status") != "pending":
                continue
            yield str(r.get("team_id")), _day(min(seen))


def _by_league(counter):
    return "、".join(f"{_text(league)} {count} 支" for league, count in sorted(counter.items()))


def _capped(lines, leagues, what, path):
    """Every line on an ordinary day, one line for the lot after a large list."""
    if len(lines) <= SHOW_LINES:
        return lines
    return [f"- {what} {len(lines)} 条，太多，不逐条写：{_by_league(leagues)}。见 `{path}`。"]


def _age(day, since, today):
    return "" if day >= since else f"（第 {(today - day).days + 1} 天）"


def _label(r):
    provider = r["provider"]
    number = r["number"]
    if provider == "fd":
        return f"football-data 原名{number}"
    if provider == "jc-full":
        return "竞彩"
    return f"{'接口' if provider == 'apif' else 'football-data.org'}编号 {number}"


def team_lines(archive, feed, at, *, run_id=None):
    since, today = collection_days(feed, at, run_id)
    days = {since.isoformat(), today.isoformat()}
    rows = list(_read(_path(archive, DAILY_FILE))) if DAILY_FILE in feed["files"] else []
    program = current_program(archive, feed)
    recognised = {tid for tid, row in program.items() if not row["reason"]}
    new = {}
    listed = set()
    unsold = Counter()
    others = 0
    history = 0
    lines = {"auto": [], "open": []}
    leagues = {"auto": Counter(), "open": Counter()}
    older = {}
    pending = {}
    for tid, first in _pending(archive, feed, at):
        pending[tid] = min(first, pending.get(tid, first))
    for r in rows:
        kind = r["kind"]
        day = date.fromisoformat(r["first_seen"])
        if day > today or kind == "hidden":
            continue
        if kind in ("unsold", "history"):
            others += 1
            if day >= since and kind == "unsold":
                unsold[r["league"]] += 1
            elif day >= since:
                history += 1
            continue
        tid = r["team_id"]
        key = tid or (r["provider"], r["league"], r["number"])
        if tid in pending:
            day = min(day, pending[tid])
        witnessed = (
            tid in recognised
            and program[tid]["provider"] == r["provider"]
            and program[tid]["number"] == r["number"]
        )
        if witnessed:
            kind = "auto"
        if kind == "auto" and not witnessed and r["recognised"] not in days:
            continue
        listed.add(key)
        if day >= since:
            # Multiple competitions can produce several lines about one club.
            # Show all the groups and count the club once, with open questions first.
            if key not in new or kind == "review" or new[key] == "auto":
                new[key] = kind
        label = f"{_text(r['name'])}（{_text(r['league'])}，{_text(_label(r))}）"
        if kind == "auto":
            if witnessed:
                continue  # The original JC notice carries the actual witness.
            action = "程序自己认了"
            step = ""
        elif (today - day).days >= SHOW_DAYS:
            older[key] = min(day, older.get(key, day))
            continue
        elif kind == "wait":
            action = "等数据"
            step = "。不用做，等轮次数据"
        else:
            action = "要你看"
            step = "。请看证据，确认是不是同一支队"
        group = "auto" if kind == "auto" else "open"
        leagues[group][r["league"]] += 1
        lines[group].append(
            f"- {action}{_age(day, since, today)}，{label}。{_text(r['reason'])}，"
            f"例子 {_text(r['example'])}{step}。"
        )
    for tid, day in pending.items():
        if tid not in listed and day >= since:
            new[tid] = "auto" if tid in recognised else "review"
    counts = Counter(new.values())
    n = sum(counts.values())
    header = (
        f"今天新冒出来 {n} 支队：程序自己认了 {counts['auto']} 支，"
        f"要你看 {counts['review']} 支，等数据 {counts['wait']} 支。"
        if n
        else "今天没有新冒出来的队。"
    )
    shown = [
        *_capped(lines["open"], leagues["open"], "要你看和等数据的", DAILY_FILE),
        *_capped(lines["auto"], leagues["auto"], "程序自己认了", AUTO_FILE),
    ]
    if older:
        longest = (today - min(older.values())).days + 1
        shown.append(
            f"以前冒出来、还没解决的 {len(older)} 支，最久的第 {longest} 天，见 `{DAILY_FILE}`。"
        )
    if others:
        totals = [_by_league(unsold)] if unsold else []
        if history:
            totals.append(f"只补历史的赛事共 {history} 支")
        fresh = f"今天新来的{'、'.join(totals)}" if totals else "今天没有新的"
        shown.append(f"竞彩没卖的新编号，{fresh}，连以前的一共 {others} 支。见 `{DAILY_FILE}`。")
    notice = feed.get("collection", {}).get("jc", {}).get("merge_notice")
    if notice:
        shown.append(_text(notice))
    return [header, *shown]
