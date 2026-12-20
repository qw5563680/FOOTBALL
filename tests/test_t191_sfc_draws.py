"""T191-1 / T206: offline replay of draw evidence and simulated HTTP responses."""

import gzip
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests
from urllib3.exceptions import ProtocolError
from urllib3.response import HTTPResponse

from test_stats_workflow import jobs
from test_t61_workflow import enabled_jobs
from zucai import sfc_draws_probe as probe
from zucai.sfc_draws_pages import inspect_page
from zucai.sources import base

FIXTURES = Path(__file__).parents[1] / "data/fixtures/t191"


def sample(filename):
    return (FIXTURES / f"合成-{filename}").read_bytes()


ENTRY_500 = "https://kaijiang.500.com/sfc.shtml"
REAL_ENTRY = (FIXTURES / "真实-500开奖页-入口-26184-裁剪.html").read_bytes()
TRUNCATED = (FIXTURES / "真实-500开奖页-单期26178-没读全.bin").read_bytes()


def test_real_500_header_draw_date_and_ordered_title_pairs():
    page = inspect_page(REAL_ENTRY, ENTRY_500, "kaijiang.500.com")
    assert page["result"] == "普通网页且字段齐"
    pairs = [
        ("阿森纳", "伯恩茅斯"),
        ("桑德兰", "诺丁汉森林"),
        ("考文垂", "阿斯顿维拉"),
        ("水晶宫", "曼彻斯特联"),
        ("美因茨", "弗赖堡"),
        ("霍芬海姆", "拜仁慕尼黑"),
        ("云达不莱梅", "勒沃库森"),
        ("国际米兰", "都灵"),
        ("帕尔马", "佛罗伦萨"),
        ("那不勒斯", "AC米兰"),
        ("拉科鲁尼亚", "毕尔巴鄂竞技"),
        ("皇家社会", "赫塔费"),
        ("洛里昂", "里尔"),
        ("里昂", "马赛"),
    ]
    assert page["records"] == [
        {
            "期号": "26184",
            "开奖日期": "2026年12月14日",
            "赛果串": "31030301311330",
            "14场销售额": "20,552,662",
            "任九销售额": "20,532,116",
            "奖池余额": "9,207,593",
            "一等奖注数": "0",
            "一等奖单注奖金": "0",
            "二等奖注数": "46",
            "二等奖单注奖金": "85,785",
            "任九注数": "356",
            "任九单注奖金": "36,911",
            "对阵": [
                {"场序": str(i), "主队": home, "客队": away}
                for i, (home, away) in enumerate(pairs, 1)
            ],
        }
    ]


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

    def collect(path):
        calls.append(path)
        return {}

    monkeypatch.setattr(probe, "collect", collect)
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


WEB = "https://webapi.sporttery.cn"
KJ = "https://kaijiang.500.com"
WEB_RULES = WEB + "/robots.txt"
KJ_RULES = KJ + "/robots.txt"
DAILY = (
    WEB + "/gateway/uniform/football/getMatchCalculatorV1.qry"
    "?poolCode=had%2Chhad%2Ccrs%2Cttg%2Chafu&channel=c"
)
FIRST = (
    WEB + "/gateway/lottery/getHistoryPageListV1.qry"
    "?gameNo=90&provinceId=0&pageSize=30&isVerify=1&pageNo=1"
)
LAST = FIRST[:-1] + "32"
SINGLE = (
    WEB + "/gateway/lottery/getFootBallDrawInfoByDrawNumV1.qry"
    "?isVerify=1&lotteryGameNum=90&lotteryDrawNum="
)
ISSUES = ("26178", "26162", "26180", "23001")
DETAILS = [KJ + f"/shtml/sfc/{issue}.shtml" for issue in (*ISSUES, "01001")]
OK = (200, "哨兵.json")
EMPTY = (200, "空名单.json")
ERROR = (200, "报错.json")
DENIED = (403, "不可读.html")
NOT_FOUND = (404, "不可读.html")


