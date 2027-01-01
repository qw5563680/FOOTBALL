"""T266：一轮问赔率。回答全是照文档的样子造的，没有一条真报价，禁止真实请求。"""

import json
import os
import re
import subprocess
import sys
import textwrap
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qsl, urlsplit

import pytest
import responses

from zucai import cloud_odds_probe as probe
from zucai.cloud_feeds import export_feeds, main
from zucai.db import get_engine, init_db

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/football-feeds.yml"
KINDS = {
    1: "Match Winner",
    4: "Asian Handicap",
    9: "Handicap Result",
    19: "Asian Handicap First Half",
}


def day(offset):
    return (datetime.now(UTC) + timedelta(days=offset)).date().isoformat()


def named(names):
    return [dict(id=key, name=name) for key, name in names.items()]


def quote(fixture, at, books=("甲公司", "乙公司")):
    # Two layouts of the same line: inside the text, or in a field of its own.
    values = {
        "甲公司": [dict(value="Home -0.5", odd="71.93"), dict(value="Away -0.5", odd="81.97")],
        "乙公司": [dict(value=side, handicap="-0.5", odd="71.93") for side in ("Home", "Away")],
    }
    other = dict(id=1, name="Match Winner", values=[dict(value="Home", odd="92.10")])
    return dict(
        league=dict(id=39, name="Premier League", country="England", season=2026),
        fixture=dict(id=fixture, date=f"{at}T15:00:00+00:00"),
        update=f"{at}T03:00:00+00:00",
        bookmakers=[
            dict(id=n, name=name, bets=[other, dict(id=4, name="", values=values.get(name, []))])
            for n, name in enumerate(books, 1)
        ],
    )


def offered(endpoint, asked):
    """Nine pages tomorrow, one page for the last six days, nothing older."""
    page = int(asked.get("page", 1))
    if endpoint == "odds/bets":
        return named(KINDS), 1
    if endpoint == "odds/bookmakers":
        return named({1: "甲公司", 2: "乙公司", 3: "丙公司"}), 1
    if endpoint == "odds/mapping":
        return [quote(500 + page, day(page))], 7
    if asked["date"] == day(1):
        return [quote(page, day(1))], 9
    if asked["date"] in {day(-1), day(-3), day(-6)}:
        return [quote(100, asked["date"], ("甲公司",)), quote(101, asked["date"], ("丙公司",))], 1
    return [], 0


@pytest.fixture
def env(tmp_path, monkeypatch):
    summary = tmp_path / "summary"
    for key, value in dict(
        GITHUB_ACTIONS="true",
        GITHUB_EVENT_NAME="workflow_dispatch",
        RUNNER_ENVIRONMENT="github-hosted",
        GITHUB_REF="refs/heads/main",
        ZUCAI_OPERATION="probe",
        API_FOOTBALL_KEY="offline-odds-placeholder",
        GITHUB_STEP_SUMMARY=str(summary),
    ).items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("ZUCAI_APIF_DAILY_CAP", raising=False)
    monkeypatch.setattr("zucai.sources.base.RateLimiter.wait", lambda self: None)
    db = tmp_path / "seed/zucai.db"
    db.parent.mkdir()
    engine = get_engine(db)
    init_db(engine)
    engine.dispose()
    now = datetime.now(UTC)
    quota = json.loads((ROOT / "data/fixtures/t22/quota_cases.json").read_bytes())["paid"]
    quota.update(date_utc=now.date().isoformat(), observed_utc=now.isoformat())
    path = db.parent / probe.QUOTA
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(quota))
    archive = tmp_path / "archive"
    export_feeds(db, archive, now.date(), "seed")
    asked = []

    def run(reply=offered, *args, http=200):
        """reply gives (rows, pages), or a whole body when the answer is meant to be refused."""

        def answer(request):
            url = urlsplit(request.url)
            endpoint, wanted = url.path.lstrip("/"), dict(parse_qsl(url.query))
            asked.append((endpoint, wanted))
            body = reply(endpoint, wanted)
            if isinstance(body, tuple):
                rows, pages = body
                paging = dict(current=int(wanted.get("page", 1)), total=pages)
                body = dict(get=endpoint, parameters=wanted, errors=[], results=len(rows))
                body.update(paging=paging, response=rows)
            left = {
                "X-RateLimit-Requests-Limit": "7500",
                "X-RateLimit-Requests-Remaining": str(7498 - len(asked)),
            }
            return body.pop("http", http), left, json.dumps(body, ensure_ascii=False)

        work = tmp_path / "work"
        work.mkdir()
        monkeypatch.chdir(work)
        command = (
            "cloud_feeds probe --run-id 77-1 --source apif --probe-kind odds --archive".split()
        )
        monkeypatch.setattr(sys, "argv", [*command, str(archive), *args])
        with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
            mock.add_callback("GET", re.compile(re.escape(probe.API) + "/.*"), callback=answer)
            main()
        assert not (work / "data/zucai.db").exists()
        return json.loads((work / "data" / probe.REPORT).read_bytes())

    return SimpleNamespace(
        run=run, asked=asked, archive=archive, summary=summary, root=tmp_path / "work/data"
    )


