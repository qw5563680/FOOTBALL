"""T191-1: only synthetic responses, no network, credentials or production data."""

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
import requests

from test_stats_workflow import jobs
from test_t61_workflow import enabled_jobs
from zucai import sfc_draws_probe as probe
from zucai.sources import base

FIXTURES = Path(__file__).parents[1] / "data/fixtures/t191"
ROOT = "https://www.sporttery.cn"
ENTRY = probe.CANDIDATES[0][1]
ROBOTS = ROOT + "/robots.txt"


def sample(filename):
    return (FIXTURES / f"合成-{filename}").read_bytes()


@pytest.fixture
def offline(monkeypatch, tmp_path):
    calls, routes = [], {}
    clock = SimpleNamespace(now=0)

    def sleep(seconds):
        clock.now += seconds

    def send(self, request, **kwargs):
        assert kwargs == {"stream": True, "timeout": 15}
        assert self.max_retries.total == 0
        assert set(request.headers) == {"User-Agent"}
        calls.append((request.url, clock.now))
        status, filename = routes[request.url]
        if status == "timeout":
            raise requests.Timeout()
        response = requests.Response()
        response.status_code = status
        response.headers["Content-Type"] = "text/html"
        if status == 302:
            response.headers["Location"] = "/no-follow"
        response._content = sample(filename)
        response._content_consumed = True
        return response

    monkeypatch.setattr(base, "time", SimpleNamespace(monotonic=lambda: clock.now, sleep=sleep))
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    monkeypatch.setattr(probe, "CANDIDATES", probe.CANDIDATES[:1])
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    return routes, calls


def test_detail_order_limits_and_raw_evidence(offline, tmp_path):
    routes, calls = offline
    child = "https://history.sporttery.cn"
    routes.update(
        {
            ROBOTS: (200, "允许.txt"),
            ENTRY: (200, "入口.html"),
            ROOT + "/draw?issue=26178": (200, "齐全.html"),
            ROOT + "/draw?issue=26162": (200, "缺项.html"),
            ROOT + "/draw?issue=26180": (302, "不可读.html"),
            ROOT + "/history?p=1": (200, "首页.html"),
            ROOT + "/history?p=42": (200, "尾页.html"),
            child + "/robots.txt": (404, "不可读.html"),
            child + "/draw?issue=23001": (200, "最早.html"),
            ROOT + "/rules": (200, "规则.html"),
        }
    )
    site = probe.collect(tmp_path)["candidates"][0]
    assert [url for url, _ in calls] == list(routes)
    assert [t for _, t in calls] == list(range(0, 50, 5))
    assert site["result"] == "普通网页且字段齐"
    assert set(site["fields"].values()) == {"有"}
    assert site["earliest"] == "23001"
    assert "每页 2 期" in site["estimate"]
    assert site["page_requests"] == 8
    assert (tmp_path / site["robots"][0]["raw"]).read_bytes() == sample("允许.txt")
    pages = {page["url"]: page for page in site["pages"]}
    assert pages[ROOT + "/history?p=1"]["periods"] == ["26178", "26180"]
    assert pages[ROOT + "/rules"]["rules"]
    redirect = pages[ROOT + "/draw?issue=26180"]
    assert redirect["http_status"] == 302 and redirect["location"] == "/no-follow"
    full = pages[ROOT + "/draw?issue=26178"]
    assert full["bytes"] == len(sample("齐全.html"))
    assert full["sha256"] == hashlib.sha256(sample("齐全.html")).hexdigest()
    assert full["title"] == "胜负彩第26178期"
    assert (full["table_count"], full["script_count"]) == (2, 0)
    assert full["content_type"] == "text/html"
    assert (tmp_path / full["raw"]).read_bytes() == sample("齐全.html")
    record = full["records"][0]
    assert record["对阵"][-1] == {"场序": "14", "主队": "主14", "客队": "客14"}
    assert record["开奖日期"] == "2026年12月03日"
    assert record["奖池余额"] == "123,456"
    checks = site["comparisons"]
    assert all(item["outcome"] == "一致" for item in checks["26178"][0]["checks"].values())
    mismatch = checks["26162"][0]["checks"]
    assert mismatch["赛果串"]["outcome"] == "一致"
    assert mismatch["一等奖单注奖金"]["outcome"] == "不一致"
    assert mismatch["任九销售额"]["outcome"] == "没有"
    assert checks["26180"][0]["checks"]["一等奖注数"]["outcome"] == "一致"
    assert json.loads((tmp_path / "probe.json").read_bytes())["page_requests"] == 8
    assert (tmp_path / "summary.md").read_bytes() == (tmp_path / "README.md").read_bytes()


def test_mobile_subdomain_is_visited_only_under_mobile_entry(offline, tmp_path, monkeypatch):
    routes, calls = offline
    mobile = "https://m.sporttery.cn"
    sub = "https://history.m.sporttery.cn"
    mobile_entry = mobile + "/mctzc/wqkj/"
    monkeypatch.setattr(probe, "CANDIDATES", (("桌面", ENTRY), ("手机版", mobile_entry)))
    routes.update(
        {
            ROBOTS: (200, "允许.txt"),
            ENTRY: (200, "交叉入口.html"),
            mobile + "/robots.txt": (200, "允许.txt"),
            mobile_entry: (200, "交叉入口.html"),
            sub + "/robots.txt": (200, "允许.txt"),
            sub + "/public": (200, "最早.html"),
        }
    )
    report = probe.collect(tmp_path)
    assert [url for url, _ in calls] == list(routes)
    assert [site["page_requests"] for site in report["candidates"]] == [1, 2]