class BrokenStream(io.BytesIO):
    def read1(self, size):
        if self.tell():
            raise ProtocolError("stream ended early")
        return super().read1(size)

    read = read1


@pytest.fixture
def offline(monkeypatch, tmp_path):
    calls = []
    routes = {WEB_RULES: DENIED, KJ_RULES: DENIED}
    clock = SimpleNamespace(now=0)

    def sleep(seconds):
        clock.now += seconds

    def send(self, request, **kwargs):
        assert kwargs == {"stream": True, "timeout": 15}
        assert self.max_retries.total == 0
        assert request.method == "GET"
        assert "Cookie" not in request.headers and "Authorization" not in request.headers
        calls.append((request.url, clock.now, dict(request.headers)))
        route = routes[request.url]
        if isinstance(route, list):
            route = route.pop(0)
        if isinstance(route, Exception):
            raise route
        status, file, *extra = route
        content = file if isinstance(file, bytes) else sample(file)
        mime = "text/html"
        if isinstance(file, str):
            if file.endswith(".json"):
                mime = "application/json"
            if file.endswith(".txt"):
                mime = "text/plain"
        response = requests.Response()
        response.status_code = status
        response.headers.update(
            {"Content-Type": mime, "sEt-CoOkIe": "do-not-copy=secret", "X-Test": "retained"}
        )
        if status == 302:
            response.headers["Location"] = "/no-follow"
        if extra:
            response.headers.update(extra[0])
        stream = BrokenStream if len(extra) > 1 else io.BytesIO
        response.raw = HTTPResponse(
            body=stream(content),
            version=11,
            headers=response.headers,
            preload_content=False,
            enforce_content_length=False,
        )
        return response

    monkeypatch.setattr(probe, "time", SimpleNamespace(monotonic=lambda: clock.now, sleep=sleep))
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    monkeypatch.setenv("ZUCAI_OPERATION", "probe")
    monkeypatch.setenv("DISPATCH_OPTIONS", '{"probe_kind":"sfc-draws"}')
    return routes, calls


def full_routes(routes):
    routes.update(
        {
            WEB_RULES: (200, "允许.txt"),
            DAILY: [OK, EMPTY],
            FIRST: (200, "官方列表.json"),
            LAST: (200, "官方末页.json"),
            SINGLE + "26178": (200, "官方单期.json"),
            SINGLE + "26162": (200, "官方26162.json"),
            SINGLE + "26180": (200, "官方26180.json"),
            SINGLE + "23001": (200, "官方23001.json"),
            KJ_RULES: NOT_FOUND,
            ENTRY_500: (200, REAL_ENTRY),
            DETAILS[0]: [(200, "齐全.html"), (200, TRUNCATED)],
            DETAILS[1]: (200, "缺项.html"),
            DETAILS[2]: (302, "不可读.html"),
            DETAILS[3]: (200, "最早.html"),
            DETAILS[4]: NOT_FOUND,
        }
    )


def test_total_budget_excludes_robots_and_includes_failed_pages(offline, tmp_path):
    routes, calls = offline
    full_routes(routes)
    probe.main(["--out", str(tmp_path)])
    report = json.loads((tmp_path / "probe.json").read_bytes())
    assert report["page_requests"] == 15
    assert [s["page_requests"] for s in report["candidates"]] == [8, 7]
    expected = [
        WEB_RULES,
        DAILY,
        FIRST,
        LAST,
        *(SINGLE + i for i in ISSUES),
        DAILY,
        KJ_RULES,
        ENTRY_500,
        *DETAILS,
        DETAILS[0],
    ]
    assert [url for url, _, _ in calls] == expected
    assert [t for _, t, _ in calls[:9]] == list(range(0, 45, 5))
    assert [t for _, t, _ in calls[9:]] == list(range(40, 64, 3))
    with base.make_session() as session:
        normal = dict(session.headers)
    for url, _, headers in calls[:-1]:
        if url.startswith(WEB):
            assert headers == {**normal, "Referer": "https://www.sporttery.cn/"}
        else:
            assert headers == normal
    assert calls[-1][2] == {"User-Agent": "ZucaiResearch/0.1"}
    assert (tmp_path / "summary.md").read_bytes() == (tmp_path / "README.md").read_bytes()
    assert "探测后每天读竞彩名单的地址读不到" not in (tmp_path / "summary.md").read_text()
    for file in tmp_path.iterdir():
        assert b"sentinel-body-only" not in file.read_bytes()
        assert b"do-not-copy" not in file.read_bytes()
    before, after = report["candidates"][0]["sentinels"]
    assert before["has_matchInfoList"] and not after["has_matchInfoList"]
    for sentinel in (before, after):
        assert sentinel["normal"] and sentinel["is_json"] and sentinel["errorCode"] == "0"
        assert not sentinel.keys() & {"raw", "structure", "records", "fields"}
    assert len(list(tmp_path.glob("*.bin"))) == 13


