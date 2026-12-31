"""Official SFC history and independent spot checks. Never used for prediction."""

import argparse
import hashlib
import json
import logging
import os
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from http.client import HTTPException
from pathlib import Path
from queue import Empty, Queue
from tempfile import NamedTemporaryFile
from threading import Thread
from urllib.parse import urlsplit

import requests
from urllib3.exceptions import HTTPError
from urllib3.response import HTTPResponse

from zucai.backup_source_probe import _robot_policy, _Robots
from zucai.sfc_draws_pages import complete, inspect_page
from zucai.sfc_draws_probe import HISTORY, MAX_BYTES, _chunks
from zucai.sources.base import RawStore, Source, make_session
from zucai.sources.c500 import issue_number

CHECK_URL = "https://kaijiang.500.com/shtml/sfc/"
FIRST_2023 = "23001"
FIRST_DRAW = "04028"
PAGE_SIZE = 30
STEP_SECONDS = 150
REQUEST_SECONDS = 20
MAX_RECHECKS = 3
FIELDS = {
    "issue_no": "lotteryDrawNum",
    "draw_date": "lotteryDrawTime",
    "result": "lotteryDrawResult",
    "sale_begin": "lotterySaleBeginTime",
    "sale_end": "lotterySaleEndtime",
    "paid_begin": "lotteryPaidBeginTime",
    "paid_end": "lotteryPaidEndTime",
    "draw_status": "lotteryDrawStatus",
    "sales_sfc": "totalSaleAmount",
    "sales_rj": "totalSaleAmountRj",
    "pool_sfc": "poolBalanceAfterdraw",
    "pool_rj": "poolBalanceAfterdrawRj",
    "flow_sfc": "drawFlowFund",
    "flow_rj": "drawFlowFundRj",
}
PRIZE = {
    "level": "prizeLevel",
    "count": "stakeCount",
    "amount": "stakeAmount",
    "total": "totalPrizeamount",
}
MATCH = {
    "seq": "matchNum",
    "league": "matchName",
    "date": "startTime",
    "home": "masterTeamAllName",
    "home_short": "masterTeamName",
    "away": "guestTeamAllName",
    "away_short": "guestTeamName",
    "score": "czScore",
    "half": "czHalfScore",
    "result": "result",
    "infohub_match_id": "infohubMatchId",
}
PROVENANCE = ("source_url", "source_sha256", "captured_at_utc")


def _now():
    return datetime.now(UTC)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _compact(result):
    return "".join((result or "").split())


def _empty(value):
    return value in (None, {}, "") or (isinstance(value, str) and not value.strip())


def _record(item, evidence):
    missing = []

    def fields(source, names, prefix=""):
        values = {}
        for key, original in names.items():
            value = source.get(original)
            if _empty(value):
                missing.append(prefix + key)
                value = None
            values[key] = value
        return values

    row = fields(item, FIELDS)
    if not re.fullmatch(r"[310*]{14}", _compact(row["result"])) or not item.get("prizeLevelList"):
        return None
    for key, original, names in (
        ("prizes_sfc", "prizeLevelList", PRIZE),
        ("prizes_rj", "prizeLevelListRj", PRIZE),
        ("matches", "matchList", MATCH),
    ):
        entries = item.get(original)
        if not entries:
            missing.append(key)
            row[key] = None
        else:
            row[key] = [fields(entry, names, f"{key}[{i}].") for i, entry in enumerate(entries)]
    return {**row, **evidence, "missing": missing}


def _check_boundary(items):
    problems = {}
    for item in items:
        matches = item.get("matchList") or []
        missing = [] if len(matches) == 14 else [f"matchList 只有 {len(matches)} 场，要求 14 场"]
        for i, match in enumerate(matches, 1):
            for key in ("masterTeamAllName", "guestTeamAllName", "czScore"):
                if _empty(match.get(key)):
                    missing.append(f"第 {i} 场 {key}")
        if missing:
            problems[item["lotteryDrawNum"]] = missing
    return problems


def _dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n"


def _write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = NamedTemporaryFile(
        mode="w", dir=path.parent, encoding="utf-8", newline="\n", delete=False
    )
    staged = Path(temp.name)
    try:
        with temp:
            temp.write(content)
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)