@pytest.mark.parametrize("status", [403, 500, 302, "timeout", 200])
def test_robots_unverifiable_skips_site(offline, tmp_path, status):
    routes, calls = offline
    routes[ROBOTS] = (status, "不可读.html")
    site = probe.collect(tmp_path)["candidates"][0]
    assert site["result"] == "读不到"
    assert calls == [(ROBOTS, 0)]
    assert site["robots"][0]["result"] == "无法核实"


def test_closed_visit_window(offline, tmp_path):
    routes, calls = offline
    routes[ROBOTS] = (200, "时段外.txt")
    site = probe.collect(tmp_path)["candidates"][0]
    assert calls == [(ROBOTS, 0)] and site["decisions"] == ["时段外"]


def test_denied_paths_including_query_never_requested(offline, tmp_path, monkeypatch):
    routes, calls = offline
    for path in ("/deny", "/draw?issue=23002"):
        monkeypatch.setattr(probe, "CANDIDATES", (("测试", ROOT + path),))
        routes[ROBOTS] = (200, "允许.txt")
        site = probe.collect(tmp_path)["candidates"][0]
        assert site["decisions"] == ["禁止"]
    assert [url for url, _ in calls] == [ROBOTS, ROBOTS]


@pytest.mark.parametrize(
    ("filename", "result"),
    [("缺项.html", "普通网页但缺字段"), ("脚本.html", "需要执行脚本")],
)
def test_static_data_or_script_evidence_only(offline, tmp_path, filename, result):
    routes, calls = offline
    routes.update({ROBOTS: (410, "不可读.html"), ENTRY: (200, filename)})
    site = probe.collect(tmp_path)["candidates"][0]
    assert calls == [(ROBOTS, 0), (ENTRY, 3)]
    assert site["result"] == result
    if result == "需要执行脚本":
        page = site["pages"][0]
        assert page["scripts"] == [ROOT + "/assets/draw.js"]
        assert page["interfaces"] == [ROOT + "/api/draw?issue=1", ROOT + "/feed?kind=sfc"]
        assert site["fields"]["对阵"] == "要执行脚本"
    else:
        assert site["fields"]["对阵"] == "没有"


def test_oversized_pages_are_rejected(offline, tmp_path, monkeypatch):
    routes, calls = offline
    routes.update({ROBOTS: (200, "允许.txt"), ENTRY: (200, "齐全.html")})
    assert probe.MAX_BYTES == 3 * 1024 * 1024
    monkeypatch.setattr(probe, "MAX_BYTES", len(sample("齐全.html")) - 1)
    page = probe.collect(tmp_path)["candidates"][0]["pages"][0]
    assert len(calls) == 2 and page["result"] == "读不到"
    assert "3 MiB" in page["reason"] and "raw" not in page


def test_total_budget_excludes_robots_and_includes_failed_pages(offline, tmp_path, monkeypatch):
    routes, calls = offline
    sites = [(f"候选{i}", f"https://{i}.example.org/") for i in range(5)]
    monkeypatch.setattr(probe, "CANDIDATES", sites)
    for _, root in sites:
        routes[root + "robots.txt"] = (404, "不可读.html")
        routes[root] = (200, "超额链接.html")
        for i in range(15):
            routes[root + f"past?p={i}"] = (500, "不可读.html")
    report = probe.collect(tmp_path)
    assert len(calls) == 35 and report["page_requests"] == 30
    for site in report["candidates"]:
        assert 1 <= site["page_requests"] <= 8
        times = [t for url, t in calls if urlsplit(url).netloc == urlsplit(site["entry"]).netloc]
        assert times == [times[0] + 3 * i for i in range(len(times))]


def test_isolated_actions_job():
    job = jobs()["sfc-draws-probe"]
    assert enabled_jobs("sfc-draws") == {"sfc-draws-probe"}
    assert "runs-on: [self-hosted, football-local]" in job
    assert "contents: read" in job and "persist-credentials: false" in job
    assert "secrets." not in job and "data/football-feeds" not in job
    assert "retention-days: 90" in job and "zucai.sfc_draws_probe" in job
    assert job.index("-cnotmatch") < job.index("actions/checkout")


def test_cli_validates_before_network(monkeypatch, tmp_path):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    monkeypatch.setenv("ZUCAI_OPERATION", "probe")
    calls = []
    monkeypatch.setattr(probe, "collect", calls.append)
    for invalid in (
        '{"probe_kind":"sfc-draws","extra":1}',
        '{"probe_kind":"wrong","probe_kind":"sfc-draws"}',
        "{}",
    ):
        monkeypatch.setenv("DISPATCH_OPTIONS", invalid)
        with pytest.raises(SystemExit):
            probe.main(["--out", str(tmp_path)])
    assert not calls
    monkeypatch.setenv("DISPATCH_OPTIONS", '{"probe_kind":"sfc-draws"}')
    probe.main(["--out", str(tmp_path)])
    assert calls == [tmp_path]