def test_detail_order_limits_and_raw_evidence(offline, tmp_path):
    routes, _ = offline
    full_routes(routes)
    site = probe.collect(tmp_path)["candidates"][1]
    assert site["result"] == "没读全" and site["incomplete_count"] == 1
    assert site["earliest"] == "23001" and "每页 1 期" in site["estimate"]
    assert set(site["fields"].values()) == {"有"}
    assert (tmp_path / site["robots"][0]["raw"]).read_bytes() == sample("不可读.html")
    entry, full, _, redirect, *_, control = site["pages"]
    assert entry["periods"] == ["26184"]
    assert redirect["http_status"] == 302 and redirect["location"] == "/no-follow"
    assert full["bytes"] == len(sample("齐全.html"))
    assert full["sha256"] == hashlib.sha256(sample("齐全.html")).hexdigest()
    assert full["title"] == "胜负彩第26178期"
    assert (full["table_count"], full["script_count"]) == (2, 0)
    assert full["content_type"] == "text/html"
    assert (tmp_path / full["raw"]).read_bytes() == sample("齐全.html")
    assert full["headers"]["X-Test"] == "retained" and "sEt-CoOkIe" in full["headers"]
    assert full["http_version"] == "HTTP/1.1" and full["elapsed_s"] >= 0
    record = full["records"][0]
    assert record["对阵"][-1] == {"场序": "14", "主队": "主14", "客队": "客14"}
    assert record["开奖日期"] == "2026年12月03日" and record["奖池余额"] == "123,456"
    checks = site["comparisons"]
    assert len(checks["26178"]) == 1
    assert all(item["outcome"] == "一致" for item in checks["26178"][0]["checks"].values())
    mismatch = checks["26162"][0]["checks"]
    assert mismatch["赛果串"]["outcome"] == "一致"
    assert mismatch["一等奖单注奖金"]["outcome"] == "不一致"
    assert mismatch["任九销售额"]["outcome"] == "没有"
    assert control["result"] == "没读全"
    assert not control.keys() & {"fields", "records", "periods", "comparisons"}
    assert (tmp_path / control["raw"]).read_bytes() == TRUNCATED
    assert site["control"]["same_body"] is False
    summary = (tmp_path / "summary.md").read_text()
    assert "没读全几页" in summary and "| 7 | 1 | 没读全 |" in summary
    assert DETAILS[0] in summary and str(len(TRUNCATED)) in summary
    for key in ("Content-Length", "Content-Encoding", "Transfer-Encoding", "Connection"):
        assert key in summary


def test_only_listed_500_links_no_subdomains_or_queries(offline, tmp_path):
    routes, calls = offline
    routes.update(
        {KJ_RULES: NOT_FOUND, ENTRY_500: (200, "候选外链接.html"), DETAILS[1]: (200, "缺项.html")}
    )
    site = probe.collect(tmp_path)["candidates"][1]
    assert [u for u, _, _ in calls] == [WEB_RULES, KJ_RULES, ENTRY_500, DETAILS[1]]
    assert site["missing_links"] == ["26178", "26180", "23001", "01001"]


