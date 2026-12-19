"""Read-only Actions probe for historical draw records. No data branch or database."""

import argparse
import hashlib
import json
import math
import os
import time
from datetime import UTC, datetime
from decimal import Decimal
from html import escape
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit

import requests
from urllib3.exceptions import HTTPError
from urllib3.response import HTTPResponse

from zucai.backup_source_probe import MIN_INTERVAL, _robot_policy, _Robots
from zucai.cloud_probe import require_probe_actions
from zucai.okooo_probe import AGENT
from zucai.sfc_draws_pages import FIELDS, TARGETS, inspect_json, inspect_page
from zucai.sources.base import _atomic_write, make_session
from zucai.sources.sporttery import API, POOLS

DAILY = (
    requests.Request(
        "GET",
        API + "getMatchCalculatorV1.qry",
        params={"poolCode": ",".join(POOLS), "channel": "c"},
    )
    .prepare()
    .url
)
LOTTERY = "https://webapi.sporttery.cn/gateway/lottery/"
HISTORY = LOTTERY + "getHistoryPageListV1.qry?gameNo=90&provinceId=0&pageSize=30&isVerify=1&pageNo="
DRAW = LOTTERY + "getFootBallDrawInfoByDrawNumV1.qry?isVerify=1&lotteryGameNum=90&lotteryDrawNum="
ENTRY = "https://kaijiang.500.com/sfc.shtml"
MAX_BYTES = 3 * 1024 * 1024
# Reference observations from T191, including its single-source and inferred amounts.
# No missing values are inferred here or copied into the observed records.
REFERENCE = {
    "26178": {
        "赛果串": "10331313003133",
        "14场销售额": 26859726,
        "任九销售额": 19886438,
        "一等奖注数": 5,
        "一等奖单注奖金": 2406631,
        "二等奖注数": 203,
        "二等奖单注奖金": 25404,
        "任九注数": 1129,
        "任九单注奖金": 11273,
    },
    "26162": {
        "赛果串": "00310330031330",
        "14场销售额": 22316868,
        "任九销售额": 19302354,
        "一等奖注数": 1429,
        "一等奖单注奖金": 6996,
        "二等奖单注奖金": 166,
        "任九单注奖金": 132,
    },
    "26180": {
        "赛果串": "31301311330110",
        "14场销售额": 16339034,
        "任九销售额": 15226792,
        "一等奖注数": 0,
        "二等奖注数": 0,
        "任九注数": 5,
        "任九单注奖金": 1949029,
        "奖池余额": 10456982,
    },
}


def _compare(record):
    checks = {}
    for field, expected in REFERENCE.get(record.get("期号"), {}).items():
        observed = record.get(field)
        if observed is None:
            outcome = "没有"
        else:
            actual = observed
            if field != "赛果串":
                actual = Decimal(observed.replace(",", "").replace("，", ""))
            outcome = "一致" if actual == expected else "不一致"
        checks[field] = dict(reference=expected, observed=observed, outcome=outcome)
    return checks


def _chunks(response):
    # read1 returns the bytes already available. A buffered read(65536) can lose
    # the entire short prefix when the next socket read times out.
    stream = response.raw
    if isinstance(stream, HTTPResponse) and hasattr(stream, "read1"):
        while chunk := stream.read1(65536, decode_content=True):
            yield chunk
    else:
        yield from response.iter_content(chunk_size=65536)