def _lines(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _append(path, rows):
    if rows:
        previous = path.read_bytes().decode("utf-8") if path.exists() else ""
        if previous and not previous.endswith("\n"):
            raise ValueError(f"{path.name} 末行不完整")
        _write(path, previous + "".join(map(_dump, rows)))


def _year(issue):
    return "20" + issue[:2]


class _Archive:
    def __init__(self, root):
        self.folder = Path(root) / "sfc"
        self.path = self.folder / "draws-state.json"
        self.state = (
            json.loads(self.path.read_bytes())
            if self.path.exists()
            else {
                "years": {},
                "pending": {},
                "covered": [],
                "boundary": {"status": "待确认", "next": 26},
                "official": {},
                "check": {"queue": []},
            }
        )
        self.rows = {}
        # Rebuild from verified, immutable draws, including archives predating this index.
        self.state["half_pending"] = {}
        self.changed = set()
        self.audit = []
        self.checks = []
        files = {p.stem[6:]: p for p in self.folder.glob("draws-*.jsonl") if p.stem[6:].isdigit()}
        if set(files) != set(self.state["years"]):
            raise ValueError("开奖年份文件与状态文件不符")
        for year, path in files.items():
            raw = path.read_bytes()
            meta = self.state["years"][year]
            if _sha(raw) != meta["sha256"]:
                raise ValueError(f"{path.name} SHA256 不符")
            lines = raw.decode("utf-8").splitlines()
            if len(lines) != meta["count"]:
                raise ValueError(f"{path.name} 行数不符")
            previous = ""
            for line in lines:
                row = json.loads(line)
                key = issue_number(row["issue_no"])
                if _year(key) != year or key <= previous:
                    raise ValueError(f"{path.name} 期号或顺序不符")
                previous = key
                self._remember(key, row)

    def _remember(self, key, row):
        self.rows[key] = row
        pending = [
            i
            for i, game in enumerate(row["matches"] or [], 1)
            if game["score"] not in (None, "*") and game["half"] is None
        ]
        if pending:
            self.state["half_pending"][key] = pending

    def pending(self, key, now):
        if key not in self.rows:
            self.state["pending"].setdefault(
                key, {"first_seen_utc": now.isoformat(), "status": "未公布"}
            )

    def expected(self, now):
        for path in (self.folder.parent / "state" / "sfc").glob("?????.json"):
            if path.stem in self.rows:
                continue
            issue = json.loads(path.read_bytes())["issue"]
            if issue.get("sale_end_utc") and datetime.fromisoformat(issue["sale_end_utc"]) <= now:
                self.pending(issue_number(issue["issue_no"]), now)
        for entry in self.state["pending"].values():
            if now - datetime.fromisoformat(entry["first_seen_utc"]) >= timedelta(days=7):
                entry["status"] = "取不到"

    def add_page(self, items, evidence, *, first=False):
        records = [_record(item, evidence) for item in items]
        latest = self.state.get("newest")
        for i, (item, row) in enumerate(zip(items, records, strict=True)):
            key = item["lotteryDrawNum"]
            if not row:
                self.pending(key, _now())
                continue
            was_pending = self.state["pending"].pop(key, None)
            old = self.rows.get(key)
            if old is None:
                self._remember(key, row)
                self.changed.add(_year(key))
                if first and latest and (key > latest or was_pending):
                    self.state["check"]["queue"].append(key)
            elif not first or i < 3:
                changes = {
                    field: {"old": old[field], "new": value}
                    for field, value in row.items()
                    if field not in (*PROVENANCE, "missing") and old[field] != value
                }
                if changes:
                    self.audit.append(
                        {
                            "issue_no": key,
                            "changes": changes,
                            "previous": {k: old[k] for k in PROVENANCE},
                            **evidence,
                        }
                    )

    def save(self, *, start=None):
        for year in sorted(self.changed):
            keys = sorted(k for k in self.rows if _year(k) == year)
            text = "".join(_dump(self.rows[k]) for k in keys)
            _write(self.folder / f"draws-{year}.jsonl", text)
            self.state["years"][year] = {"sha256": _sha(text.encode()), "count": len(keys)}
        self.state.update(oldest=min(self.rows, default=None), newest=max(self.rows, default=None))
        _append(self.folder / "draws-audit.jsonl", self.audit)
        _append(self.folder / "draws-check.jsonl", self.checks)
        if start is not None:
            self.state["last_run"]["seconds"] = round(time.monotonic() - start, 2)
        _write(self.path, _dump(self.state))


def read_draws(archive):
    """Verify all annual files before returning any result."""
    return _Archive(archive).rows


class _Stop(Exception):
    """This host must not be queried again during the current run."""


class _Pause(_Stop):
    """Additionally suspend the host across runs."""


def _get(url, headers, timeout):
    request = requests.Request("GET", url, headers=headers).prepare()
    # No session credentials, cookies, redirect processing or automatic retries.
    adapter = requests.adapters.HTTPAdapter(max_retries=0)
    try:
        with adapter.send(request, stream=True, timeout=timeout) as response:
            body = bytearray()
            for chunk in _chunks(response):
                if len(body) + len(chunk) > MAX_BYTES:
                    raise _Pause("响应超过 3 MiB")
                body.extend(chunk)
            wire = response.raw.tell() if isinstance(response.raw, HTTPResponse) else len(body)
            length = response.headers.get("Content-Length", "")
            if length.isdecimal() and wire < int(length):
                raise _Pause("没读全，少于 Content-Length")
            return response.status_code, bytes(body)
    finally:
        adapter.close()


def _bounded_get(url, headers, timeout):
    # A socket inactivity timeout alone does not bound a slowly trickling body.
    # Only the caller can save files or schedule another request.
    result = Queue(maxsize=1)

    def worker():
        try:
            result.put(_get(url, headers, timeout))
        except Exception as exc:
            result.put(exc)

    Thread(target=worker, daemon=True).start()
    try:
        response = result.get(timeout=timeout)
    except Empty as exc:
        raise _Pause("请求超时") from exc
    if isinstance(response, Exception):
        raise response
    return response


class _Requests:
    """One clock and one budget for both sites. Robots reads have no page cost."""

    def __init__(self, store, start):
        self.deadline = start + STEP_SECONDS
        self.last = None
        self.store = store
        self.counts = {"official": 0, "check": 0, "robots": 0}
        with make_session() as session:
            self.headers = dict(session.headers)

    def fetch(self, host, url, policy=None):
        kind = host if policy else "robots"
        parts = urlsplit(url)
        if policy and (
            not policy.allows(parts.path)
            or (parts.query and not policy.allows(parts.path + "?" + parts.query))
        ):
            raise _Stop("robots 禁止该路径")
        if policy and self.counts[host] >= {"official": 6, "check": 2}[host]:
            raise _Stop("已达请求上限")
        interval = max(5, policy.min_interval if policy else 0)
        wait = max(0, self.last + interval - time.monotonic()) if self.last is not None else 0
        # Leave time for local validation and atomic replacement of the state.
        if time.monotonic() + wait + REQUEST_SECONDS + 5 > self.deadline:
            raise _Stop("本班剩余时间不足，下一班继续")
        if wait:
            time.sleep(wait)
        if policy and not policy.open_now():
            raise _Stop("robots 允许时段以外")
        if time.monotonic() + REQUEST_SECONDS + 5 > self.deadline:
            raise _Stop("本班剩余时间不足，下一班继续")
        headers = self.headers.copy()
        if host == "official":
            headers["Referer"] = "https://www.sporttery.cn/"
        self.counts[kind] += 1
        try:
            status, raw = _bounded_get(url, headers, REQUEST_SECONDS)
        except (requests.RequestException, HTTPException, HTTPError, OSError) as exc:
            raise _Pause(type(exc).__name__) from exc
        finally:
            self.last = time.monotonic()
        captured = _now()
        if policy:
            ext = "json" if host == "official" else "html"
            path = self.store.save(
                "sfc_draws", host, raw, ext, captured_at=captured, url=url, status_code=status
            )
            if status in (403, 429) or 500 <= status < 600:
                raise _Pause(f"HTTP {status}")
            if status != 200:
                raise _Stop(f"HTTP {status}")
            return path
        return status, raw

    def robots(self, host, url):
        try:
            status, raw = self.fetch(host, f"https://{urlsplit(url).hostname}/robots.txt")
            if status in (404, 410):
                return _Robots([], 5, [])
            if status == 200:
                return _robot_policy(raw)
        except (ValueError, _Pause) as exc:
            raise _Stop(f"robots 无法核实 {exc}") from exc
        raise _Stop(f"robots 无法核实 HTTP {status}")

    def page(self, number, policy):
        source = _History(self, policy)
        path = source.fetch_raw(number=number)
        raw, evidence = self.read(path)
        (page,) = source.parse(raw)
        if page.number != number:
            raise _Pause("官方列表页码不符")
        return page.items, page.ids, page.total, page.pages, evidence

    def read(self, path):
        meta = self.store.load_metadata(path)
        return self.store.load(path), dict(
            source_url=meta["url"],
            source_sha256=meta["sha256"],
            captured_at_utc=meta["fetched_at_utc"],
        )


@dataclass(frozen=True)
class _Page:
    number: int
    items: list[dict]
    ids: list[str]
    total: int
    pages: int


class _History(Source[_Page]):
    name = "sfc_draws"

    def __init__(self, net, policy):
        self.net = net
        self.policy = policy

    def fetch_raw(self, *, number):
        return self.net.fetch("official", HISTORY + str(number), self.policy)

    def parse(self, raw):
        try:
            data = json.loads(raw.decode("utf-8-sig"), parse_float=str)
            if not isinstance(data, dict) or data.get("errorCode") != "0":
                raise _Pause("官方 errorCode 不是 0")
            value = data["value"]
            items = value["list"]
            if not isinstance(items, list) or not 0 < len(items) <= PAGE_SIZE:
                raise _Pause("官方列表为空或格式无效")
            number = int(value["pageNo"])
            total, pages = int(value["total"]), int(value["pages"])
            if not 1 <= number <= pages or total < len(items):
                raise _Pause("官方列表总数或总页数无效")
            ids = [issue_number(item["lotteryDrawNum"]) for item in items]
            for item in items:
                if not _empty(item.get("lotteryDrawResult")) and not isinstance(
                    item["lotteryDrawResult"], str
                ):
                    raise _Pause("官方赛果格式无效")
                for key in ("matchList", "prizeLevelList", "prizeLevelListRj"):
                    entries = item.get(key) or []
                    if not isinstance(entries, list) or not all(
                        isinstance(r, dict) for r in entries
                    ):
                        raise _Pause(f"官方 {key} 格式无效")
            if ids != sorted(set(ids), reverse=True):
                raise _Pause("官方列表期号顺序或唯一性无效")
        except (KeyError, TypeError, ValueError, RecursionError) as exc:
            raise _Pause("没读全，官方 JSON 或列表无效") from exc
        return [_Page(number, items, ids, total, pages)]


def _paused(site, now):
    return site.get("stopped") or (
        site.get("until") and datetime.fromisoformat(site["until"]) > now
    )


def _pause(site, reason, *, official):
    streak = site.get("consecutive", 0) + 1
    stopped = official and streak >= 3
    site.update(
        status="停了，等人看" if stopped else "暂停",
        reason=reason,
        stopped=stopped,
        consecutive=streak,
        until=None if stopped else (_now() + timedelta(days=1)).isoformat(),
    )


def _resume(site):
    site.update(status="正常", consecutive=0, stopped=False, until=None, reason=None)


def _estimate(issue):
    return (int(issue[:2]) - 23) * 190 + int(issue[2:]) - 1


def _locate(archive, net, policy):
    state = archive.state
    gate = state["boundary"]
    pages = state["pages"]
    for _ in range(3):
        if net.counts["official"] >= 6:
            return
        number = min(gate["next"], pages)
        items, ids, _, _, evidence = net.page(number, policy)
        gate.update(page=number, newest=ids[0], oldest=ids[-1], **evidence)
        if FIRST_2023 in ids:
            problems = _check_boundary(items)
            if problems:
                gate.update(status="缺字段", problems=problems)
                return
            gate.update(status="字段齐")
            archive.add_page(items, evidence)
            return
        if ids[-1] > FIRST_2023:
            gate["lower"] = number + 1
            guess = number + max(1, round(_estimate(ids[-1]) / PAGE_SIZE))
        elif ids[0] < FIRST_2023:
            gate["upper"] = number - 1
            guess = number - max(1, round(-_estimate(ids[0]) / PAGE_SIZE))
        else:
            gate.update(status="缺字段", problems={FIRST_2023: ["列表跨过该期"]})
            return
        lower, upper = gate.get("lower", 2), gate.get("upper", pages)
        if lower > upper:
            # A new draw can shift the target across the previous search bounds.
            gate.update(lower=2, upper=pages, next=min(26, pages))
            return
        gate["next"] = min(max(guess, lower), upper)


def _official(archive, net, now):
    state = archive.state
    last = state.get("first_page_utc")
    if state.get("complete") and last and now - datetime.fromisoformat(last) < timedelta(hours=20):
        return
    policy = net.robots("official", HISTORY)
    items, ids, total, pages, evidence = net.page(1, policy)
    state.update(total=total, pages=pages, first_page_utc=evidence["captured_at_utc"])
    state["complete"] = False
    archive.add_page(items, evidence, first=True)
    # Keep the continuous prefix, not a page cursor. A newly inserted draw
    # shifts its tail. A separately sampled 23001 page never advances it.
    covered = state["covered"]
    if covered and covered[0] in ids:
        shift = ids.index(covered[0])
        if ids[shift:] == covered[: len(ids) - shift]:
            ids = ids[:shift] + covered
    covered = state["covered"] = ids
    gate = state["boundary"]
    # Before T191-2 supplement 3, missing half-time scores alone stopped the search.
    # Re-read that page rather than accepting it from the previous error list.
    problems = gate.get("problems", {})
    if (
        gate["status"] == "缺字段"
        and problems
        and all(
            errors and all(re.fullmatch(r"第 [0-9]+ 场 czHalfScore", error) for error in errors)
            for errors in problems.values()
        )
    ):
        state["boundary"] = gate = {"status": "待确认", "next": gate["page"]}
    if gate["status"] == "待确认":
        _locate(archive, net, policy)
    if gate["status"] != "字段齐":
        return
    # Revisit a previously unpublished result even if it has since moved off page one.
    retry = {
        i // PAGE_SIZE + 1
        for i, key in enumerate(covered)
        if i >= PAGE_SIZE and key in state["pending"]
    }
    # Reserve at least one slot for progress even if many earlier pages are pending.
    if len(covered) < total:
        retry = set(sorted(retry)[: max(0, 5 - net.counts["official"])])
    visited = set()
    while net.counts["official"] < 6 and (retry or len(covered) < total):
        page = min(retry) if retry else max(2, len(covered) // PAGE_SIZE + 1)
        retry.discard(page)
        if page > pages or page in visited:
            break
        visited.add(page)
        items, ids, actual, _, evidence = net.page(page, policy)
        start = (page - 1) * PAGE_SIZE
        overlap = max(0, min(len(ids), len(covered) - start))
        if (
            actual != total
            or ids[:overlap] != covered[start : start + overlap]
            or (start and start <= len(covered) and ids[0] >= covered[start - 1])
        ):
            raise _Stop("官方列表在本班内移位，下一班重新对齐")
        archive.add_page(items, evidence)
        if start + len(ids) > len(covered):
            covered.extend(ids[overlap:])
        if not retry and (page == pages or len(ids) < PAGE_SIZE):
            break
    state["complete"] = len(covered) == total and covered[-1] == FIRST_DRAW


def _number(value):
    if value is None:
        return None
    return Decimal(str(value).replace(",", ""))


def _date(value):
    return tuple(map(int, re.findall(r"\d+", value or "")[:3]))


def _compare(row, other, evidence):
    fields = {}

    def compare(key, original, normalise=_number):
        observed = other[key]
        try:
            same = normalise(original) == normalise(observed)
        except InvalidOperation:
            same = False
        fields[key] = {
            "official": original,
            "check": observed,
            "status": "一致" if same else "不一致",
        }

    compare("赛果串", row["result"], _compact)
    compare("开奖日期", row["draw_date"], _date)
    compare("14场销售额", row["sales_sfc"])
    compare("任九销售额", row["sales_rj"])
    for name, level in (("一等奖", "一等奖"), ("二等奖", "二等奖"), ("任九", "任选9场")):
        prizes = row["prizes_rj" if name == "任九" else "prizes_sfc"] or []
        prize = next((p for p in prizes if p["level"] == level), {})
        compare(name + "注数", prize.get("count"))
        compare(name + "单注奖金", prize.get("amount"))
    pool = row["pool_sfc"]
    rounded = (
        _number(pool).quantize(Decimal(1), rounding=ROUND_HALF_UP) if pool is not None else None
    )
    compare("奖池余额", rounded)
    fields["奖池余额"]["official"] = pool
    names = []
    matches = {int(m["seq"]): m for m in row["matches"] or []}
    for game in other["对阵"]:
        seq = int(game["场序"])
        for key, team in (("home", "主队"), ("away", "客队")):
            official = matches.get(seq, {}).get(key)
            if official != game[team]:
                names.append({"seq": seq, "side": key, "official": official, "check": game[team]})
    return {"issue_no": row["issue_no"], **evidence, "fields": fields, "name_differences": names}


def _check_history(folder):
    """Use file order for verdicts. Only complete pages leave a row."""
    latest = {}
    rereads = Counter()
    for row in _lines(folder / "draws-check.jsonl"):
        key = row["issue_no"]
        if key in latest:
            rereads[key] += 1
        latest[key] = row
    return latest, dict(rereads)


def _differences(check):
    return {k: v for k, v in check["fields"].items() if v["status"] == "不一致"}


def _not_given(key, field):
    """500.com prints 0 for sales it never filled in. That does not speak against the original."""
    if key not in ("14场销售额", "任九销售额"):
        return False
    try:
        official = _number(field["official"])
        return (
            _number(field["check"]) == 0
            and official is not None
            and official.is_finite()
            and official > 0
        )
    except InvalidOperation:
        return False


def _recheck_state(attempts):
    return {
        "attempts": attempts,
        "next_utc": (_now() + timedelta(hours=24)).isoformat() if attempts < MAX_RECHECKS else None,
    }


def _check(archive, net, now):
    site = archive.state["check"]
    if _paused(site, now):
        return
    latest, completed = _check_history(archive.folder)
    rechecks = site.setdefault("rechecks", {})
    due = {}
    for key, check in latest.items():
        if not _differences(check):
            continue
        # An old mismatch without a clock is due immediately.
        saved = rechecks.get(key, {})
        attempts = max(saved.get("attempts", 0), completed.get(key, 0))
        when = saved.get("next_utc")
        if attempts < MAX_RECHECKS and (not when or datetime.fromisoformat(when) <= now):
            due[key] = attempts
    settled = {r["issue_no"] for r in _lines(archive.folder / "settled.jsonl")}
    samples = sorted(
        k for k in archive.rows if k in settled or (k >= FIRST_2023 and int(k[2:]) % 20 == 1)
    )
    queue = site["queue"] = [k for k in dict.fromkeys(site["queue"] + samples) if k not in latest]
    if not due and not queue:
        return
    policy = net.robots("check", CHECK_URL)
    for key in (list(due) + queue)[:2]:
        url = CHECK_URL + issue_number(key) + ".shtml"
        before = net.counts["check"]
        try:
            path = net.fetch("check", url, policy)
        finally:
            # Count a dispatched request even on a short read or host pause. A
            # robots or time-budget refusal before dispatch costs no attempt.
            if key in due and net.counts["check"] > before:
                rechecks[key] = _recheck_state(due[key] + 1)
        raw, evidence = net.read(path)
        parsed = inspect_page(raw, url, "kaijiang.500.com")
        record = next(
            (r for r in parsed.get("records", []) if r.get("期号") == key and complete(r)), None
        )
        if key not in due:
            queue.remove(key)
        if record:
            verdict = _compare(archive.rows[key], record, evidence)
            archive.checks.append(verdict)
            if key in due:
                if not _differences(verdict):
                    rechecks[key]["next_utc"] = None
            elif _differences(verdict):
                rechecks[key] = _recheck_state(0)
            site.get("incomplete", {}).pop(key, None)
        else:
            site.setdefault("incomplete", {})[key] = parsed.get("result", "字段不齐")
            if key not in due:
                queue.append(key)
    _resume(site)


def _run(archive, net, jc, now):
    state = archive.state
    official = state["official"]
    if (
        jc.get("errors")
        or jc.get("failed_stages")
        or any(
            jc.get(key, "complete") != "complete"
            for key in ("status", "schedule_status", "results_status")
        )
    ):
        reason = "竞彩名单采集有错，本班不读"
        if state.get("last_run", {}).get("official") and not _paused(official, now):
            _pause(official, reason, official=True)
        return reason
    if _paused(official, now):
        return official["status"]
    try:
        _official(archive, net, now)
    except _Pause as exc:
        _pause(official, str(exc), official=True)
        return str(exc)
    except _Stop as exc:
        return str(exc)
    if net.counts["official"]:
        _resume(official)
    if state["boundary"]["status"] != "字段齐":
        return "2023 年那一段" + state["boundary"]["status"]
    try:
        _check(archive, net, now)
    except _Pause as exc:
        _pause(state["check"], str(exc), official=False)
        return str(exc)
    except _Stop as exc:
        return str(exc)
    return "完成"


def _summary(state):
    run = state["last_run"]
    lines = [
        f"胜负游戏开奖：官方 {run['official']} 次，500 网 {run['check']} 次，"
        f"robots {run['robots']} 次，用时 {run['seconds']} 秒。",
        f"新增 {run['added']} 期，连续补到 {run['through'] or '尚未开始'}，"
        f"2023 年那一段{state['boundary']['status']}。",
        f"官方 {state['official'].get('status', '未读')}，"
        f"500 网 {state['check'].get('status', '未读')}。本班：{run['reason']}。",
    ]
    message = "  \n".join(lines) + "\n"
    logging.getLogger(__name__).info(message)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with Path(path).open("a", encoding="utf-8", newline="\n") as out:
            out.write(message)


def collect(archive, jc, *, store=None):
    start = time.monotonic()
    now = _now()
    data = _Archive(archive)
    state = data.state
    before = len(data.rows)
    net = _Requests(store or RawStore(), start)
    reason = _run(data, net, jc, now)
    data.expected(now)
    state["last_run"] = {
        **net.counts,
        "started_at_utc": now.isoformat(),
        "reason": reason,
        "added": len(data.rows) - before,
        "through": next(reversed(state["covered"]), None),
    }
    data.save(start=start)
    _summary(state)
    return state


def _self_check(row):
    failures = []
    for key in ("prizes_sfc", "prizes_rj"):
        for prize in row[key] or []:
            try:
                if _number(prize["count"]) * _number(prize["amount"]) != _number(prize["total"]):
                    failures.append(prize["level"])
            except (InvalidOperation, TypeError):
                failures.append(prize["level"])
    results = _compact(row["result"])
    matches = row["matches"] or []
    if len(matches) != 14:
        failures.append("场数")
    for index, game in enumerate(matches, 1):
        if str(game["seq"]) != str(index) or game["result"] != results[index - 1 : index]:
            failures.append(f"第 {index} 场场序或赛果")
        score = game["score"]
        if score in (None, "*") or game["result"] == "*":
            continue
        parsed = re.fullmatch(r"(\d+)[:：-](\d+)", score)
        if parsed:
            h, a = map(int, parsed.groups())
            if game["result"] == ("3" if h > a else "1" if h == a else "0"):
                continue
        failures.append(f"第 {index} 场比分")
    return failures


def _local_checks(archive):
    settled = {}
    cancelled = {}
    roster = {}
    spellings = {}
    unchecked = {"结算": [], "名单": []}
    for item in _lines(archive.folder / "settled.jsonl"):
        key = item["issue_no"]
        if key not in archive.rows:
            unchecked["结算"].append(key)
            continue
        results = _compact(archive.rows[key]["result"])
        for game in item["rows"]:
            seq = int(game["seq"])
            official = results[seq - 1 : seq] if seq > 0 else ""
            if official == "*":
                cancelled.setdefault(key, []).append(seq)
            elif not official or {"h": "3", "d": "1", "a": "0"}.get(game["actual"]) != official:
                settled.setdefault(key, []).append(
                    {"seq": seq, "official": official, "actual": game["actual"]}
                )
    for path in archive.folder.glob("?????/sfc.json"):
        key = path.parent.name
        if key not in archive.rows:
            unchecked["名单"].append(key)
            continue
        matches = archive.rows[key]["matches"] or []
        rows = json.loads(path.read_bytes())["rows"]
        if [str(m["seq"]) for m in matches] != [str(m["seq"]) for m in rows]:
            roster[key] = ["场序或场数不同"]
        by_seq = {str(m["seq"]): m for m in matches}
        for game in rows:
            seq = game["seq"]
            if str(seq) not in by_seq:
                continue
            for side in ("home", "away"):
                name = by_seq[str(seq)][side]
                if name != game[side]:
                    spellings.setdefault(key, []).append(
                        {"seq": seq, "side": side, "official": name, "local": game[side]}
                    )
    return settled, cancelled, roster, spellings, unchecked


def _gaps(state, rows):
    gaps = {k: v["status"] for k, v in state["pending"].items() if k >= FIRST_2023}
    # The official annual maximum is unknown until we reach the next year.
    # Do not invent 190 draws per year from the search estimate.
    last_by_year = {}
    for key in sorted(rows.keys() | gaps.keys()):
        if key >= FIRST_2023:
            last_by_year[key[:2]] = int(key[2:])
    for year in range(23, int(max(last_by_year, default="23")) + 1):
        suffix = last_by_year.get(str(year))
        if suffix is None:
            gaps[f"20{year} 年"] = "尚未采到"
            continue
        for number in range(1, suffix + 1):
            key = f"{year}{number:03}"
            if key not in rows:
                gaps.setdefault(
                    key,
                    "官方列表缺期"
                    if key in state["covered"] or (state["covered"] and key >= state["covered"][-1])
                    else "尚未补到",
                )
    return dict(sorted(gaps.items()))


def _half_summary(pending):
    years = {}
    for key, games in sorted(pending.items()):
        year = years.setdefault(_year(key), {"期数": 0, "场数": 0})
        year["期数"] += 1
        year["场数"] += len(games)
    return {"期数": len(pending), "场数": sum(map(len, pending.values())), "各年": years}


def report(archive, *, database=None):
    data = _Archive(archive)
    state, rows = data.state, data.rows
    settled, cancelled, roster, names, unchecked = _local_checks(data)
    failures = {k: errors for k, r in sorted(rows.items()) if (errors := _self_check(r))}
    checks, rereads = _check_history(data.folder)
    differences, blanks = {}, {}
    for key, row in checks.items():
        for name, field in _differences(row).items():
            kind = blanks if _not_given(name, field) else differences
            kind.setdefault(key, {})[name] = field
    teams = {
        match[side]
        for row in rows.values()
        for match in row["matches"] or []
        for side in ("home", "away")
        if match[side]
    }
    # Keep the old saved report for draws-only archives with no match evidence.
    legacy = (
        database is None
        and not (data.folder / "draws-half.jsonl").exists()
        and not (data.folder.parent / "feed_manifest.json").is_file()
    )
    if legacy:
        half = _half_summary(state["half_pending"])
    else:
        from zucai.sfc_draws_half import summary

        half = summary(data, database)
    result = {
        "总期数": len(rows),
        "各年期数": dict(sorted(Counter(map(_year, rows)).items())),
        "最早": min(rows, default=None),
        "最新": max(rows, default=None),
        "2023年以来": {
            "期数": sum(k >= FIRST_2023 for k in rows),
            "连续读到": next(reversed(state["covered"]), None),
            "已连续读到23001": FIRST_2023 in state["covered"],
            "23001所在页": state["boundary"]["status"],
            "自检不一致期数": sum(k >= FIRST_2023 for k in failures),
            "官方采集状态": state["official"].get("status", "未读"),
        },
        "2023年以来缺期": _gaps(state, rows),
        "各年来源有空项期数": dict(
            sorted(Counter(_year(k) for k, row in rows.items() if row["missing"]).items())
        ),
        "半场比分待补": half,
        "尚无官方记录未比": unchecked,
        "结算不一致期数": len(settled),
        "结算差异": settled,
        "取消未比": cancelled,
        "名单场序不一致期数": len(roster),
        "名单场序差异": roster,
        "队名写法差异": names,
        "自检不一致期数": len(failures),
        "自检差异": failures,
        "500网核对期数": len(checks),
        "500网重读次数": rereads,
        "500网不一致期数": len(differences),
        "500网差异": differences,
        "500网没给销售额": blanks,
        "不同队名数": len(teams),
    }
    if legacy:
        state["report"] = result
        data.save()
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["report"])
    parser.add_argument("--archive", required=True, type=Path)
    args = parser.parse_args(argv)
    sys.stdout.write(json.dumps(report(args.archive), ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