@pytest.mark.parametrize(
    "response",
    [
        DENIED,
        (429, "不可读.html"),
        (503, "不可读.html"),
        requests.ConnectionError(),
        requests.Timeout(),
    ],
)
def test_500_block_stops_the_host(offline, tmp_path, response):
    routes, calls = offline
    full_routes(routes)
    routes[ENTRY_500] = response
    site = probe.collect(tmp_path)["candidates"][1]
    assert site["page_requests"] == 1 and calls[-1][0] == ENTRY_500


@pytest.mark.parametrize("fail", [False, True])
def test_short_or_broken_response_saved_without_interpreting(offline, tmp_path, fail):
    routes, calls = offline
    full_routes(routes)
    headers = {"content-length": "2000", "connection": "close"} if not fail else {}
    routes[DETAILS[1]] = (200, "缺项.html", headers, *([True] if fail else []))
    site = probe.collect(tmp_path)["candidates"][1]
    page = site["pages"][2]
    assert page["result"] == "没读全" and "fields" not in page
    assert (tmp_path / page["raw"]).read_bytes() == sample("缺项.html")
    assert ("ProtocolError" if fail else "Content-Length") in page["reason"]
    assert not site["comparisons"]["26162"] and calls[-1][0] == DETAILS[0]


def test_compare_content_length_before_decompression(offline, tmp_path):
    routes, _ = offline
    data = gzip.compress(sample("齐全.html"))
    routes.update(
        {
            KJ_RULES: NOT_FOUND,
            ENTRY_500: (
                200,
                data,
                {
                    "Content-Encoding": "gzip",
                    "Content-Length": str(len(data) + 1),
                },
            ),
        }
    )
    page = probe.collect(tmp_path)["candidates"][1]["pages"][0]
    assert page["result"] == "没读全" and page["wire_bytes"] == len(data)
    assert "records" not in page


@pytest.mark.parametrize("status", [403, 500, 302, "timeout", 200])
def test_robots_unverifiable_skips_site(offline, tmp_path, status):
    routes, calls = offline
    routes[WEB_RULES] = routes[KJ_RULES] = (
        requests.Timeout() if status == "timeout" else (status, "不可读.html")
    )
    report = probe.collect(tmp_path)
    assert [u for u, _, _ in calls] == [WEB_RULES, KJ_RULES]
    assert report["candidates"][0]["result"] == "哨兵发不了，没探"
    assert report["candidates"][1]["result"] == "读不到"
    for site in report["candidates"]:
        assert site["robots"][0]["result"] == "无法核实"
    line = "每天读竞彩名单的路径：robots 读不到"
    assert all(line in (tmp_path / f).read_text() for f in ("summary.md", "probe.json"))


def test_closed_visit_window(offline, tmp_path):
    routes, calls = offline
    routes[WEB_RULES] = routes[KJ_RULES] = (200, "时段外.txt")
    report = probe.collect(tmp_path)
    assert len(calls) == 2
    assert all(s["decisions"] == ["时段外"] for s in report["candidates"])


def test_denied_paths_including_query_never_requested(offline, tmp_path):
    routes, calls = offline
    full_routes(routes)
    routes[WEB_RULES] = routes[KJ_RULES] = (200, "禁止单期.txt")
    report = probe.collect(tmp_path)
    assert SINGLE + "26162" not in [u for u, _, _ in calls]
    assert DETAILS[1] not in [u for u, _, _ in calls]
    for site in report["candidates"]:
        assert any(p["robots"] == "禁止" and p["issue"] == "26162" for p in site["pages"])


def test_disallowed_daily_path_also_disables_guesses(offline, tmp_path):
    routes, calls = offline
    routes[WEB_RULES] = (200, "禁止名单.txt")
    site = probe.collect(tmp_path)["candidates"][0]
    assert site["result"] == "哨兵发不了，没探" and site["page_requests"] == 0
    assert [u for u, _, _ in calls] == [WEB_RULES, KJ_RULES]
    assert (tmp_path / site["robots"][0]["raw"]).read_bytes() == sample("禁止名单.txt")
    assert all(
        "每天读竞彩名单的路径：禁止" in (tmp_path / f).read_text()
        for f in ("summary.md", "probe.json")
    )


