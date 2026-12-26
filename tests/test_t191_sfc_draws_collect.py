"""T191-2. Only local archived samples and synthetic variants, never live traffic."""

import hashlib
import io
import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from zucai import sfc_draws as draws
from zucai.sfc_reports import read_reports
from zucai.sources.base import RawStore, make_session

ROOT = Path(__file__).parents[1]
FIXTURES = ROOT / "data/fixtures/t191"
FIRST = (FIXTURES / "真实-官方列表-第1页-裁剪.json").read_bytes()
LAST = (FIXTURES / "真实-官方列表-末页-裁剪.json").read_bytes()
FULL = (FIXTURES / "真实-500开奖页-单期26178-读全-裁剪.html").read_bytes()
SHORT = (FIXTURES / "真实-500开奖页-单期26178-没读全.bin").read_bytes()
CASES = json.loads((FIXTURES / "合成-23001页字段校验.json").read_bytes())
ITEMS = json.loads(FIRST)["value"]["list"]
START = datetime(2026, 12, 18, tzinfo=UTC)


def evidence(raw=FIRST):
    return dict(
        source_url=draws.HISTORY + "1",
        source_sha256=hashlib.sha256(raw).hexdigest(),
        captured_at_utc=START.isoformat(),
    )


def page(n, items, total=900):
    return json.dumps(
        dict(
            errorCode="0", value=dict(pageNo=n, total=total, pages=(total + 29) // 30, list=items)
        ),
        ensure_ascii=False,
    ).encode()


def synthetic(n, *, head=23765, case=None, at=None):
    # Synthetic issue numbers are deliberately dense to exercise page shifts.
    items = []
    for i in range(30):
        value = head - (n - 1) * 30 - i
        key = str(value if value >= 23001 else value - 800)
        items.append(dict(ITEMS[0], lotteryDrawNum=key))
    if case:
        games = items[0]["matchList"] = deepcopy(items[0]["matchList"])
        if case["键"] == "matchList":
            games.pop()
        else:
            games[0][case["键"]] = case["值"]
    return page(at or n, items)


class Replay:
    def __init__(self, path):
        self.root = path
        self.store = RawStore(path / "raw")
        self.seconds = 0
        self.events = []
        self.pages = {}
        self.robots = {}
        self.checks = {}
        self.mime = "application/json"
        self.delay = 0
        self.head = 23765

    def sleep(self, seconds):
        self.seconds += seconds

    def respond(self, request, **kwargs):
        assert kwargs == {"stream": True, "timeout": 20}
        assert request.method == "GET" and "Cookie" not in request.headers
        with make_session() as session:
            headers = dict(session.headers)
        url = request.url
        host = "official" if "webapi.sporttery.cn" in url else "check"
        if host == "official":
            headers["Referer"] = "https://www.sporttery.cn/"
        assert dict(request.headers) == headers
        self.events.append((self.seconds, url))
        self.sleep(self.delay)
        if url.endswith("/robots.txt"):
            result = self.robots.get(host, 404)
        elif url.startswith(draws.HISTORY):
            n = int(url.split("=")[-1])
            result = self.pages[n] if n in self.pages else synthetic(n, head=self.head)
        else:
            assert url.startswith(draws.CHECK_URL)
            result = self.checks.get(url.split("/")[-1][:5], SHORT)
        if isinstance(result, Exception):
            raise result
        r = requests.Response()
        r.status_code = result if isinstance(result, int) else 200
        body = b"" if isinstance(result, int) else result
        if isinstance(body, tuple):
            body, size = body
            r.headers["Content-Length"] = str(size)
        r.raw = io.BytesIO(body)
        r.headers["Content-Type"] = self.mime
        return r

    def run(self, jc=None):
        self.events.clear()
        return draws.collect(self.root, {} if jc is None else jc, store=self.store)

    @property
    def numbers(self):
        return [int(url.split("=")[-1]) for _, url in self.events if url.startswith(draws.HISTORY)]


@pytest.fixture
def replay(tmp_path, monkeypatch):
    client = Replay(tmp_path)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    monkeypatch.setattr(
        draws, "time", SimpleNamespace(monotonic=lambda: client.seconds, sleep=client.sleep)
    )
    monkeypatch.setattr(draws, "_now", lambda: START + timedelta(seconds=client.seconds))

    def send(adapter, request, **kwargs):
        assert adapter.max_retries.total == 0
        return client.respond(request, **kwargs)

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    return client


def test_real_values_original_bytes_and_local_integrity(tmp_path):
    before = read_reports(tmp_path)
    data = draws._Archive(tmp_path)
    for raw in (FIRST, LAST):
        data.add_page(json.loads(raw)["value"]["list"], evidence(raw))
    data.save()
    rows = draws.read_draws(tmp_path)
    assert sorted(rows) == ["04028", "05008", "26162", "26172", "26178", "26180", "26184"]
    for item in ITEMS:
        r = rows[item["lotteryDrawNum"]]
        assert [r[k] for k in ("draw_date", "result", "sales_sfc", "sales_rj", "pool_sfc")] == [
            item[k]
            for k in (
                "lotteryDrawTime",
                "lotteryDrawResult",
                "totalSaleAmount",
                "totalSaleAmountRj",
                "poolBalanceAfterdraw",
            )
        ]
        for k, src in [("prizes_sfc", "prizeLevelList"), ("prizes_rj", "prizeLevelListRj")]:
            assert r[k] == [
                dict(
                    level=p["prizeLevel"],
                    count=p["stakeCount"],
                    amount=p["stakeAmount"],
                    total=p["totalPrizeamount"],
                )
                for p in item[src]
            ]
        assert r["source_sha256"] == hashlib.sha256(FIRST).hexdigest()
        assert not draws._self_check(r)
        assert [m["home_short"] for m in r["matches"]] == [
            m["masterTeamName"] for m in item["matchList"]
        ]
    assert rows["26180"]["pool_sfc"] == "10,456,981.76"
    match = rows["26178"]["matches"][0]
    assert [match[k] for k in ("league", "home", "away", "score", "half", "result")] == [
        "英超",
        "阿斯顿维拉",
        "水晶宫",
        "3:3",
        "0:3",
        "1",
    ]
    for n in (10, 13):
        game = rows["26172"]["matches"][n - 1]
        assert game["score"] == game["result"] == "*"
    for key in ("05008", "04028"):
        r = rows[key]
        assert r["result"] and {p["level"] for p in r["prizes_sfc"] + r["prizes_rj"]} == {
            "一等奖",
            "二等奖",
            "任选9场",
        }
        for field in ("sales_sfc", "sales_rj"):
            assert r[field] is None and field in r["missing"]
        for i, game in enumerate(r["matches"]):
            for field in (
                "home",
                "away",
                "home_short",
                "away_short",
                "score",
                "half",
                "date",
                "league",
            ):
                assert game[field] is None and f"matches[{i}].{field}" in r["missing"]
    assert data.state["half_pending"] == {}  # Cancelled matches and empty historic scores.
    assert read_reports(tmp_path) == before
    for path in data.folder.iterdir():
        assert path.is_file()
        text = path.read_bytes().decode("utf-8")
        assert "\r" not in text and text.endswith("\n")
    annual = data.folder / "draws-2026.jsonl"
    assert [json.loads(s)["issue_no"] for s in annual.read_bytes().splitlines()] == sorted(rows)[2:]
    old = annual.read_bytes()
    annual.write_bytes(old.replace(b"26184", b"26185"))
    with pytest.raises(ValueError, match="SHA256"):
        draws.read_draws(tmp_path)
    annual.unlink()
    with pytest.raises(ValueError, match="年份"):
        draws.report(tmp_path)


@pytest.mark.parametrize("case", CASES, ids=[c["情形"] for c in CASES])
def test_whole_23001_page_required_before_backfill(replay, case):
    replay.pages[26] = synthetic(26, case=case)
    state = replay.run()
    gate = state["boundary"]
    assert gate["page"] == 26 and gate["oldest"] < "23001" < gate["newest"]
    assert state["last_run"]["official"] == len(replay.numbers)
    assert all(b[0] - a[0] >= 5 for a, b in zip(replay.events, replay.events[1:], strict=False))
    if case["缺项"]:
        assert gate["status"] == "缺字段"
        assert case["缺项"] in str(gate["problems"][gate["newest"]])
        assert replay.numbers == [1, 26] and len(replay.events) == 3
        assert len(draws.read_draws(replay.root)) == 30
        replay.head += 1
        replay.run()
        assert replay.numbers == [1] and len(replay.events) == 2
        assert len(draws.read_draws(replay.root)) == 31
    else:
        assert gate["status"] == "字段齐"
        assert replay.numbers == [1, 26, 2, 3, 4, 5]
        assert state["last_run"]["check"] == 2
        assert len(replay.events) == 10
        rows = draws.read_draws(replay.root)
        assert len(rows) == 180
        if case["键"] == "czHalfScore":
            row = rows[gate["newest"]]
            assert row["matches"][0]["half"] is None and "matches[0].half" in row["missing"]
            assert state["half_pending"] == {gate["newest"]: [1]}
        assert len(state["covered"]) == 150
        # The sample page includes 23001 but there are still many intervening pages.
        assert not draws.report(replay.root)["2023年以来"]["已连续读到23001"]
        assert len((replay.root / "summary.md").read_text().splitlines()) == 3
        assert len(list((replay.root / "raw").rglob("*.meta.json"))) == 8


def test_resume_old_half_only_stop_and_report_by_year(replay, capsys):
    counts = json.loads((FIXTURES / "合成-23001页半场待补.json").read_bytes())["各期场数"]
    expected = {key: list(range(1, n + 1)) for key, n in counts.items()}
    issues = [*range(23014, 23000, -1), *range(22152, 22136, -1)]
    items = []
    for issue in map(str, issues):
        item = deepcopy(ITEMS[0])
        item["lotteryDrawNum"] = issue
        for seq in expected.get(issue, []):
            item["matchList"][seq - 1]["czHalfScore"] = ""
        items.append(item)
    replay.pages[26] = page(26, items)
    archive = draws._Archive(replay.root)
    archive.state["boundary"] = {
        "status": "缺字段",
        "page": 26,
        "next": 26,
        "problems": {k: [f"第 {n} 场 czHalfScore" for n in seqs] for k, seqs in expected.items()},
    }
    archive.save()

    state = replay.run()
    assert replay.numbers == [1, 26, 2, 3, 4, 5]
    assert state["boundary"]["status"] == "字段齐" and "problems" not in state["boundary"]
    assert state["half_pending"] == expected
    rows = draws.read_draws(replay.root)
    assert all(str(i) in rows for i in issues)
    assert rows["22143"]["matches"][11]["half"] is None
    assert "matches[11].half" in rows["22143"]["missing"]
    draws.main(["report", "--archive", str(replay.root)])
    summary = json.loads(capsys.readouterr().out)["半场比分待补"]
    assert summary == {
        "期数": 17,
        "场数": 89,
        "各年": {"2022": {"期数": 4, "场数": 39}, "2023": {"期数": 13, "场数": 50}},
    }
    saved = json.loads(archive.path.read_bytes())
    assert saved["report"]["半场比分待补"] == summary
    assert saved["half_pending"] == expected


@pytest.mark.parametrize("mixed", [False, True])
def test_resume_rechecks_page_without_bypassing_missing_team(replay, mixed):
    archive = draws._Archive(replay.root)
    problems = {"23001": ["第 1 场 czHalfScore"]}
    if mixed:
        problems["23002"] = ["第 2 场 guestTeamAllName"]
    archive.state["boundary"] = {"status": "缺字段", "page": 27, "next": 27, "problems": problems}
    archive.save()
    replay.pages[27] = synthetic(26, at=27, case={"键": "masterTeamAllName", "值": ""})
    state = replay.run()
    assert replay.numbers == ([1] if mixed else [1, 27])
    assert state["boundary"]["status"] == "缺字段"
    assert "TeamAllName" in str(state["boundary"]["problems"])
    assert len(draws.read_draws(replay.root)) == 30
    assert not state["half_pending"] and state["last_run"]["check"] == 0


def test_half_pending_uses_saved_rows_for_every_page_and_daily_draw(replay):
    # 合成。后续页的空半场、取消和没有全场比分的场次同时出现。
    items = json.loads(synthetic(3))["value"]["list"]
    games = items[0]["matchList"]
    for seq in (2, 4, 7, 14):
        games[seq - 1]["czHalfScore"] = None
    games[3]["czScore"] = "*"
    games[6]["czScore"] = ""
    replay.pages[3] = page(3, items)
    old = items[0]["lotteryDrawNum"]
    assert replay.run()["half_pending"] == {old: [2, 14]}

    # Simulate an archive created before half_pending existed.
    path = replay.root / "sfc/draws-state.json"
    state = json.loads(path.read_bytes())
    del state["half_pending"]
    path.write_text(draws._dump(state), encoding="utf-8")
    replay.head += 1
    replay.pages[1] = synthetic(1, head=replay.head, case={"键": "czHalfScore", "值": " "})
    new = str(replay.head)
    expected = {old: [2, 14], new: [1]}
    assert replay.run()["half_pending"] == expected
    # The next reread has a half score. Only the audit may change, not the stored draw.
    del replay.pages[1]
    assert replay.run()["half_pending"] == expected
    assert draws.read_draws(replay.root)[new]["matches"][0]["half"] is None


@pytest.mark.parametrize("mime", ["application/json", "text/plain", "text/html;charset=UTF-8"])
def test_content_over_mime_and_search_limit(replay, mime):
    replay.mime = mime
    replay.pages = {1: FIRST, 26: synthetic(1, at=26), 30: synthetic(2, at=30)}
    state = replay.run()
    assert len(draws.read_draws(replay.root)) == 5
    assert replay.numbers[0:2] == [1, 26] and len(replay.numbers) <= 4
    assert 2 not in replay.numbers and state["last_run"]["check"] == 0
    assert state["boundary"]["status"] == "待确认"


def test_resume_search_from_both_sides(replay):
    replay.pages = {26: synthetic(25, at=26), 27: synthetic(29, at=27)}
    # Last 230xx is 23016 so one hop places us past the target.
    state = replay.run()
    assert replay.numbers == [1, 26, 27] and state["boundary"]["status"] == "待确认"
    assert state["boundary"]["next"] == 26
    replay.pages = {26: synthetic(29, at=26), 24: synthetic(26, at=24)}
    replay.run()
    assert replay.numbers[1:3] == [26, 24]


def test_seek_three_then_continue_next_run(replay):
    replay.pages = {n: synthetic(25, at=n) for n in (26, 27, 28)}
    state = replay.run()
    assert replay.numbers == [1, 26, 27, 28] and state["boundary"]["next"] == 29
    replay.pages[29] = synthetic(26, at=29)
    assert replay.run()["boundary"]["status"] == "字段齐"
    assert replay.numbers[1:3] == [29, 2]


@pytest.mark.parametrize(
    "failure",
    [
        403,
        429,
        500,
        503,
        567,
        requests.ConnectionError(),
        requests.Timeout(),
        requests.exceptions.ChunkedEncodingError(),
        b"<html>oops",
        b'{"errorCode":"1"}',
        b'{"errorCode":0}',
        b'{"errorCode":"0","value":{"list":{}}}',
        (FIRST, len(FIRST) + 1),
        b"x" * (draws.MAX_BYTES + 1),
    ],
    ids=[
        "403",
        "429",
        "500",
        "503",
        "567",
        "connection",
        "timeout",
        "cut",
        "html",
        "code",
        "numeric-code",
        "not-array",
        "length",
        "size",
    ],
)
def test_fail_closed_for_one_day(replay, failure):
    replay.pages[1] = failure
    state = replay.run()
    site = state["official"]
    assert site["status"] == "暂停" and site["reason"]
    assert datetime.fromisoformat(site["until"]) == draws._now() + timedelta(days=1)
    assert replay.numbers == [1] and not draws.read_draws(replay.root)
    replay.sleep(86399)
    assert replay.run()["last_run"]["official"] == 0 and not replay.events


def test_three_pauses_are_permanent_even_if_page_one_succeeds(replay):
    replay.pages[26] = 429
    for count in range(1, 4):
        state = replay.run()
        assert replay.numbers == [1, 26] and state["official"]["consecutive"] == count
        assert state["last_run"]["check"] == 0
        replay.sleep(86401)
    assert state["official"]["status"] == "停了，等人看"
    assert draws.report(replay.root)["2023年以来"]["官方采集状态"] == "停了，等人看"
    replay.run()
    assert not replay.events


@pytest.mark.parametrize(
    "robots", [403, 503, requests.Timeout(), b"User-agent: *\nDisallow: /gateway/"]
)
def test_robots_no_access(replay, robots):
    replay.robots["official"] = robots
    state = replay.run()
    assert (
        len(replay.events) == 1 and not replay.numbers and "robots" in state["last_run"]["reason"]
    )
    assert state["last_run"]["check"] == 0


def test_jc_error_no_http_and_pause_only_after_official(replay):
    error = {"errors": ["赛程更新失败"]}
    for failed in (error, {"status": "failed"}, {"results_status": "partial"}):
        assert replay.run(failed)["official"] == {} and not replay.events
    assert replay.run()["last_run"]["official"] == 6
    assert replay.run(error)["official"]["status"] == "暂停" and not replay.events
    replay.run()
    assert not replay.events


def test_step_clock_and_backfill_shift_without_overwrite(replay):
    replay.robots["official"] = 410
    replay.delay = 19
    state = replay.run()
    assert state["last_run"]["seconds"] <= 150 and len(replay.events) < 10
    assert state["last_run"]["check"] == 0
    rows = draws.read_draws(replay.root)
    old = state["covered"]
    replay.head += 1
    replay.delay = 0
    replay.pages[1] = synthetic(1, head=replay.head).replace(b"20,552,662", b"20,552,991", 2)
    state = replay.run()
    assert replay.numbers[1] == (len(old) + 1) // 30 + 1
    assert state["covered"] == [str(replay.head - i) for i in range(len(state["covered"]))]
    new = draws.read_draws(replay.root)
    assert all(new[k] == v for k, v in rows.items())
    path = replay.root / "sfc/draws-audit.jsonl"
    (change,) = draws._lines(path)
    assert change["issue_no"] == old[0]
    assert change["changes"] == {"sales_sfc": {"old": "20,552,662", "new": "20,552,991"}}
    assert change["source_sha256"] != change["previous"]["source_sha256"]
    assert change["captured_at_utc"] != change["previous"]["captured_at_utc"]
    replay.pages[1] = synthetic(1, head=replay.head).replace(b"20,552,662", b"20,552,991", 1)
    replay.run()
    assert draws._lines(path) == [change]


def test_unpublished_and_seven_days(replay):
    root = replay.root / "state/sfc"
    root.mkdir(parents=True)
    for number, days in [("26185", -1), ("26186", 20)]:
        (root / f"{number}.json").write_text(
            json.dumps(
                {
                    "issue": {
                        "issue_no": number,
                        "sale_end_utc": (START + timedelta(days=days)).isoformat(),
                    }
                }
            )
        )
    replay.pages = {
        1: page(1, [dict(ITEMS[0], lotteryDrawResult="1 3 0"), dict(ITEMS[1], prizeLevelList=[])]),
        26: synthetic(26, case=CASES[1]),
    }
    state = replay.run()
    assert set(state["pending"]) == {"26180", "26184", "26185"}
    assert not draws.read_draws(replay.root)
    assert all(v["status"] == "未公布" for v in state["pending"].values())
    replay.sleep(7 * 86400)
    replay.pages[1] = FIRST
    state = replay.run()
    assert state["pending"] == {"26185": {"first_seen_utc": START.isoformat(), "status": "取不到"}}
    assert draws.report(replay.root)["2023年以来缺期"]["26185"] == "取不到"


def seed_complete(replay):
    archive = draws._Archive(replay.root)
    archive.add_page(ITEMS, evidence(), first=True)
    archive.state.update(complete=True, first_page_utc=draws._now().isoformat())
    archive.state["boundary"]["status"] = "字段齐"
    archive.save()
    return archive.folder


@pytest.mark.parametrize("alter", [False, True])
def test_real_500_check_once_no_overwrite(replay, alter):
    folder = seed_complete(replay)
    before = (folder / "draws-2026.jsonl").read_bytes()
    (folder / "settled.jsonl").write_text('{"issue_no":"26178","rows":[]}\n')
    replay.checks["26178"] = FULL.replace(b"1129", b"1130") if alter else FULL
    state = replay.run()
    assert state["last_run"]["official"] == 0 and state["last_run"]["check"] == 1
    (check,) = draws._lines(folder / "draws-check.jsonl")
    assert check["issue_no"] == "26178" and check["source_url"] == draws.CHECK_URL + "26178.shtml"
    assert check["source_sha256"] == hashlib.sha256(replay.checks["26178"]).hexdigest()
    assert len(check["fields"]) == 11
    different = [k for k, v in check["fields"].items() if v["status"] != "一致"]
    assert different == (["任九注数"] if alter else [])
    assert check["fields"]["任九注数"]["official"] == "1,129"
    assert check["fields"]["任九注数"]["check"] == ("1130" if alter else "1129")
    # A new pending draw must not defeat the 20-hour cooldown after backfill.
    archive = draws._Archive(replay.root)
    archive.pending("26185", draws._now())
    archive.save()
    replay.run()
    assert not replay.events and draws._lines(folder / "draws-check.jsonl") == [check]
    assert draws.report(replay.root)["500网不一致期数"] == int(alter)
    assert (folder / "draws-2026.jsonl").read_bytes() == before
    replay.sleep(20 * 3600)
    replay.run()
    assert replay.numbers[0] == 1


@pytest.fixture
def mismatched_check(replay, monkeypatch):
    folder = seed_complete(replay)
    (folder / "settled.jsonl").write_text('{"issue_no":"26178","rows":[]}\n')
    replay.pages[1] = page(1, ITEMS, total=len(ITEMS))
    # Synthetic change to one field of the complete offline page.
    replay.checks["26178"] = FULL.replace(b"1129", b"1130")

    def run(seconds):
        monkeypatch.setattr(draws, "_now", lambda: START + timedelta(seconds=seconds))
        return replay.run()

    run(0)
    assert draws.report(replay.root)["500网不一致期数"] == 1
    return run


def test_recheck_after_one_day_clears_only_the_latest_difference(replay, mismatched_check):
    path = replay.root / "sfc/draws-check.jsonl"
    official = path.with_name("draws-2026.jsonl")
    old, original = path.read_bytes(), official.read_bytes()
    replay.checks["26178"] = FULL
    assert mismatched_check(86399)["last_run"]["check"] == 0
    assert mismatched_check(86400)["last_run"]["check"] == 1
    assert mismatched_check(2 * 86400)["last_run"]["check"] == 0
    assert path.read_bytes().startswith(old) and len(draws._lines(path)) == 2
    assert official.read_bytes() == original
    report = draws.report(replay.root)
    assert report["500网核对期数"] == 1
    assert report["500网重读次数"] == {"26178": 1}
    assert report["500网不一致期数"] == 0 and report["500网差异"] == {}


def test_recheck_persistent_mismatch_stops_at_four_rows(replay, mismatched_check):
    path = replay.root / "sfc/draws-check.jsonl"
    for day in (1, 2, 3, 4):
        replay.checks["26178"] = FULL.replace(b"1129", str(1200 + day).encode())
        assert mismatched_check(day * 86400)["last_run"]["check"] == int(day <= 3)
    assert len(draws._lines(path)) == 4
    report = draws.report(replay.root)
    assert report["500网核对期数"] == report["500网不一致期数"] == 1
    assert report["500网差异"]["26178"]["任九注数"]["check"] == "1203"
    assert report["500网重读次数"] == {"26178": 3}


@pytest.mark.parametrize(
    "body,reason", [(SHORT, "没读全"), (b"<html><body></body></html>", "普通网页但缺字段")]
)
def test_recheck_incomplete_pages_use_up_attempts_without_a_verdict(
    replay, mismatched_check, body, reason
):
    path = replay.root / "sfc/draws-check.jsonl"
    original = path.read_bytes()
    replay.checks["26178"] = body
    for day in (1, 2, 3):
        state = mismatched_check(day * 86400)
        assert state["last_run"]["check"] == 1
        assert state["check"]["incomplete"] == {"26178": reason}
        assert "26178" not in state["check"]["queue"]
        assert mismatched_check(day * 86400 + 1)["last_run"]["check"] == 0
        assert mismatched_check((day + 1) * 86400 - 1)["last_run"]["check"] == 0
    assert mismatched_check(4 * 86400)["last_run"]["check"] == 0
    assert path.read_bytes() == original
    report = draws.report(replay.root)
    assert report["500网不一致期数"] == 1 and report["500网重读次数"] == {}


def test_recheck_legacy_mismatch_precedes_pending_pages_and_obeys_robots(replay, mismatched_check):
    archive = draws._Archive(replay.root)
    archive.state["check"] = {"queue": ["26180", "26172"]}
    archive.save()
    replay.robots["check"] = b"User-agent: *\nDisallow: /shtml/sfc/"
    assert mismatched_check(1)["last_run"]["check"] == 0
    replay.robots.clear()
    assert mismatched_check(2)["last_run"]["check"] == 2
    pages = [(at, url) for at, url in replay.events if url.startswith(draws.CHECK_URL)]
    assert [url for _, url in pages] == [draws.CHECK_URL + k + ".shtml" for k in ("26178", "26180")]
    assert pages[1][0] - pages[0][0] >= 5


def test_recheck_failed_request_keeps_host_pause_and_attempt_limit(replay, mismatched_check):
    replay.checks["26178"] = 503
    site = mismatched_check(86400)["check"]
    assert site["status"] == "暂停"
    assert mismatched_check(2 * 86400 - 1)["last_run"]["check"] == 0
    replay.checks["26178"] = SHORT
    assert mismatched_check(2 * 86400)["last_run"]["check"] == 1
    replay.checks["26178"] = FULL.replace(b"1129", b"1131")
    assert mismatched_check(3 * 86400)["last_run"]["check"] == 1
    state = mismatched_check(4 * 86400)
    assert state["last_run"]["check"] == 0 and not state["check"]["incomplete"]
    assert draws.report(replay.root)["500网重读次数"] == {"26178": 1}


def test_half_up_only_pool_teams_are_not_errors(replay):
    seed_complete(replay)
    game = draws.read_draws(replay.root)["26178"]
    game["pool_sfc"] = "10,456,981.50"
    game["matches"][0]["home"] = "维拉"
    sample = draws.inspect_page(FULL, draws.CHECK_URL + "26178.shtml", "kaijiang.500.com")[
        "records"
    ][0]
    sample["奖池余额"] = "10456982"
    result = draws._compare(game, sample, evidence())
    assert all(f["status"] == "一致" for f in result["fields"].values())
    assert result["fields"]["奖池余额"]["official"] == "10,456,981.50"
    assert result["name_differences"][0]["official"] == "维拉"


def test_unfinished_500_no_verdict(replay):
    folder = seed_complete(replay)
    (folder / "settled.jsonl").write_text('{"issue_no":"26178","rows":[]}\n')
    replay.checks["26178"] = SHORT
    state = replay.run()
    assert state["check"]["incomplete"] == {"26178": "没读全"}
    assert not (folder / "draws-check.jsonl").exists()
    replay.checks["26178"] = FULL
    replay.run()
    assert len(draws._lines(folder / "draws-check.jsonl")) == 1


@pytest.mark.parametrize("error", [403, 429, 567, requests.ConnectionError()])
def test_check_suspension_independent_and_sampling(replay, error):
    replay.checks["23001"] = error
    state = replay.run()
    assert state["check"]["status"] == "暂停"
    assert state["last_run"]["check"] == 1
    assert all(k >= "23001" and int(k[2:]) % 20 == 1 for k in state["check"]["queue"])
    replay.head += 1
    state = replay.run()
    assert state["last_run"]["official"] == 6 and state["last_run"]["check"] == 0
    assert str(replay.head) in state["check"]["queue"]
    replay.sleep(86400)
    assert replay.run()["last_run"]["check"] == 1


def test_500_robots_respected(replay):
    replay.robots["check"] = b"User-agent: *\nDisallow: /shtml/sfc/"
    state = replay.run()
    assert state["last_run"]["robots"] == 2 and state["last_run"]["check"] == 0
    assert state["last_run"]["official"] == 6


def test_self_check_score_separators_preserve_result_checks():
    row = draws._record(ITEMS[0], evidence())
    home_win, draw, away_win = row["matches"][:3]
    for separator in (":", "：", "-"):
        home_win["score"] = f"2{separator}1"
        draw["score"] = f"0{separator}0"
        away_win["score"] = f"1{separator}10"
        assert draws._self_check(row) == []
        home_win["score"] = f"1{separator}2"
        assert draws._self_check(row) == ["第 1 场比分"]
    for invalid in ("2/1", "2–1", "2 - 1", "2:", "2-1加时"):
        home_win["score"] = invalid
        assert draws._self_check(row) == ["第 1 场比分"]


def test_local_report_settled_roster_selfcheck_offline(replay, capsys):
    folder = seed_complete(replay)
    rows = draws.read_draws(replay.root)
    records = []
    for key in ("26178", "26180", "26172"):
        games = [
            dict(seq=i, actual={"3": "h", "1": "d", "0": "a", "*": "h"}[v])
            for i, v in enumerate(rows[key]["result"].split(), 1)
        ]
        if key == "26180":
            games[0]["actual"] = "d"
        records.append(dict(issue_no=key, rows=games))
    (folder / "settled.jsonl").write_text("".join(map(draws._dump, records)), encoding="utf-8")
    roster = folder / "26178/sfc.json"
    roster.parent.mkdir()
    matches = deepcopy(rows["26178"]["matches"])
    matches[0]["home"] = "维拉"
    roster.write_text(draws._dump({"rows": matches}), encoding="utf-8")
    draws.main(["report", "--archive", str(replay.root)])
    report = json.loads(capsys.readouterr().out)
    assert not replay.events
    assert report == json.loads((folder / "draws-state.json").read_bytes())["report"]
    assert report["结算不一致期数"] == 1 and set(report["结算差异"]) == {"26180"}
    assert report["取消未比"] == {"26172": [10, 13]}
    assert report["名单场序不一致期数"] == 0
    assert report["队名写法差异"]["26178"][0]["local"] == "维拉"
    assert report["自检不一致期数"] == 0 and report["各年期数"] == {"2026": 5}
    assert report["各年来源有空项期数"] == {"2026": 1}
    assert report["2023年以来"]["期数"] == 5
    assert report["不同队名数"] == len(
        {m[k] for row in rows.values() for m in row["matches"] for k in ("home", "away")}
    )
    assert (report["总期数"], report["最早"], report["最新"]) == (5, "26162", "26184")
    row = rows["26172"]
    row["matches"][0]["score"] = "0:0"
    row["matches"][1]["result"] = "1"
    row["prizes_rj"][0]["count"] = "0"
    failures = draws._self_check(row)
    assert "任选9场" in failures and "第 1 场比分" in failures and "第 2 场场序或赛果" in failures
    assert not any("10 场" in e or "13 场" in e for e in failures)
    # An earlier issue failing self-check must not contaminate the 2023+ count.
    data = draws._Archive(replay.root)
    bad = deepcopy(ITEMS[0])
    bad["matchList"][0]["czScore"] = "0:0"
    data.add_page(
        [dict(bad, lotteryDrawNum="22001"), dict(ITEMS[0], lotteryDrawNum="23001")], evidence()
    )
    data.state["covered"] = sorted(data.rows, reverse=True)
    data.save()
    report = draws.report(replay.root)
    assert report["自检不一致期数"] == 1 and report["2023年以来"]["自检不一致期数"] == 0
    assert report["2023年以来"]["已连续读到23001"]


def test_no_draw_dependency_in_prediction():
    for path in (ROOT / "src/zucai/predict").rglob("*.py"):
        text = path.read_text(encoding="utf-8").replace("\\", "/")
        assert "sfc_draws" not in text and "sfc/draws-" not in text, path


def test_continuous_prefix_until_last_page_and_next_day(replay):
    # Start at a saved page boundary. A separately sampled boundary page does
    # not count as a continuous prefix. The final page need not have 30 rows.
    def keys(n):
        return [item["lotteryDrawNum"] for item in json.loads(synthetic(n))["value"]["list"]]

    folder = seed_complete(replay)
    data = draws._Archive(replay.root)
    data.state.update(complete=False, covered=[key for n in range(1, 30) for key in keys(n)])
    data.save()
    end = json.loads(LAST)["value"]["list"]
    replay.pages[1] = page(1, json.loads(synthetic(1))["value"]["list"], 872)
    replay.pages[30] = page(30, end, 872)
    state = replay.run()
    assert replay.numbers == [1, 30] and state["complete"]
    assert state["last_run"]["through"] == "04028"
    annual = folder / "draws-2004.jsonl"
    old = annual.read_bytes()
    replay.run()
    assert not replay.numbers
    replay.sleep(20 * 3600)
    replay.run()
    assert replay.numbers == [1] and annual.read_bytes() == old


def test_atomic_replace_failure_does_not_leave_partial_or_temp(tmp_path, monkeypatch):
    dest = tmp_path / "draws-state.json"
    dest.write_bytes(b"{}\n")

    def fail(*args):
        raise OSError("interrupted")

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(OSError, match="interrupted"):
        draws._write(dest, "new\n")
    assert dest.read_bytes() == b"{}\n" and list(tmp_path.iterdir()) == [dest]


def test_later_pages_do_not_launder_failed_or_redirected_responses(replay):
    replay.pages[3] = 302
    state = replay.run()
    assert replay.numbers == [1, 26, 2, 3]
    assert len(state["covered"]) == 60 and state["last_run"]["check"] == 0
    replay.pages[3] = b"not JSON"
    state = replay.run()
    assert replay.numbers == [1, 3] and state["official"]["status"] == "暂停"
    assert len(state["covered"]) == 60


@pytest.mark.parametrize("mode", ["success", "exception", "403", "timeout", "jc-error"])
def test_sync_isolates_draws_after_backup(tmp_path, monkeypatch, replay, caplog, mode):
    import sys
    from shutil import copytree

    from test_cloud_feeds import seed_cloud_archive
    from zucai import cloud_feeds, jc_fixture_backup
    from zucai.sources import sfc

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 1, 17, tzinfo=UTC).astimezone(tz)

    seed = seed_cloud_archive(tmp_path)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(cloud_feeds, "datetime", Clock)
    monkeypatch.setattr(
        sfc, "collect_current_sfc", lambda *a, **kw: dict(status="complete", requests=2)
    )
    calls = []
    real_collect = draws.collect
    if mode in ("403", "timeout"):
        replay.pages[1] = 403 if mode == "403" else requests.Timeout()

    def backup(*args, **kwargs):
        calls.append("backup")
        return dict(status="complete") if mode == "exception" else None

    monkeypatch.setattr(jc_fixture_backup, "collect_backup", backup)

    def execute(enabled):
        work = tmp_path / ("enabled" if enabled else "disabled")
        archive = copytree(seed, work / "archive")
        database = work / "data/zucai.db"
        monkeypatch.chdir(work)
        monkeypatch.setenv("ZUCAI_DB", str(database))
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "feeds",
                "sync",
                "--archive",
                str(archive),
                "--through",
                "2026-11-01",
                "--run-id",
                "offline",
            ],
        )
        jc = dict(status="complete", errors=[])
        if mode == "jc-error":
            jc.update(status="partial", errors=["赛程更新失败"])
        monkeypatch.setattr(cloud_feeds, "collect_jc", lambda *a, **kw: (jc, True))

        def collect(root, result):
            calls.append(("draws", root, result is jc))
            if mode == "exception":
                raise RuntimeError("模拟开奖采集失败")
            return real_collect(root, result)

        calls.clear()
        monkeypatch.setattr(draws, "collect", collect if enabled else lambda *a, **kw: None)
        result = cloud_feeds.main()
        if enabled:
            assert calls == ["backup", ("draws", archive, True)]
        state = {
            f.relative_to(archive): f.read_bytes()
            for f in (archive / "state").rglob("*")
            if f.is_file()
        }
        return result, cloud_feeds.archive_info(archive)["collection"], database.read_bytes(), state

    baseline = execute(False)
    assert baseline[2] and baseline[3] and not replay.events
    assert execute(True) == baseline
    path = tmp_path / "enabled/archive/sfc/draws-state.json"
    if mode == "exception":
        assert "模拟开奖采集失败" in caplog.text
        assert not replay.events and not path.exists()
        return
    state = json.loads(path.read_bytes())
    if mode == "jc-error":
        assert not replay.events and state["last_run"]["official"] == 0
    elif mode == "success":
        assert replay.numbers == [1, 26, 2, 3, 4, 5]
        assert state["last_run"]["added"] > 0
    else:
        assert replay.numbers == [1] and len(replay.events) == 2
        assert state["official"]["status"] == "暂停"
        assert state["official"]["reason"] == ("HTTP 403" if mode == "403" else "Timeout")