def stored(archive):
    return {
        path.relative_to(archive).as_posix(): path.read_bytes()
        for path in archive.rglob("*")
        if path.is_file()
    }


def test_fifteen_fixed_questions_answer_whether_whose_where_and_how_long(env, caplog):
    caplog.set_level("INFO")
    before = stored(env.archive)
    report = env.run()

    dates = [("odds", dict(date=day(n), bet="4")) for n in (1, -1, -3, -6, -8, -15)]
    more = [("odds", dict(date=day(1), bet="4", page=str(n))) for n in range(2, 7)]
    lists = [("odds/bets", {}), ("odds/bookmakers", {})]
    mapping = [("odds/mapping", {}), ("odds/mapping", dict(page="7"))]
    assert env.asked == [*lists, *dates, *mapping, *more]
    assert report["requests"] == len(env.asked) == probe.MAX_REQUESTS == 15

    assert report["handicaps"] == {"4": "Asian Handicap", "19": "Asian Handicap First Half"}
    assert report["bet"] == 4
    ahead = report["days"][day(1)]
    assert (ahead["pages"], ahead["read"], len(ahead["matches"])) == (9, 6, 6)
    assert [report["days"][day(n)]["pages"] for n in (-1, -3, -6, -8, -15)] == [1, 1, 1, 0, 0]
    assert ahead["matches"][0]["lines"] == {
        name: ["Home -0.5", "Away -0.5"] for name in ("甲公司", "乙公司")
    }

    text = env.summary.read_text()
    assert "问到 12 场，有让球盘的 9 场。" in text
    assert "甲公司 9、乙公司 6" in text and "England Premier League（39） 9" in text
    assert f"{day(-6)} 的比赛：共 1 页，读了 1 页、2 场。" in text
    assert f"{day(-8)} 的比赛：共 0 页，读了 1 页、0 场。" in text
    assert "登记的公司 3 家。" in text and "没问成 0 次。" in text

    # Every original stays with the run; the archive only learns how many requests were spent.
    originals = [p for p in (env.root / "raw").rglob("*.json") if not p.name.endswith("meta.json")]
    assert len(originals) == 15
    after = stored(env.archive)
    assert after.keys() == before.keys()
    changed = {name for name in after if after[name] != before[name]}
    assert changed == {probe.QUOTA, "feed_manifest.json"}
    for shown in (json.dumps(report), text, caplog.text, *map(bytes.decode, after.values())):
        assert "81.97" not in shown and "92.10" not in shown
        assert "71.93" not in shown and "offline-odds-placeholder" not in shown
    assert not any("甲公司".encode() in raw or b"Handicap" in raw for raw in after.values())


def test_a_short_day_is_read_to_its_last_page(env):
    def reply(endpoint, asked):
        rows, pages = offered(endpoint, asked)
        return rows, 3 if pages == 9 else pages

    report = env.run(reply)
    assert len(env.asked) == 12 and env.asked[-1][1]["page"] == "3"
    assert report["days"][day(1)]["read"] == report["days"][day(1)]["pages"] == 3


def test_no_handicap_kind_asks_no_match(env):
    report = env.run(
        lambda endpoint, asked: (
            (named({1: "Match Winner", 9: "Handicap Result"}), 1)
            if endpoint == "odds/bets"
            else ([], 1)
        )
    )
    assert [endpoint for endpoint, _ in env.asked] == [
        "odds/bets",
        "odds/bookmakers",
        "odds/mapping",
    ]
    assert report["bet"] is None and report["days"] == {}
    assert "玩法表里没有亚洲让球盘。" in env.summary.read_text()