@pytest.mark.parametrize(
    ("filename", "result"),
    [("缺项.html", "普通网页但缺字段"), ("脚本.html", "需要执行脚本")],
)
def test_static_data_or_script_evidence_only(offline, tmp_path, filename, result):
    routes, calls = offline
    routes.update({KJ_RULES: (410, "不可读.html"), ENTRY_500: (200, filename)})
    site = probe.collect(tmp_path)["candidates"][1]
    assert [u for u, _, _ in calls] == [WEB_RULES, KJ_RULES, ENTRY_500]
    assert site["result"] == result
    if result == "需要执行脚本":
        page = site["pages"][0]
        assert page["scripts"] == [KJ + "/assets/draw.js"]
        assert page["interfaces"] == [KJ + "/api/draw?issue=1", KJ + "/feed?kind=sfc"]
        assert site["fields"]["对阵"] == "要执行脚本"
    else:
        assert site["fields"]["对阵"] == "没有"


def test_oversized_pages_are_rejected(offline, tmp_path, monkeypatch):
    routes, calls = offline
    routes.update({KJ_RULES: (200, "允许.txt"), ENTRY_500: (200, "齐全.html")})
    assert probe.MAX_BYTES == 3 * 1024 * 1024
    monkeypatch.setattr(probe, "MAX_BYTES", len(sample("齐全.html")) - 1)
    page = probe.collect(tmp_path)["candidates"][1]["pages"][0]
    assert len(calls) == 3 and page["result"] == "读不到"
    assert "3 MiB" in page["reason"] and "raw" not in page


def test_static_history_and_rule_evidence():
    page = inspect_page(sample("首页.html"), ENTRY_500, "kaijiang.500.com")
    assert page["periods"] == ["26178", "26180"]
    assert probe._compare(page["records"][0])["一等奖注数"]["outcome"] == "一致"
    assert inspect_page(sample("规则.html"), ENTRY_500, "kaijiang.500.com")["rules"]


@pytest.mark.parametrize("failure", [DENIED, ERROR, requests.Timeout(), (200, "非JSON.txt")])
def test_bad_initial_sentinel_never_guesses(offline, tmp_path, failure):
    routes, calls = offline
    routes.update({WEB_RULES: NOT_FOUND, DAILY: failure})
    with pytest.raises(SystemExit) as error:
        probe.main(["--out", str(tmp_path)])
    assert error.value.code != 0
    assert [u for u, _, _ in calls if u.startswith(WEB)] == [WEB_RULES, DAILY]
    assert "探测前每天的地址就读不到，没探" in (tmp_path / "probe.json").read_text()


@pytest.mark.parametrize("failure", [DENIED, ERROR, requests.Timeout(), (200, "非JSON.txt")])
def test_bad_final_sentinel_publishes_warning_before_exit(offline, tmp_path, failure):
    routes, calls = offline
    routes.update({WEB_RULES: NOT_FOUND, DAILY: [EMPTY, failure], FIRST: DENIED})
    with pytest.raises(SystemExit) as error:
        probe.main(["--out", str(tmp_path)])
    assert error.value.code != 0
    assert [u for u, _, _ in calls if u.startswith(WEB)] == [WEB_RULES, DAILY, FIRST, DAILY]
    evidence = (tmp_path / "probe.json").read_text()
    warning = "探测后每天读竞彩名单的地址读不到"
    assert warning in evidence.splitlines()[1]
    assert "探测前正常" in evidence.splitlines()[2] and "探测后" in evidence.splitlines()[2]
    first_line = (tmp_path / "summary.md").read_text().splitlines()[0]
    assert warning in first_line and "探测前" in first_line and "探测后" in first_line
    before, after = json.loads(evidence)["candidates"][0]["sentinels"]
    assert before["normal"] and not after["normal"]


