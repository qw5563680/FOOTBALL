"""Read-only Actions probe for historical draw records. No data branch or database."""

import argparse
import hashlib
import json
import math
import os
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

import requests

from zucai.backup_source_probe import MIN_INTERVAL, _robot_policy, _Robots
from zucai.cloud_probe import require_probe_actions
from zucai.okooo_probe import AGENT
from zucai.sfc_draws_pages import FIELDS, inspect_page
from zucai.sources.base import RateLimiter, _atomic_write

CANDIDATES = (
    ("竞彩网传统足彩", "https://www.sporttery.cn/ctzc/ctzq/index.html"),
    ("竞彩网手机版", "https://m.sporttery.cn/mctzc/wqkj/"),
    ("中国体彩网", "https://www.lottery.gov.cn/"),
    ("500 开奖页（核对）", "https://kaijiang.500.com/sfc.shtml"),
    ("500 历史表（核对）", "https://zx.500star.com/zc/lskj.shtml"),
)
RULES_URL = "https://www.lottery.gov.cn/bzzx/yxgz/20191119/10046776.html"
SITE_LIMIT = 8
TOTAL_LIMIT = 30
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


def _priority(link):
    issue, kind = link["issue"], link["kind"]
    if kind == "单期":
        if issue in REFERENCE:
            return (0, list(REFERENCE).index(issue))
        return (3, issue)
    if kind == "列表":
        return (1, link["label"] not in {"首页", "第一页"})
    return ({"入口": -1, "末页": 2, "规则": 4, "栏目": 5}[kind], 0)