ONE_PAGE = dict(current=1, total=1)
NO_FIELDS = dict(league=None, fixture=None, update=None, bookmakers=None)
TEXT_PRICES = dict(quote(1, "2026-12-30"), bookmakers=[dict(name="甲公司", bets=[dict(id=4)])])
TEXT_PRICES["bookmakers"][0]["bets"][0]["values"] = ["Home -0.5"]


@pytest.mark.parametrize(
    "refusal",
    [
        dict(http=500, errors=[], paging=ONE_PAGE, response=[]),
        dict(errors={"date": "wrong"}, paging=ONE_PAGE, response=[]),
        dict(errors=[], response=[]),
        dict(errors=[], paging=ONE_PAGE, response=[NO_FIELDS]),
        dict(errors=[], paging=ONE_PAGE, response=[TEXT_PRICES]),
    ],
    ids=["http", "errors", "no-paging", "no-fields", "text-prices"],
)
def test_one_refused_day_keeps_its_original_and_the_rest_go_on(env, refusal):
    def reply(endpoint, asked):
        if asked.get("date") == day(-3):
            return dict(refusal, get="odds")
        return offered(endpoint, asked)

    report = env.run(reply)
    assert len(env.asked) == 15
    failed = [item for item in report["questions"] if item["outcome"] != "ok"]
    assert [item["parameters"]["date"] for item in failed] == [day(-3)]
    assert failed[0]["reason"] and failed[0]["raw_sha256"] and day(-3) not in report["days"]
    assert "没问成 1 次。" in env.summary.read_text()


def test_unknown_kinds_are_not_reported_as_no_handicap(env):
    refused = dict(get="odds/bets", errors={"plan": "not in this plan"}, response=[])
    report = env.run(
        lambda endpoint, asked: refused if endpoint == "odds/bets" else offered(endpoint, asked)
    )
    text = env.summary.read_text()
    assert report["bet"] is None and "玩法表没问成" in text and "没有亚洲让球盘。" not in text


def test_daily_reserve_stops_before_the_first_question(env):
    path = env.archive / probe.QUOTA
    quota = json.loads(path.read_bytes())
    quota.update(used=6500, remaining=1000)
    path.write_text(json.dumps(quota))
    manifest = json.loads((env.archive / "feed_manifest.json").read_bytes())
    manifest["files"][probe.QUOTA] = sha256(path.read_bytes()).hexdigest()
    (env.archive / "feed_manifest.json").write_text(json.dumps(manifest))
    report = env.run()
    assert env.asked == [] and report["requests"] == 0 and report["stopped"]
    assert [item["endpoint"] for item in report["questions"]] == ["odds/bets"]
    assert "玩法表没问成" in env.summary.read_text()


@pytest.mark.parametrize(
    "key,value",
    [
        ("GITHUB_ACTIONS", "false"),
        ("GITHUB_EVENT_NAME", "schedule"),
        ("RUNNER_ENVIRONMENT", "self-hosted"),
        ("ZUCAI_OPERATION", "daily"),
        ("GITHUB_REF", "refs/heads/test"),
    ],
)
def test_only_a_manual_probe_on_main_may_ask(env, monkeypatch, key, value):
    before = stored(env.archive)
    monkeypatch.setenv(key, value)
    with pytest.raises(ValueError):
        env.run()
    assert env.asked == [] and stored(env.archive) == before


@pytest.mark.parametrize("extra", [("--leagues", "39"), ("--seasons", "2026")])
def test_scope_arguments_are_refused(env, capsys, extra):
    with pytest.raises(SystemExit):
        env.run(offered, *extra)
    assert env.asked == [] and "odds probe" in capsys.readouterr().err


def _steps():
    return WORKFLOW.read_text().split("  apis:\n", 1)[1].split("      - name:")