@pytest.mark.parametrize(
    "failure",
    [
        DENIED,
        (429, "不可读.html"),
        (567, "不可读.html"),
        (503, "不可读.html"),
        requests.ConnectionError(),
        requests.Timeout(),
        (200, "缺项.html"),
        (200, "官方列表.json", {}, True),
    ],
)
def test_official_block_stops_guesses_but_still_checks_after(offline, tmp_path, failure):
    routes, calls = offline
    routes.update({WEB_RULES: NOT_FOUND, DAILY: OK, FIRST: failure})
    probe.main(["--out", str(tmp_path)])
    assert [u for u, _, _ in calls] == [WEB_RULES, DAILY, FIRST, DAILY, KJ_RULES]
    site = json.loads((tmp_path / "probe.json").read_bytes())["candidates"][0]
    assert site["pages"][0]["blocked"]
    assert site["sentinels"][1]["normal"]


@pytest.mark.parametrize("failure", [NOT_FOUND, ERROR, (200, "非JSON.txt")])
def test_failed_list_and_first_single_stop(offline, tmp_path, failure):
    routes, calls = offline
    routes.update({WEB_RULES: NOT_FOUND, DAILY: OK, FIRST: failure, SINGLE + "26178": failure})
    site = probe.collect(tmp_path)["candidates"][0]
    assert [u for u, _, _ in calls] == [WEB_RULES, DAILY, FIRST, SINGLE + "26178", DAILY, KJ_RULES]
    if failure == (200, "非JSON.txt"):
        assert site["incomplete_count"] == 2
        assert all(p["result"] == "没读全" and "structure" not in p for p in site["pages"])
    else:
        assert all(p["result"] == "报错" for p in site["pages"])


def test_no_total_no_last_page_and_no_more_than_two_failures(offline, tmp_path):
    routes, calls = offline
    full_routes(routes)
    routes[FIRST] = (200, "无总页数.json")
    routes[SINGLE + "26162"] = routes[SINGLE + "26180"] = ERROR
    probe.collect(tmp_path)
    assert [u for u, _, _ in calls if u.startswith(WEB)] == [
        WEB_RULES,
        DAILY,
        FIRST,
        *(SINGLE + i for i in ISSUES[:3]),
        DAILY,
    ]


def test_official_structure_exact_value_paths_and_period_scoping(offline, tmp_path):
    routes, _ = offline
    full_routes(routes)
    site = probe.collect(tmp_path)["candidates"][0]
    assert "每天读竞彩名单的路径：允许" in (tmp_path / "summary.md").read_text()
    assert site["earliest"] == "22001" and "每页 2 期" in site["estimate"]
    first, _, detail, *rest = site["pages"]
    assert first["structure"]["keys"] == ["errorCode", "value"]
    arrays = first["structure"]["arrays"]
    assert arrays["$.value.list"]["length"] == 2
    assert "lotteryDrawNum" in arrays["$.value.list"]["first_keys"]
    assert arrays["$.value.list[0].prizes"] == {"length": 1, "first_keys": ["total"]}
    assert arrays["$.value.list[1].prizes"]["length"] == 0
    assert detail["fields"]["对阵"] == [
        {"path": "$.value.matches", "first": {"home": "主队", "away": "客队"}}
    ]
    assert rest[0]["fields"]["对阵"] == "没有"
    assert detail["fields"]["开奖日期"] == ["$.value.lotteryDrawTime"]
    assert detail["fields"]["期号"] == ["$.value.lotteryDrawNum"]
    checks = site["comparisons"]["26178"]
    assert checks[0]["checks"]["任九销售额"]["outcome"] == "没找到"
    assert checks[0]["checks"]["14场销售额"]["matches"] == [
        {"path": "$.value.list[1].amount", "value": 26859726},
        {"path": "$.value.list[1].detail.amount", "value": "26,859,726"},
    ]
    single = checks[1]["checks"]
    assert single["14场销售额"]["matches"] == [
        {"path": "$.value.sales", "value": "26,859,726.00"},
        {"path": "$.value.copy.sales", "value": 26859726},
    ]
    assert single["任九销售额"]["matches"][0]["value"] == "19886438.00"
    assert single["二等奖单注奖金"]["outcome"] == "没找到"
    assert all(c["outcome"] == "一致" for k, c in single.items() if k != "二等奖单注奖金")
    assert site["comparisons"]["26162"][0]["checks"]["赛果串"]["outcome"] == "一致"
    zero = site["comparisons"]["26180"][-1]["checks"]["一等奖注数"]
    assert zero["matches"] == [{"path": "$.value.count", "value": 0}]