def _receive(adapter, row, headers, dest):
    """One anonymous GET. No session cookies, redirects or retries. Never save sentinels."""
    request = requests.Request("GET", row["url"], headers=headers).prepare()
    row.update(observed_utc=datetime.now(UTC).isoformat(), http_status=None, headers={})
    raw = bytearray()
    started = time.monotonic()
    response = None
    try:
        with adapter.send(request, stream=True, timeout=15) as response:
            version = getattr(response.raw, "version", None)
            row.update(
                http_status=response.status_code,
                http_version={10: "HTTP/1.0", 11: "HTTP/1.1", 20: "HTTP/2"}.get(version, version),
                content_type=response.headers.get("Content-Type"),
                location=response.headers.get("Location"),
                headers={
                    key: None if key.lower() == "set-cookie" else value
                    for key, value in response.headers.items()
                },
            )
            for chunk in _chunks(response):
                if len(raw) + len(chunk) > MAX_BYTES:
                    row.update(reason="响应超过 3 MiB", bytes_at_least=len(raw) + len(chunk))
                    return None
                raw.extend(chunk)
    except (requests.RequestException, HTTPError, HTTPException, OSError, ValueError) as exc:
        row.update(transport_error=type(exc).__name__, reason=type(exc).__name__)
    finally:
        row["elapsed_s"] = round(time.monotonic() - started, 4)

    # Content-Length counts bytes before decompression. The hash and .bin
    # describe the decoded body as in T191, including an interrupted prefix.
    stream = response.raw if response is not None else None
    wire = stream.tell() if isinstance(stream, HTTPResponse) else len(raw)
    row.update(wire_bytes=wire, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    if response is None:
        return None
    if dest is not None:
        _atomic_write(dest, raw)
        row["raw"] = dest.name
    length = response.headers.get("Content-Length", "")
    if "transport_error" in row:
        row["result"] = "没读全"
    elif length.isdecimal() and wire < int(length):
        row.update(result="没读全", reason="收到的字节少于 Content-Length")
    elif (
        row["http_status"] == 200
        and _html(row)
        and not _query(row)
        and b"</html>" not in raw.lower()
    ):
        row.update(result="没读全", reason="HTML 没有结束标记")
    elif row["http_status"] != 200:
        row["reason"] = f"HTTP {row['http_status']}"
    if row.get("result") == "没读全":
        return None
    return bytes(raw)


def _query(row):
    url = urlsplit(row["url"])
    return url.hostname == "webapi.sporttery.cn" and url.path.endswith(".qry")


def _html(row):
    return "html" in (row.get("content_type") or "").lower()


def _json(row, raw):
    if raw is None:
        return None
    try:
        # Preserve e.g. 19886438.00 for exact comparisons and evidence.
        value = json.loads(raw, parse_float=str)
    except (ValueError, RecursionError):
        row["is_json"] = False
        if row["http_status"] == 200:
            row.update(result="没读全", reason="无法解析 JSON")
        return None
    row["is_json"] = True
    return value


class _Site:
    """One fixed host and one robots policy. Wait from the end of the last read."""

    def __init__(self, adapter, output, headers, name, entry, limit, prefix):
        self.adapter, self.output, self.headers = adapter, output, headers
        self.prefix, self.limit = prefix, limit
        self.domain = urlsplit(entry).hostname
        robots = dict(url=f"https://{self.domain}/robots.txt")
        self.report = dict(name=name, entry=entry, page_requests=0, robots=[robots], pages=[])
        raw = _receive(adapter, robots, headers, output / f"{prefix}-robots.txt")
        self.policy = None
        if raw is not None and robots["http_status"] in (404, 410):
            self.policy = _Robots([], MIN_INTERVAL, [])
            robots["result"] = "无规则"
        elif raw is not None and robots["http_status"] == 200:
            try:
                self.policy = _robot_policy(raw)
            except ValueError as exc:
                robots["reason"] = str(exc)
            else:
                robots.update(result="可核实", rules=self.policy.rules)
        if self.policy is not None:
            robots.update(min_interval_s=self.policy.min_interval, utc_windows=self.policy.windows)
        else:
            robots["result"] = "无法核实"

    def decision(self, url):
        if self.policy is None:
            return "robots 读不到"
        target = requests.Request("GET", url).prepare().path_url
        if url == DAILY and not self.policy.allows(urlsplit(DAILY).path):
            return "禁止"
        return "允许" if self.policy.allows(target) else "禁止"

    def get(self, url, kind, issue=None, *, sentinel=False, control=False):
        page = dict(url=url, kind=kind, issue=issue, robots=self.decision(url), result="读不到")
        self.report["sentinels" if sentinel else "pages"].append(page)
        if page["robots"] != "允许":
            page["reason"] = page["robots"]
            return page, None
        allowed_now = self.policy.open_now()
        if allowed_now:
            time.sleep(self.policy.min_interval)
        if not allowed_now or not self.policy.open_now():
            page.update(robots="时段外", reason="不在 robots 允许的 UTC 时段内")
            return page, None
        if self.report["page_requests"] >= self.limit:
            page["reason"] = "已达请求上限"
            return page, None
        self.report["page_requests"] += 1
        number = self.report["page_requests"]
        dest = None if sentinel else self.output / f"{self.prefix}-page-{number}.bin"
        headers = {"User-Agent": AGENT} if control else self.headers
        raw = _receive(self.adapter, page, headers, dest)
        status = page["http_status"] or 0
        official = _query(page)
        if official or "json" in (page.get("content_type") or "").lower():
            raw = _json(page, raw)
        # An official .qry can serve exactly the same JSON as text/html.
        data = isinstance(raw, dict) and raw.get("errorCode") == "0"
        page["blocked"] = (
            status in (403, 429)
            or 500 <= status < 600
            or ("transport_error" in page and (official or not page["wire_bytes"]))
            or (official and status == 200 and _html(page) and not data)
        )
        return page, raw

    def sentinel(self, when):
        row, body = self.get(DAILY, when, sentinel=True)
        data = body if isinstance(body, dict) else {}
        value = data.get("value", data)
        code = data.get("errorCode")
        normal = row.get("http_status") == 200 and code == "0"
        row.update(
            normal=normal,
            is_json=row.get("is_json", False),
            errorCode=code if isinstance(code, (str, int)) else None,
            has_matchInfoList=isinstance(value, dict) and "matchInfoList" in value,
        )
        if "http_status" not in row:
            row["result"] = "未发送"
        elif row["result"] != "没读全":
            row["result"] = "正常" if normal else "异常"
        return normal


def _official(site):
    report = site.report
    report.update(daily_path="每天读竞彩名单的路径：" + site.decision(DAILY), sentinels=[])
    if not site.sentinel("探测前"):
        if not report["page_requests"]:
            report["result"] = "哨兵发不了，没探"
        else:
            report["result"] = report["alert"] = "探测前每天的地址就读不到，没探"
        return
    try:
        _guesses(site)
    finally:
        if not site.sentinel("探测后"):
            report["alert"] = "探测后每天读竞彩名单的地址读不到"


def _guesses(site):
    pending = [(HISTORY + "1", "列表首页", None)]
    pending.extend((DRAW + issue, "单期", issue) for issue in (*REFERENCE, "23001"))
    failures = 0
    while pending:
        url, kind, issue = pending.pop(0)
        page, data = site.get(url, kind, issue)
        if page.get("is_json"):
            page.update(inspect_json(data, issue, REFERENCE, page["http_status"] == 200))
        if page.get("blocked"):
            if page["result"] != "没读全":
                page["result"] = "被拦"
            site.report["stop_reason"] = "疑似被拦，停止该主机的候选请求"
            break
        if page["result"] != "数据":
            if "http_status" in page:
                if page["result"] == "读不到":
                    page["result"] = "报错"
                failures += 1
            if failures >= 2 or issue == "26178":
                site.report["stop_reason"] = "单期首个地址未取得数据或失败已达两次"
                break
        elif kind == "列表首页" and (last := page.get("total_pages", 0)) > 1:
            pending.insert(0, (HISTORY + str(last), "列表末页", None))


def _read_500(site, url, kind, issue=None, *, control=False):
    page, raw = site.get(url, kind, issue, control=control)
    if page.get("blocked"):
        site.report["stop_reason"] = "疑似被拦，停止该主机的请求"
        if page["result"] != "没读全":
            page["result"] = "被拦"
    if isinstance(raw, bytes) and page["http_status"] == 200:
        page.update(inspect_page(raw, url, site.domain))
        if issue and page.get("periods") and page["periods"] != [issue]:
            page.update(result="返回期号不符", reason="返回期号与请求不符")
    return page


def _kaijiang(site):
    entry = _read_500(site, ENTRY, "入口")
    if "links" not in entry:
        return
    links = {item["issue"]: item["url"] for item in entry["links"]}
    site.report["missing_links"] = [issue for issue in TARGETS if issue not in links]
    regular = None
    for issue in TARGETS:
        if issue not in links:
            continue
        page = _read_500(site, links[issue], "单期", issue)
        if page.get("blocked"):
            return
        if issue == "26178":
            regular = page
    if regular and "http_status" in regular:
        control = _read_500(site, links["26178"], "对照", "26178", control=True)
        site.report["control"] = dict(
            regular=regular["result"],
            control=control["result"],
            same_body=(
                regular["sha256"] == control["sha256"]
                if "raw" in regular and "raw" in control
                else None
            ),
        )


def _assessment(site):
    pages = site["pages"]
    observations = pages + site.get("sentinels", [])
    incomplete = [p for p in observations if p["result"] == "没读全"]
    outcomes = (
        "被拦",
        "返回期号不符",
        "数据",
        "普通网页但缺字段",
        "需要执行脚本",
        "普通网页且字段齐",
        "报错",
        "读不到",
    )
    result = next((s for s in outcomes if any(p["result"] == s for p in pages)), "读不到")
    if incomplete:
        result = "没读全"
    site.setdefault("result", result)
    site.update(
        decisions=sorted({p["robots"] for p in observations}),
        incomplete_count=len(incomplete),
        earliest=min((n for p in pages for n in p.get("periods", [])), default=None),
    )
    fields = {name: "要执行脚本" if result == "需要执行脚本" else "没有" for name in FIELDS}
    comparisons = {issue: [] for issue in REFERENCE}
    for page in pages:
        if page["result"] == "返回期号不符":
            continue
        for record in page.get("records", []):
            for name in record:
                fields[name] = "有"
            if checks := _compare(record):
                comparisons[record["期号"]].append(dict(raw=page["raw"], checks=checks))
        for issue, checks in page.pop("checks", {}).items():
            comparisons[issue].append(dict(raw=page["raw"], checks=checks))
        for row in [page, *page.get("json_records", [])]:
            for name, paths in row.get("fields", {}).items():
                if isinstance(paths, list):
                    fields[name] = "找到候选键"
    if not any("fields" in p or p.get("json_records") for p in pages):
        fields = {}
    site.update(fields=fields, comparisons=comparisons)
    per_page = max((p.get("period_count", 0) for p in pages), default=0)
    if per_page:
        # 762 issues since 2023 per the links counted in run 486.
        estimate = f"按约 762 期、每页 {per_page} 期，约 {math.ceil(762 / per_page)} 次"
        if per_page > 1:
            estimate += "，若需逐期详情另加约 762 次"
    else:
        estimate = "无法估计（未确认期号）"
    site["estimate"] = estimate


def _display(value):
    return escape(" ".join(str(value).split())).replace("|", "&#124;")


def _sentinel_status(row):
    if row["result"] == "未发送":
        return f"{row['kind']}哨兵未发送（{row['reason']}）"
    detail = [f"HTTP {row['http_status']}" if row["http_status"] else "无响应"]
    if row["errorCode"] is not None:
        detail.append(f"errorCode={_display(row['errorCode'])}")
    elif row["is_json"]:
        detail.append("缺 errorCode")
    if row.get("reason") and row["reason"] not in detail:
        detail.append(row["reason"])
    return f"{row['kind']}{row['result']}（{'，'.join(detail)}）"


def _site_notes(site):
    pages = site["pages"]
    if not pages and not site["incomplete_count"]:
        return []
    lines = ["", f"## {site['name']}"]
    if site.get("stop_reason"):
        lines += ["", site["stop_reason"]]
    if site.get("missing_links"):
        lines += ["", "入口页未找到链接：" + "、".join(site["missing_links"])]
    if pages:
        lines += ["", "| 页面 | HTTP | 结果 | 说明 |", "|---|---|---|---|"]
    for page in pages:
        label = page["kind"] + (page["issue"] or "")
        notes = []
        if page.get("reason") and not page["reason"].startswith("HTTP "):
            notes.append(page["reason"])
        if page.get("errorCode") is not None:
            notes.append(f"errorCode={_display(page['errorCode'])}")
        if page.get("blocked") and page["result"] == "没读全":
            notes.append("疑似被拦")
        lines.append(
            f"| {label} | {page.get('http_status') or '—'} | {page['result']} | "
            f"{'，'.join(notes)} |"
        )
    if site["incomplete_count"]:
        lines.append("")
        keys = ("Content-Length", "Content-Encoding", "Transfer-Encoding", "Connection")
        for page in pages + site.get("sentinels", []):
            if page["result"] != "没读全":
                continue
            headers = requests.structures.CaseInsensitiveDict(page["headers"])
            detail = "，".join(f"{k}={_display(headers.get(k, '未提供'))}" for k in keys)
            lines.append(
                f"- {page['kind']} {page['url']} 没读全，收到 {page['wire_bytes']} 字节，"
                f"{page['reason']}，{detail}"
            )
    if control := site.get("control"):
        same = {True: "相同", False: "不同", None: "无法比较"}[control["same_body"]]
        lines += [
            "",
            f"26178 常规请求头为「{control['regular']}」，"
            f"对照为「{control['control']}」，正文{same}。",
        ]
    return lines


def _summary(report):
    official = report["candidates"][0]
    statuses = report["sentinel_status"]
    lines = [
        (f"**{report['alert']}**　{statuses}" if "alert" in report else "# 往期开奖记录来源探测"),
        "",
        official["daily_path"],
        "",
    ]
    if "alert" not in report:
        lines += [statuses, ""]
    lines += [
        "| 候选 | robots | 请求数 | 没读全几页 | 结论 | 最早读到 | "
        "2023 年起请求估计 | 三期逐页核对 |",
        "|---|---|---:|---:|---|---|---|---|",
    ]
    for site in report["candidates"]:
        outcomes = [
            check["outcome"]
            for rows in site["comparisons"].values()
            for row in rows
            for check in row["checks"].values()
        ]
        if not outcomes:
            checks = "未取得"
        elif "sentinels" in site:
            found = sum(value in {"一致", "四舍五入后一致"} for value in outcomes)
            checks = f"按值找到 {found}/{len(outcomes)} 项"
        else:
            compared = len(outcomes) - outcomes.count("没有")
            checks = f"差异 {outcomes.count('不一致')}/{compared} 项" if compared else "未取得"
        lines.append(
            f"| {site['name']} | {'、'.join(site['decisions'])} | {site['page_requests']} "
            f"| {site['incomplete_count']} | {site['result']} | {site['earliest'] or '未确认'} "
            f"| {site['estimate']} | {checks} |"
        )
    for site in report["candidates"]:
        lines.extend(_site_notes(site))
    return "\n".join(
        [*lines, "", "按值找到的键仅供核对，不能据此确认字段含义。逐页结果见 probe.json。", ""]
    )


def collect(output):
    output.mkdir(parents=True, exist_ok=True)
    started = datetime.now(UTC).isoformat()
    # Copy only the default headers. Send prepared requests directly through
    # the zero-retry adapter, never through the session's retrying adapters.
    with make_session() as session:
        headers = dict(session.headers)
    adapter = requests.adapters.HTTPAdapter(max_retries=0)
    try:
        official = _Site(
            adapter,
            output,
            {**headers, "Referer": "https://www.sporttery.cn/"},
            "官方数据地址",
            HISTORY + "1",
            8,
            1,
        )
        _official(official)
        kaijiang = _Site(adapter, output, headers, "500 开奖页（核对）", ENTRY, 7, 2)
        _kaijiang(kaijiang)
    finally:
        adapter.close()
    candidates = [official.report, kaijiang.report]
    for site in candidates:
        _assessment(site)
    report = {}
    if "alert" in official.report:
        report["alert"] = official.report["alert"]
    report.update(
        sentinel_status="，".join(map(_sentinel_status, official.report["sentinels"])),
        started_utc=started,
        user_agent=headers["User-Agent"],
        control_agent=AGENT,
        page_requests=sum(s["page_requests"] for s in candidates),
        candidates=candidates,
    )
    evidence = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    _atomic_write(output / "probe.json", evidence.encode())
    summary = _summary(report)
    _atomic_write(output / "README.md", summary.encode())
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(path).open("a", encoding="utf-8") as stream:
            stream.write(summary)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    require_probe_actions()
    try:
        options = json.loads(os.environ.get("DISPATCH_OPTIONS", "{}"), object_pairs_hook=tuple)
    except json.JSONDecodeError:
        parser.error("options 必须为 JSON 对象")
    if os.environ.get("ZUCAI_OPERATION") != "probe" or options != (("probe_kind", "sfc-draws"),):
        parser.error('仅支持 operation=probe 和 {"probe_kind":"sfc-draws"}')
    if "alert" in collect(args.out):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