@pytest.mark.parametrize(
    "options,changes,valid",
    [
        ({}, {}, True),
        ({"max_requests": 15}, {}, False),
        ({}, {"ODDS_INPUTS": '{"days":1}'}, False),
        ({}, {"ODDS_INPUTS": '{"gate":true}'}, False),
        ({}, {"ODDS_INPUTS": '{"max_requests":15}'}, False),
        ({}, {"ODDS_INPUTS": '{"days":3,"gate":false,"max_requests":7000,"resume":true}'}, True),
        ({}, {"LEAGUES": "39"}, False),
        ({}, {"SEASONS": "2026"}, False),
        ({}, {"ZUCAI_OPERATION": "daily"}, False),
        ({}, {"GITHUB_REF_NAME": "test"}, False),
    ],
)
def test_workflow_accepts_only_the_bare_kind(options, changes, valid):
    step = next(s for s in _steps() if "Validate dispatch options" in s)
    condition, script = step.split("        run: |\n", 1)
    assert "'odds'" in condition
    environment = dict(
        os.environ,
        DISPATCH_OPTIONS=json.dumps(dict(probe_kind="odds", **options)),
        ZUCAI_OPERATION="probe",
        GITHUB_REF_NAME="main",
        LEAGUES="",
        SEASONS="",
    )
    done = subprocess.run(
        ["bash", "-eu", "-c", textwrap.dedent(script)],
        env=environment | changes,
        capture_output=True,
    )
    assert (done.returncode == 0) is valid, done.stderr


def test_workflow_passes_only_the_kind(tmp_path):
    step = next(s for s in _steps() if "Probe API-Football permissions" in s)
    script = textwrap.dedent(step.split("        run: |\n", 1)[1])
    recorder = tmp_path / "python"
    recorder.write_text('#!/bin/bash\nprintf "%s\\n" "$@" > "$CAPTURE_ARGS"\n')
    recorder.chmod(0o755)
    subprocess.run(
        ["bash", "-eu", "-c", script],
        check=True,
        capture_output=True,
        env=dict(
            PATH=str(tmp_path) + os.pathsep + os.defpath,
            WORK_DIR=str(tmp_path / "work"),
            CAPTURE_ARGS=str(tmp_path / "args"),
            GITHUB_RUN_ID="77",
            GITHUB_RUN_ATTEMPT="1",
            PROBE_KIND="odds",
            PROBE_LEAGUES="",
            PROBE_SEASONS="",
        ),
    )
    assert (tmp_path / "args").read_text().split()[-4:] == [
        "--source",
        "apif",
        "--probe-kind",
        "odds",
    ]


@pytest.mark.parametrize("odd", [None, "待定", "nan", {}, True])
def test_invalid_price_is_never_evidence_of_an_offer(env, odd):
    def reply(endpoint, asked):
        rows, pages = offered(endpoint, asked)
        if asked.get("date") == day(-3):
            value = rows[0]["bookmakers"][0]["bets"][1]["values"][0]
            if odd is None:
                del value["odd"]
            else:
                value["odd"] = odd
        return rows, pages

    report = env.run(reply)
    assert day(-3) not in report["days"]
    assert len(env.asked) == 15 and report["questions"][4]["raw_sha256"]
    assert "价钱" in report["questions"][4]["reason"]


@pytest.mark.parametrize("bad", ["9", -1, True, None])
def test_malformed_page_count_does_not_block_the_other_dates(env, bad):
    def reply(endpoint, asked):
        rows, pages = offered(endpoint, asked)
        return rows, bad if pages == 9 else pages

    report = env.run(reply)
    assert len(env.asked) == 10 and day(1) not in report["days"]
    assert "页" in report["questions"][2]["reason"]
    assert report["mapping"]["last"]["matches"] == 1


def test_no_more_than_five_extra_pages_even_if_mapping_has_one_page(env):
    def reply(endpoint, asked):
        rows, pages = offered(endpoint, asked)
        return rows, 1 if endpoint == "odds/mapping" else pages

    report = env.run(reply)
    assert len(env.asked) == 14 and report["days"][day(1)]["read"] == 6


def test_latest_last_page_stops_the_questions(env):
    def reply(endpoint, asked):
        rows, pages = offered(endpoint, asked)
        return rows, 2 if endpoint == "odds" and "page" in asked else pages

    report = env.run(reply)
    assert len(env.asked) == 11 and env.asked[-1][1]["page"] == "2"
    assert report["days"][day(1)]["pages"] == 2


def test_tied_kinds_no_prices_and_no_disclosure_on_refusal(env, caplog):
    def reply(endpoint, asked):
        if endpoint == "odds/bets":
            return named({12: "Asian Handicap", 4: "Asian Handicap", 2: "Asian Handicap HT"}), 1
        if endpoint == "odds":
            return [quote(1, asked["date"], ("丙公司",))], 1
        if endpoint == "odds/bookmakers":
            return dict(http=403, errors={"plan": "price 62.89"})
        return offered(endpoint, asked)

    caplog.set_level("INFO")
    report = env.run(reply)
    text = env.summary.read_text()
    assert report["bet"] == 4
    assert "没拿到价" in text and "HTTP 403" in text
    assert "登记的公司 0 家" not in text
    for shown in (text, json.dumps(report), caplog.text):
        assert "62.89" not in shown