def test_robots_checks_the_daily_path_itself_before_sending_parameters(offline, tmp_path):
    routes, calls = offline
    routes[WEB_RULES] = (200, "禁止名单路径.txt")
    routes[DAILY] = ERROR
    site = probe.collect(tmp_path)["candidates"][0]
    assert site["daily_path"] == "每天读竞彩名单的路径：禁止"
    assert [u for u, _, _ in calls] == [WEB_RULES, KJ_RULES]


def test_unknown_schema_keeps_explicit_pagination_and_fourteen_item_evidence(offline, tmp_path):
    routes, calls = offline
    full_routes(routes)
    routes[FIRST] = (200, "官方未知结构.json")
    official = probe.collect(tmp_path)["candidates"][0]
    assert calls[3][0] == LAST
    first = official["pages"][0]
    assert not first["periods"]
    assert first["arrays_14"] == [
        {"path": "$.value.schedule.round.pairs", "first": {"a": "甲", "b": "乙"}}
    ]
    assert first["structure"]["arrays"]["$.value.schedule.round.pairs"]["length"] == 14


def test_mismatched_issue_is_reported_and_never_compared_for_another_period(offline, tmp_path):
    routes, _ = offline
    full_routes(routes)
    routes[SINGLE + "26178"] = (200, "官方26180.json")
    routes[DETAILS[0]] = (200, "不同期号.html")
    official, kj = probe.collect(tmp_path)["candidates"]
    assert official["pages"][2]["returned_issues"] == ["26180"]
    assert len(official["comparisons"]["26178"]) == 1
    assert kj["pages"][1]["periods"] == ["26180"]
    assert "期号" in kj["pages"][1]["reason"]
    assert not kj["comparisons"]["26180"]
    assert kj["result"] != "普通网页且字段齐"


def test_blocked_detail_stops_500_even_when_entry_had_complete_fields(offline, tmp_path):
    routes, calls = offline
    full_routes(routes)
    routes[DETAILS[0]] = DENIED
    site = probe.collect(tmp_path)["candidates"][1]
    assert calls[-1][0] == DETAILS[0] and site["result"] == "被拦"
    summary = (tmp_path / "summary.md").read_text()
    assert "26178" in summary and "403" in summary


def test_incomplete_entry_alone_cannot_establish_missing_fields(offline, tmp_path):
    routes, _ = offline
    routes.update({KJ_RULES: NOT_FOUND, ENTRY_500: (200, TRUNCATED)})
    site = probe.collect(tmp_path)["candidates"][1]
    assert site["result"] == "没读全" and not site["fields"]
    assert site["page_requests"] == 1
    assert inspect_page(TRUNCATED, ENTRY_500, "kaijiang.500.com")["result"] == "没读全"


def test_complete_single_pages_compare_all_three_including_zero_and_control(offline, tmp_path):
    routes, _ = offline
    full_routes(routes)
    routes[DETAILS[0]] = (200, "齐全.html")
    routes[DETAILS[2]] = (200, "不同期号.html")
    site = probe.collect(tmp_path)["candidates"][1]
    assert site["comparisons"]["26180"][0]["checks"]["赛果串"]["outcome"] == "一致"
    assert site["comparisons"]["26180"][0]["checks"]["二等奖注数"]["outcome"] == "一致"
    assert len(site["comparisons"]["26178"]) == 2
    assert site["control"]["same_body"] is True


def test_failed_requests_have_diagnostics_and_unsent_sentinels_are_explicit(offline, tmp_path):
    routes, _ = offline
    routes[WEB_RULES] = (200, "禁止名单.txt")
    site = probe.collect(tmp_path)["candidates"][0]
    assert not site["sentinels"][0]["normal"]
    summary = (tmp_path / "summary.md").read_text()
    assert "未发送" in summary and "None" not in summary