def _receive(adapter, row, output, filename):
    row.update(observed_utc=datetime.now(UTC).isoformat(), http_status=None)
    try:
        # One anonymous request. The adapter does not follow Location, even to read its body.
        request = requests.Request("GET", row["url"], headers={"User-Agent": AGENT}).prepare()
        with adapter.send(request, stream=True, timeout=15) as response:
            row.update(
                http_status=response.status_code,
                content_type=response.headers.get("Content-Type"),
                location=response.headers.get("Location"),
            )
            raw = bytearray()
            for chunk in response.iter_content(chunk_size=65536):
                if len(raw) + len(chunk) > MAX_BYTES:
                    row.update(reason="响应超过 3 MiB", bytes_at_least=len(raw) + len(chunk))
                    return None
                raw.extend(chunk)
    except (requests.RequestException, ValueError) as exc:
        row.update(reason=type(exc).__name__)
        return None
    row.update(raw=filename, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    _atomic_write(output / filename, raw)
    if row["http_status"] != 200:
        row.update(reason=f"HTTP {row['http_status']}")
    return bytes(raw)


class _Site:
    def __init__(self, adapter, output, index, name, root, budget):
        self.adapter = adapter
        self.output = output
        self.index = index
        self.root = root
        self.domain = urlsplit(root).hostname.removeprefix("www.")
        self.limiter = RateLimiter(MIN_INTERVAL)
        self.policies = {}
        self.budget = min(SITE_LIMIT, budget)
        self.report = dict(name=name, entry=root, page_requests=0, robots=[], pages=[])

    def _robots(self, host):
        if host in self.policies:
            return self.policies[host]
        row = dict(url=f"https://{host}/robots.txt")
        self.report["robots"].append(row)
        self.limiter.wait()
        raw = _receive(
            self.adapter, row, self.output, f"{self.index}-robots-{len(self.policies)}.txt"
        )
        rules = None
        if raw is not None and row["http_status"] in (404, 410):
            rules = _Robots([], MIN_INTERVAL, [])
            row.update(result="无规则")
        elif raw is not None and row["http_status"] == 200:
            try:
                rules = _robot_policy(raw)
            except ValueError as exc:
                row.update(reason=str(exc))
            else:
                row.update(result="可核实", rules=rules.rules)
        if rules is not None:
            row.update(min_interval_s=rules.min_interval, utc_windows=rules.windows)
            self.limiter.min_interval_s = max(self.limiter.min_interval_s, rules.min_interval)
        else:
            row.update(result="无法核实")
        self.policies[host] = rules
        return rules

    def _page(self, link):
        page = {**link, "result": "读不到", "robots": "未核实"}
        self.report["pages"].append(page)
        url = link["url"]
        host = urlsplit(url).hostname
        if host not in self.policies and len(self.policies) >= SITE_LIMIT:
            page.update(reason="候选子域过多")
            return []
        policy = self._robots(host)
        if policy is None:
            page.update(reason="robots 无法核实，跳过该域")
            return []
        try:
            target = requests.Request("GET", url).prepare().path_url
        except (requests.RequestException, ValueError):
            page.update(reason="链接无效")
            return []
        if not policy.allows(target):
            page.update(robots="禁止", reason="robots 禁止")
            return []
        if not policy.open_now():
            page.update(robots="时段外", reason="不在 robots 允许的 UTC 时段内")
            return []
        self.limiter.wait()
        if not policy.open_now():
            page.update(robots="时段外", reason="不在 robots 允许的 UTC 时段内")
            return []
        page.update(robots="允许")
        self.report["page_requests"] += 1
        number = self.report["page_requests"]
        raw = _receive(self.adapter, page, self.output, f"{self.index}-page-{number}.bin")
        if raw is None:
            return []
        inspection = inspect_page(raw, url, self.domain)
        if page["http_status"] != 200:
            for key in ("title", "script_count", "table_count"):
                page[key] = inspection.get(key)
            return []
        page.update(inspection)
        return page.get("links", [])

    def run(self):
        links = {self.root: dict(url=self.root, kind="入口", issue=None)}
        checked = set()
        done = set()
        other_hosts = {urlsplit(url).hostname for _, url in CANDIDATES if url != self.root}
        while links and self.report["page_requests"] < self.budget:
            link = min(links.values(), key=_priority)
            url = link["url"]
            del links[url]
            checked.add(url)
            kind = link["kind"]
            # Reserve one slot per target. Duplicate archives cannot displace the last page.
            slot = link["issue"] if kind == "单期" and link["issue"] in REFERENCE else kind
            if slot in done:
                continue
            found = self._page(link)
            if kind == "入口" and self.domain == "lottery.gov.cn":
                # T191 also names this published game introduction directly.
                if self.report["pages"][-1]["result"] != "读不到":
                    links[RULES_URL] = dict(url=RULES_URL, kind="规则", issue=None)
            if kind != "栏目" and self.report["pages"][-1]["robots"] == "允许":
                done.add(slot)
            for item in found:
                host = urlsplit(item["url"]).hostname
                # The mobile entry owns its own host and children, including links from www.
                if item["url"] not in checked and not any(
                    host == other or host.endswith("." + other) for other in other_hosts
                ):
                    links.setdefault(item["url"], item)
        self.report["pending"] = len(links)
        self.report.update(_assessment(self.report["pages"]))
        return self.report


def _assessment(pages):
    outcomes = ("普通网页且字段齐", "普通网页但缺字段", "需要执行脚本", "读不到")
    records = [(p, r) for p in pages for r in p.get("records", [])]
    periods = sorted({record["期号"] for _, record in records if "期号" in record})
    result = min((p["result"] for p in pages), key=outcomes.index)
    if not any(row.keys() - {"期号"} for _, row in records) and any(
        p["result"] == "需要执行脚本" for p in pages
    ):
        result = "需要执行脚本"
    absent = "要执行脚本" if result == "需要执行脚本" else "没有"
    fields = {
        field: "有" if any(record.get(field) for _, record in records) else absent
        for field in FIELDS
    }
    comparisons = {issue: [] for issue in REFERENCE}
    for page, record in records:
        if checks := _compare(record):
            comparisons[record["期号"]].append(dict(raw=page["raw"], checks=checks))
    largest = max(pages, key=lambda page: page.get("period_count", 0))
    per_page = largest.get("period_count", 0)
    if per_page and any(row.get("赛果串") and row.get("期号") for _, row in records):
        # T191 counts about 700+ issues since 2023, 184 so far in 2026.
        estimate = f"按约 740 期、每页 {per_page} 期，约 {math.ceil(740 / per_page)} 次"
        if per_page > 1 and largest["result"] != outcomes[0]:
            estimate += "，若需逐期详情另加约 740 次"
    else:
        estimate = f"无法估计（{result}，未确认期号和赛果）"
    return dict(
        result=result,
        decisions=sorted({page["robots"] for page in pages}),
        fields=fields,
        earliest=periods[0] if periods else None,
        estimate=estimate,
        comparisons=comparisons,
    )


def _summary(report):
    lines = [
        "# 往期开奖记录来源探测",
        "",
        "| 候选 | robots | 页数 | 结论 | 最早读到 | 2023 年起请求估计 | 差异/可比项 |",
        "|---|---|---:|---|---|---|---:|",
    ]
    for site in report["candidates"]:
        outcomes = [
            check["outcome"]
            for rows in site["comparisons"].values()
            for row in rows
            for check in row["checks"].values()
        ]
        compared = len(outcomes) - outcomes.count("没有")
        differences = f"{outcomes.count('不一致')}/{compared}" if compared else "未取得"
        lines.append(
            f"| {site['name']} | {'、'.join(site['decisions'])} | {site['page_requests']} "
            f"| {site['result']} | {site['earliest'] or '未确认'} | {site['estimate']} "
            f"| {differences} |"
        )
    lines += [
        "",
        "差异只计实际可比项。逐字段结果、各期缺项和路径判定见 probe.json。",
        "请求估计不含 robots、重定向和重试，最早读到的期号不代表已核实完整历史。",
        "",
    ]
    return "\n".join(lines)


def collect(output):
    output.mkdir(parents=True, exist_ok=True)
    report = dict(started_utc=datetime.now(UTC).isoformat(), user_agent=AGENT, candidates=[])
    remaining = TOTAL_LIMIT
    adapter = requests.adapters.HTTPAdapter(max_retries=0)
    try:
        for index, (name, root) in enumerate(CANDIDATES, 1):
            budget = remaining - (len(CANDIDATES) - index)
            site = _Site(adapter, output, index, name, root, budget).run()
            remaining -= site["page_requests"]
            report["candidates"].append(site)
    finally:
        adapter.close()
    report["page_requests"] = TOTAL_LIMIT - remaining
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
    collect(args.out)


if __name__ == "__main__":
    main()