@pytest.mark.parametrize(
    "extra",
    [("--slot", "early"), ("--days", "3"), ("--through", "2026-12-30"), ("--db", "data/other.db")],
)
def test_even_default_valued_extra_switches_are_refused(env, extra):
    with pytest.raises(SystemExit):
        env.run(offered, *extra)
    assert not env.asked


def test_quota_is_reserved_again_before_each_send(env, monkeypatch):
    from zucai.sources.apif_quota import DailyQuota, QuotaExceeded

    check = DailyQuota.before_request
    attempts = []

    def guard(self, **options):
        attempts.append(options["remaining_after"])
        if len(attempts) == 4:
            raise QuotaExceeded("reserve")
        return check(self, **options)

    monkeypatch.setattr(DailyQuota, "before_request", guard)
    report = env.run()
    assert attempts == [1000] * 4 and len(env.asked) == report["requests"] == 3
    assert report["stopped"] and "配额" in env.summary.read_text()


@pytest.mark.parametrize("endpoint,table", [("odds/bets", "玩法表"), ("odds/bookmakers", "公司表")])
@pytest.mark.parametrize(
    "bad", [{"id": 77}, {"id": 0, "name": "异常"}, None, {"id": True, "name": "异常"}]
)
def test_one_bad_name_does_not_hide_readable_rows(env, endpoint, table, bad):
    def reply(path, asked):
        rows, pages = offered(path, asked)
        if path == endpoint:
            rows.insert(0, bad)
        return rows, pages

    report = env.run(reply)
    assert len(env.asked) == report["requests"] == 15
    assert report["bet"] == 4 and report["bookmakers"]["1"] == "甲公司"
    assert f"{table}有 1 行看不懂，跳过了。" in env.summary.read_text()
    assert all(q["outcome"] == "ok" for q in report["questions"])


@pytest.mark.parametrize("endpoint", ["odds/bets", "odds/bookmakers"])
def test_no_readable_names_marks_only_that_table_unknown(env, endpoint):
    def reply(path, asked):
        if path == endpoint:
            return [{"id": 0, "name": "Asian Handicap"}, {"id": 4}], 1
        return offered(path, asked)

    report = env.run(reply)
    failed = [item for item in report["questions"] if item["outcome"] != "ok"]
    assert [item["endpoint"] for item in failed] == [endpoint]
    assert failed[0]["raw_sha256"] and "没有一行看得懂" in failed[0]["reason"]
    if endpoint == "odds/bets":
        assert len(env.asked) == 4 and all(path != "odds" for path, _ in env.asked)
        assert not report["kinds_known"] and "还不知道" in env.summary.read_text()
    else:
        assert report["bookmakers"] is None and len(env.asked) == 15
        assert "登记的公司 0 家" not in env.summary.read_text()


def test_unknown_line_on_first_page_preserves_remaining_questions(env):
    def reply(endpoint, asked):
        rows, pages = offered(endpoint, asked)
        if asked.get("date") == day(1) and "page" not in asked:
            rows[0]["bookmakers"][0]["bets"][1]["values"][0]["value"] = "未知盘口"
        return rows, pages

    report = env.run(reply)
    assert len(env.asked) == 15
    assert [params["page"] for _, params in env.asked[-5:]] == list("23456")
    assert report["questions"][2]["outcome"] == "error" and report["questions"][2]["raw_sha256"]
    assert report["days"][day(1)]["read"] == 5
    assert [r["fixture"] for r in report["days"][day(1)]["matches"]] == [2, 3, 4, 5, 6]


def test_unreadable_prices_are_reported_as_unknown(env):
    def reply(endpoint, asked):
        if endpoint == "odds":
            return [NO_FIELDS], 9 if asked["date"] == day(1) else 1
        return offered(endpoint, asked)

    report = env.run(reply)
    assert report["requests"] == 15 and not report["days"]
    assert len([q for q in report["questions"] if q["outcome"] == "error"]) == 11
    text = env.summary.read_text()
    assert "没拿到价" not in text and "有没有价还不知道" in text
    assert "11 页没问成" in text and "哪几家有（场数）：没有" not in text