def test_first_list_failure_does_not_mask_valid_detail_and_no_unknown_paths(offline, tmp_path):
    routes, calls = offline
    full_routes(routes)
    routes[FIRST] = NOT_FOUND
    routes[SINGLE + "26180"] = (429, "报错.json")
    report = probe.collect(tmp_path)
    assert [u for u, _, _ in calls if u.startswith(WEB)] == [
        WEB_RULES,
        DAILY,
        FIRST,
        *(SINGLE + i for i in ISSUES[:3]),
        DAILY,
    ]
    assert report["candidates"][0]["pages"][-1]["result"] == "被拦"
    assert report["candidates"][0]["sentinels"][-1]["normal"]


def test_declared_json_truncation_on_non_query_page(offline, tmp_path):
    routes, _ = offline
    routes.update(
        {
            KJ_RULES: NOT_FOUND,
            ENTRY_500: (200, "非JSON.txt", {"Content-Type": "application/json; charset=utf-8"}),
        }
    )
    page = probe.collect(tmp_path)["candidates"][1]["pages"][0]
    assert page["result"] == "没读全" and "fields" not in page


def test_successful_gzip_counts_both_sizes_and_hash_of_saved_body(offline, tmp_path):
    routes, _ = offline
    body = sample("齐全.html")
    data = gzip.compress(body)
    routes.update(
        {
            KJ_RULES: NOT_FOUND,
            ENTRY_500: (
                200,
                data,
                {
                    "Content-Encoding": "gzip",
                    "Content-Length": str(len(data)),
                },
            ),
        }
    )
    page = probe.collect(tmp_path)["candidates"][1]["pages"][0]
    assert page["result"] == "普通网页且字段齐" and page["wire_bytes"] == len(data)
    assert (tmp_path / page["raw"]).read_bytes() == body
    assert page["sha256"] == hashlib.sha256(body).hexdigest()


def test_official_detail_mislabeled_as_html_does_not_stop_the_probe(offline, tmp_path):
    routes, calls = offline
    full_routes(routes)
    routes[SINGLE + "26178"] = (
        200,
        (FIXTURES / "真实-官方单期-26178.json").read_bytes(),
        {"Content-Type": "text/html;charset=UTF-8"},
    )
    probe.main(["--out", str(tmp_path)])
    site = json.loads((tmp_path / "probe.json").read_bytes())["candidates"][0]
    page = next(p for p in site["pages"] if p["issue"] == "26178")
    assert page["result"] == "数据" and not page["blocked"] and page["is_json"]
    assert SINGLE + "26162" in [url for url, _, _ in calls]
    assert not site["incomplete_count"]


def test_only_pool_balance_can_match_after_rounding():
    raw = (FIXTURES / "真实-官方列表-第1页-裁剪.json").read_bytes()
    data = json.loads(raw)
    checks = probe.inspect_json(data, None, probe.REFERENCE, True)["checks"]["26180"]
    pool = checks["奖池余额"]
    assert pool["outcome"] == "四舍五入后一致"
    assert any(
        x["path"].endswith(".poolBalanceAfterdraw") and x["value"] == "10,456,981.76"
        for x in pool["matches"]
    )
    for amount, outcome in [("99.50", "四舍五入后一致"), ("99.49", "没找到")]:
        single = {"errorCode": "0", "value": {"poolBalanceAfterdraw": amount}}
        check = probe.inspect_json(
            single, "26180", {"26180": {"奖池余额": 100, "一等奖单注奖金": 100}}, True
        )["checks"]["26180"]
        assert check["奖池余额"]["outcome"] == outcome
        assert check["一等奖单注奖金"]["outcome"] == "没找到"
    unrelated = {"errorCode": "0", "value": {"totalSaleAmount": "99.50"}}
    check = probe.inspect_json(unrelated, "26180", {"26180": {"奖池余额": 100}}, True)
    assert check["checks"]["26180"]["奖池余额"]["outcome"] == "没找到"
