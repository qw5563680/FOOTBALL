"""Compare the last plans published before close with the official draw."""

import hashlib
import json
import logging
from collections import defaultdict
from datetime import datetime

from zucai.forecast_archive import _path
from zucai.report.sfc import pick_nine_multi_plan
from zucai.scoreboard.score import instant
from zucai.sfc_backcalc import PRICE, _result, _ticket, grade, payout
from zucai.sfc_draws import read_draws
from zucai.sources.sporttery import BEIJING

LOG = logging.getLogger(__name__)


class _Unreadable(ValueError):
    """Broken draw archive or report receipt; the other nine sections can still be built."""


def _edition(history):
    choices = []
    ends = []
    for path in sorted(history.glob("*/manifest.json")):
        manifest = json.loads(path.read_bytes())
        if not manifest.get("sale_end_utc"):
            continue
        end = instant(manifest["sale_end_utc"])
        ends.append(end)
        if (
            manifest.get("sale_state") == "published_before_deadline"
            and manifest.get("publication_evidence")
            and manifest.get("published_utc")
            and instant(manifest["published_utc"]) < end
        ):
            choices.append((instant(manifest["generated_utc"]), path, end, manifest))
    if not choices:
        return None, max(ends, default=None)
    _, path, end, manifest = max(choices)
    raw = path.with_name("sfc.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != manifest["files"]["sfc.json"]:
        raise _Unreadable(f"{path} 中的 sfc.json SHA256 不符")
    return json.loads(raw), end


def _mismatch(report, draw):
    check = report.get("source", {}).get("official_verification") or {}
    if any(
        item.get("status") == "conflict" and item.get("field") in {"seq", "home", "away"}
        for item in check.get("differences", ())
    ):
        return "场序或主客队和官方核对有冲突"
    if not draw:
        return None
    rows, matches = report["rows"], draw["matches"] or []
    if len(rows) != 14 or [row["seq"] for row in rows] != [game["seq"] for game in matches]:
        return "场序和开奖不一致"
    for row, game in zip(rows, matches, strict=True):
        key = row.get("match_id") or ""
        official = game.get("infohub_match_id")
        if key.startswith("jc:") and official not in (None, "") and key[3:] != str(official):
            return f"第 {row['seq']} 场竞彩编号不一致"
    return None


def _plan(plan, game, draw):
    if not plan:
        return None
    if draw is None:
        return {"lines": plan["lines"]}
    ticket = (
        tuple("".join(picks) for picks in plan["selections"])
        if game == "sfc"
        else _ticket(plan["selections"])
    )
    result = _result(draw)
    lines, first, second = grade(ticket, result, game)
    prize = payout(draw, game, first, second)
    missed = [
        actual
        for picks, actual in zip(ticket, result, strict=True)
        if picks and actual != "*" and actual not in picks
    ]
    return dict(
        lines=lines,
        cost=lines * PRICE,
        first=first,
        second=second,
        returned=prize["published_gross"],
        estimated=prize["estimated"],
        misses=len(missed),
        draw_misses=missed.count("d"),
    )


def _issue(number, history, draw):
    report, end = _edition(history)
    if end is None:
        # Early archives (e.g. 26159) have no publication clocks. There is no eligible plan.
        if not draw or not draw.get("sale_end"):
            return None
        end = datetime.fromisoformat(draw["sale_end"])
        if end.tzinfo is None:
            end = end.replace(tzinfo=BEIJING)
    row = dict(issue=number, sale_end_utc=instant(end).isoformat(), pending=draw is None)
    if report:
        reason = _mismatch(report, draw)
        if reason:
            return dict(row, reason=reason)
    return dict(
        row,
        cancelled=_result(draw).count("*") if draw else 0,
        sfc=_plan(report.get("combo") if report else None, "sfc", draw),
        nine=_plan(pick_nine_multi_plan(report) if report else None, "nine", draw),
    )


def summarize(issues):
    items = [row for row in issues if "reason" not in row]
    settled = [r for r in items if not r["pending"]]
    data = dict(issues=items, skipped=[r for r in issues if "reason" in r], drawn=len(settled))
    for game in ("sfc", "nine"):
        tickets = [row[game] for row in settled if row[game]]
        data[game] = dict(
            count=len(tickets),
            cost=sum(t["cost"] for t in tickets),
            wins=sum(t["first"] + t["second"] > 0 for t in tickets),
            returned=sum(t["returned"] for t in tickets),
        )
        if game == "nine":
            data[game].update(
                misses=sum(t["misses"] for t in tickets),
                draw_misses=sum(t["draw_misses"] for t in tickets),
            )
        elif tickets:
            best = max(14 - t["misses"] for t in tickets)
            data[game].update(
                best=best,
                best_issues=[
                    r["issue"] for r in settled if r[game] and 14 - r[game]["misses"] == best
                ],
            )
    return data


def collect(archive):
    """Only visit issues for which we have an archive, not decades of unrelated draws."""
    groups = defaultdict(list)
    hashes = {}
    try:
        draws = read_draws(archive)
    except (OSError, ValueError, KeyError, TypeError):
        LOG.exception("每月战绩的开奖记录读不出来，保留其他各项")
        return None, {}
    try:
        for history in sorted(
            _path(archive, "sfc").glob("[0-9][0-9][0-9][0-9][0-9]/history"), reverse=True
        ):
            number = history.parent.name
            draw = draws.get(number)
            if draw is not None:
                path = f"sfc/draws-20{number[:2]}.jsonl"
                if path not in hashes:
                    hashes[path] = hashlib.sha256(_path(archive, path).read_bytes()).hexdigest()
            row = _issue(number, history, draw)
            if row:
                month = instant(row["sale_end_utc"]).astimezone(BEIJING).strftime("%Y-%m")
                groups[month].append(row)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        LOG.exception("每月战绩的冻结报告校验失败，保留其他各项")
        return None, {}
    return groups, hashes
