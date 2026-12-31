"""T225-0 已存目录节选、合成积分榜和本地 Release，禁止真实请求。"""

import json
import os
import re
import subprocess
import sys
import textwrap
from datetime import UTC, date, datetime
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qsl, urlsplit
from zipfile import ZipFile

import pytest
import responses

from test_stats_rows import LocalRelease
from zucai import cloud_standings_probe as probe
from zucai.cloud_feeds import MANIFEST, archive_info, export_feeds, main, restore_feeds
from zucai.db import get_engine, init_db
from zucai.predict.seasons import season_bounds

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "data/fixtures"
FIRST = "https://v3.football.api-sports.io/standings?league=39&season=2021"
SECOND = "https://v3.football.api-sports.io/standings?league=39&season=2022"


def sample(name):
    return json.loads((FIXTURES / "t225/standings.json").read_bytes())[name]


def body(name):
    return (json.dumps(sample(name), ensure_ascii=False, indent=2) + "\n").encode()


@pytest.fixture
def env(tmp_path, monkeypatch):
    summary = tmp_path / "summary"
    for key, value in dict(
        GITHUB_ACTIONS="true",
        GITHUB_EVENT_NAME="workflow_dispatch",
        RUNNER_ENVIRONMENT="github-hosted",
        GITHUB_REF_NAME="main",
        GITHUB_REF="refs/heads/main",
        ZUCAI_OPERATION="probe",
        API_FOOTBALL_KEY="offline-standings-placeholder",
        GITHUB_STEP_SUMMARY=str(summary),
    ).items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("ZUCAI_APIF_DAILY_CAP", raising=False)
    monkeypatch.setattr("zucai.sources.base.RateLimiter.wait", lambda self: None)
    release = LocalRelease(tmp_path / "release")
    release.session = SimpleNamespace(close=lambda: None)
    monkeypatch.setattr(probe, "ReleaseStore", lambda: release)
    db = tmp_path / "seed/zucai.db"
    db.parent.mkdir()
    engine = get_engine(db)
    init_db(engine)
    engine.dispose()
    now = datetime.now(UTC)
    quota = json.loads((FIXTURES / "t22/quota_cases.json").read_bytes())["paid"]
    quota.update(date_utc=now.date().isoformat(), observed_utc=now.isoformat())
    path = db.parent / probe.QUOTA
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(quota))
    archive = tmp_path / "archive"
    export_feeds(db, archive, now.date(), "seed")

    def run(name, *args):
        work = tmp_path / name
        work.mkdir()
        monkeypatch.chdir(work)
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "cloud_feeds",
                "probe",
                "--archive",
                str(archive),
                "--run-id",
                name,
                "--source",
                "apif",
                "--probe-kind",
                "standings",
                *args,
            ],
        )
        main()
        assert not (work / "data/zucai.db").exists()
        assert not (work / "data/raw").exists()
        assert not (work / "data/stats_assets").exists()
        return json.loads((archive / probe.REPORT).read_bytes())

    return SimpleNamespace(run=run, release=release, archive=archive, summary=summary, db=db)


def test_fixed_plan_is_exactly_configured_league_seasons():
    rows = probe.season_plan()
    zones = json.loads(probe.ZONES.read_bytes())["leagues"]
    assert len(rows) == sum(map(len, zones.values())) and len(probe.LEAGUES) == 30
    assert {(r["league"], r["season"]) for r in rows} == {
        (name, season) for name, seasons in zones.items() for season in seasons
    }
    assert len({(r["league_id"], r["year"]) for r in rows}) == len(rows)
    assert {r["league_id"] for r in rows} == {
        39,
        40,
        41,
        61,
        62,
        71,
        78,
        79,
        80,
        88,
        89,
        94,
        95,
        98,
        99,
        103,
        104,
        113,
        114,
        119,
        135,
        140,
        169,
        188,
        235,
        244,
        253,
        292,
        293,
        307,
    }
    years = {(r["league"], r["season"]): r["year"] for r in rows}
    assert years["日职", "2026T"] == 2026
    assert years["日职", "2627"] == 2027
    assert years["日乙", "2627"] == 2026


def test_every_requested_year_covers_the_season_and_offers_standings():
    catalogue = json.loads((FIXTURES / "t225/catalogue-seasons.json").read_bytes())
    assert catalogue["columns"] == ["year", "start", "end", "coverage.standings"]
    # 目录样本是 2026 年 11 月的原件，没有 2027 年起的季。
    rows = [
        r for r in probe.season_plan() if season_bounds(r["season"], r["league"])[0].year < 2027
    ]
    assert len(rows) == 179
    assert set(catalogue["leagues"]) == {str(r["league_id"]) for r in rows}
    for row in rows:
        seasons = catalogue["leagues"][str(row["league_id"])]
        matches = [s for s in seasons if s[0] == row["year"]]
        assert len(matches) == 1, row
        _, start, end, standings = matches[0]
        low, high = season_bounds(row["season"], row["league"])
        assert low.date() <= date.fromisoformat(start) <= date.fromisoformat(end) < high.date(), row
        assert standings is True, row


def test_readback_resume_and_restore(env, tmp_path):
    db = env.db.read_bytes()
    before = archive_info(env.archive)["files"]
    with responses.RequestsMock() as http:
        http.get(FIRST, body=body("single"))
        report = env.run("one", "--max-requests", "1")
        assert report["requests"] == len(http.calls) == 1
        assert report["counts"] == {"complete": 1, "pending": len(probe.season_plan()) - 1}
        first = report["seasons"][0]
        assert all("max_requests" in r["reason"] for r in report["seasons"][1:])
        assert first["table_count"] == 1
        assert (first["country"], first["name"]) == ("England", "Premier League")
        (table,) = first["tables"]
        assert (table["group"], table["team_count"]) == ("合成常规赛", 2)
        assert table["teams"][0] == dict(
            team_id=912301,
            name="合成甲队",
            rank=1,
            played=3,
            win=2,
            draw=1,
            lose=0,
            goals_for=5,
            goals_against=3,
            points=7,
            description="合成说明",
            status="same",
            update="2022-05-20T10:00:00+00:00",
        )
        assert table["teams"][1]["points"] == -1
        asset = first["asset"]
        assert env.release.downloads == [(asset["tag"], asset["name"])]
        path = env.release.root / asset["tag"] / asset["name"]
        assert sha256(path.read_bytes()).hexdigest() == asset["sha256"]
        with ZipFile(path) as bundle:
            assert bundle.read(first["member"]) == body("single")
            assert sha256(body("single")).hexdigest() == first["raw_sha256"]
        http.get(SECOND, body=body("multi"))
        report = env.run("two", "--max-requests", "1")
        assert [c.request.url for c in http.calls] == [FIRST, SECOND]
        assert report["seasons"][0] == {**first, "outcome": "reused"}
        second = report["seasons"][1]
        assert second["table_count"] == 2
        assert [(t["group"], t["team_count"]) for t in second["tables"]] == [
            ("合成 A", 1),
            ("合成 B", 1),
        ]
    summary = env.summary.read_text()
    for value in [
        "英超 2122 39 England Premier League",
        first["raw_sha256"],
        asset["name"],
        "合成甲队",
        "合成 B",
        "合成丙队",
        "合成 &lt;示例&gt;",
        "2023-02-12T12:00",
    ]:
        assert value in summary
    assert db == env.db.read_bytes()
    after = archive_info(env.archive)["files"]
    assert {k for k, v in after.items() if before.get(k) != v} == {probe.QUOTA, probe.REPORT}
    restore = tmp_path / "restore/zucai.db"
    restore.parent.mkdir()
    restore_feeds(env.archive, restore)
    assert (restore.parent / probe.REPORT).read_bytes() == (env.archive / probe.REPORT).read_bytes()


@pytest.mark.parametrize(
    ("case", "status", "reason"),
    [
        ("empty", 200, "回答为空"),
        ("denied", 403, "合成权限不足"),
        ("error", 403, "合成服务错误"),
        ("denied", 200, "合成权限不足"),
        ("plan", 200, "合成套餐不支持"),
    ],
)
def test_terminal_failures_are_archived_and_not_retried(env, case, status, reason):
    with responses.RequestsMock() as http:
        http.get(FIRST, body=body(case), status=status)
        report = env.run("error", "--max-requests", "1")
        row = report["seasons"][0]
        assert report["requests"] == len(http.calls) == 1
        assert (row["http"], row["outcome"], row["tables"]) == (status, "failed", [])
        assert row["asset"] and reason in row["reason"] and reason in env.summary.read_text()
        http.get(SECOND, body=body("multi"))
        again = env.run("again", "--max-requests", "1")
        assert again["seasons"][0] == row
        assert [c.request.url for c in http.calls] == [FIRST, SECOND]


@pytest.mark.parametrize(
    ("case", "status", "reason"),
    [
        ("empty", 429, "HTTP 429"),
        ("empty", 503, "HTTP 503"),
        ("error", 500, "合成服务错误"),
        ("error", 200, "合成服务错误"),
        ("limited", 200, "合成限流"),
    ],
)
def test_transient_failures_retry_once_next_run_within_budget(env, case, status, reason):
    with responses.RequestsMock() as http:
        http.get(FIRST, body=body(case), status=status)
        report = env.run("first", "--max-requests", "1")
        original = report["seasons"][0]
        assert report["requests"] == len(http.calls) == 1
        assert original["http"] == status and original["outcome"] == "failed"
        assert not original["tables"] and reason in original["reason"]
        assert reason in env.summary.read_text()
        asset = original["asset"]
        path = env.release.root / asset["tag"] / asset["name"]

        http.get(FIRST, body=body("single"))
        again = env.run("retry", "--max-requests", "1")
        assert again["requests"] == 1 and again["remaining_quota"] == report["remaining_quota"] - 1
        assert [c.request.url for c in http.calls] == [FIRST, FIRST]
        recovered = again["seasons"][0]
        assert recovered["outcome"] == "complete" and recovered["source_run"] == "retry"
        assert recovered["asset"]["name"] != asset["name"]
        assert again["seasons"][1]["outcome"] == "pending"
        assert sha256(path.read_bytes()).hexdigest() == asset["sha256"]
        with ZipFile(path) as bundle:
            assert bundle.read(original["member"]) == body(case)

        http.get(SECOND, body=body("multi"))
        assert env.run("next", "--max-requests", "1")["seasons"][0]["outcome"] == "reused"
        assert [c.request.url for c in http.calls] == [FIRST, FIRST, SECOND]


@pytest.mark.parametrize(
    ("key", "wrong"),
    [("id", 1), ("country", "Other"), ("name", "Premier League 2"), ("season", 2020)],
)
def test_reject_other_competition_or_season(env, key, wrong):
    doc = sample("single")
    doc["response"][0]["league"][key] = wrong
    with responses.RequestsMock() as http:
        http.get(FIRST, json=doc)
        row = env.run("wrong", "--max-requests", "1")["seasons"][0]
        http.get(SECOND, body=body("multi"))
        assert env.run("again", "--max-requests", "1")["seasons"][0] == row
        assert [c.request.url for c in http.calls] == [FIRST, SECOND]
    assert row["asset"] and row["outcome"] == "failed" and "不符" in row["reason"]
    assert not row["tables"]
    assert row[{"id": "returned_id", "season": "returned_year"}.get(key, key)] == wrong


@pytest.mark.parametrize("problem", ["upload", "readback"])
def test_unverified_upload_does_not_count_or_lose_quota(env, monkeypatch, problem):
    before = json.loads((env.archive / probe.QUOTA).read_bytes())["used"]
    with responses.RequestsMock() as http:
        http.get(FIRST, body=body("single"))
        with monkeypatch.context() as patch:
            if problem == "upload":
                patch.setattr(env.release, "upload", lambda tag, path: {})
            else:
                patch.setattr(env.release, "download", lambda t, n, p: p.write_bytes(b"bad zip"))
            report = env.run("bad", "--max-requests", "1")
        row = report["seasons"][0]
        assert report["archive_error"] and row["outcome"] == "failed"
        assert row["asset"] is None and not row["tables"]
        assert json.loads((env.archive / probe.QUOTA).read_bytes())["used"] == before + 1
        assert env.run("retry", "--max-requests", "1")["seasons"][0]["outcome"] == "complete"
        assert [c.request.url for c in http.calls] == [FIRST, FIRST]


def test_bad_old_zip_and_untrusted_cached_tables_are_rechecked(env):
    with responses.RequestsMock() as http:
        http.get(FIRST, body=body("single"))
        asset = env.run("one", "--max-requests", "1")["seasons"][0]["asset"]
        (env.release.root / asset["tag"] / asset["name"]).write_bytes(b"broken")
        assert env.run("two", "--max-requests", "1")["seasons"][0]["source_run"] == "two"
        assert [c.request.url for c in http.calls] == [FIRST, FIRST]


def test_shared_quota_keeps_reserve_and_default_limit(env):
    with responses.RequestsMock() as http:
        http.get(
            FIRST,
            body=body("single"),
            headers={
                "X-RateLimit-Requests-Limit": "7500",
                "X-RateLimit-Requests-Remaining": "1000",
            },
        )
        report = env.run("cap")
        assert report["max_requests"] == 200 and report["remaining_quota"] == 1000
        assert len(http.calls) == 1 and "额度" in report["seasons"][1]["reason"]
        assert env.run("again")["requests"] == 0
        assert len(http.calls) == 1


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("GITHUB_ACTIONS", "false"),
        ("GITHUB_EVENT_NAME", "schedule"),
        ("RUNNER_ENVIRONMENT", "self-hosted"),
        ("GITHUB_REF", "refs/tags/main"),
        ("GITHUB_REF_NAME", "dev"),
        ("ZUCAI_OPERATION", "daily"),
    ],
)
def test_manual_main_probe_only(env, monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with responses.RequestsMock() as http, pytest.raises(ValueError):
        env.run("bad")
    assert not http.calls and not env.release.selections


@pytest.mark.parametrize(
    "args",
    [
        ("--max-requests", "0"),
        ("--max-requests", "201"),
        ("--leagues", "39"),
        ("--seasons", "2021"),
        ("--source", "fd"),
        ("--per-scope", "1"),
    ],
)
def test_no_overrides(env, args):
    with responses.RequestsMock() as http, pytest.raises(SystemExit):
        env.run("bad", *args)
    assert not http.calls and not env.release.selections


def test_whole_plan_and_second_run_without_another_sports_request(env):
    leagues = {code: (country, name) for code, country, name in probe.LEAGUES.values()}
    total = len(probe.season_plan())
    requested = []

    def reply(request):
        args = dict(parse_qsl(urlsplit(request.url).query))
        code, year = int(args["league"]), int(args["season"])
        requested.append((code, year))
        country, name = leagues[code]
        doc = sample("single")
        doc["parameters"] = args
        league = doc["response"][0]["league"]
        league.update(id=code, country=country, name=name, season=year)
        # 合成 20 队，验证整批摘要仍然放得进单步大小上限。
        (group,) = league["standings"]
        group[:] = [
            {**group[0], "rank": i, "team": {"id": i, "name": f"合成队伍{i}"}} for i in range(1, 21)
        ]
        return 200, {}, json.dumps(doc)

    with responses.RequestsMock() as http:
        http.add_callback(
            "GET", re.compile(r"^https://v3\.football\.api-sports\.io/standings\?"), callback=reply
        )
        report = env.run("all")
        assert report["requests"] == len(set(requested)) == total
        assert (98, 2027) in requested and (98, 2026) in requested
        assert (99, 2026) in requested
        assert report["counts"] == {"complete": total}
        assert env.summary.stat().st_size < 1024 * 1024
        assert "美职 2026 253 USA Major League Soccer" in env.summary.read_text()
        again = env.run("allagain")
        assert again["requests"] == 0 and again["counts"] == {"reused": total}
        assert len(http.calls) == total and len(env.release.downloads) == 2


def test_recheck_each_member_and_rebuild_from_originals(env):
    with responses.RequestsMock() as http:
        http.get(FIRST, body=body("single"))
        http.get(SECOND, body=body("multi"))
        report = env.run("one", "--max-requests", "2")
        report["seasons"][0]["raw_sha256"] = "a" * 64
        report["seasons"][1]["tables"] = []
        meta = archive_info(env.archive)
        path = env.archive / probe.REPORT
        path.write_text(json.dumps(report))
        meta["files"][probe.REPORT] = sha256(path.read_bytes()).hexdigest()
        (env.archive / MANIFEST).write_text(json.dumps(meta))
        again = env.run("two", "--max-requests", "1")
        assert [c.request.url for c in http.calls] == [FIRST, SECOND, FIRST]
        assert again["seasons"][0]["outcome"] == "complete"
        assert again["seasons"][1]["outcome"] == "reused"
        assert len(again["seasons"][1]["tables"]) == 2


def test_unsafe_answer_is_not_archived_or_printed(env):
    with responses.RequestsMock() as http:
        doc = sample("error")
        doc["errors"]["service"] = "offline-standings-placeholder"
        http.get(FIRST, json=doc)
        report = env.run("secret", "--max-requests", "1")
    row = report["seasons"][0]
    assert row["outcome"] == "failed" and row["asset"] is None
    assert not env.release.uploaded_tags
    assert "offline-standings-placeholder" not in env.summary.read_text() + json.dumps(report)


def test_workflow_dispatch_guards_and_forwards_standings_budget(tmp_path):
    workflow = (ROOT / ".github/workflows/football-feeds.yml").read_text()
    steps = workflow.split("  apis:\n", 1)[1].split("      - name:")
    validate = next(s for s in steps if "Validate dispatch options" in s)
    step = next(s for s in steps if "Probe API-Football permissions" in s)
    assert "'standings'" in validate.split("        run: |")[0]
    assert "'standings'" in next(s for s in step.splitlines() if "GITHUB_TOKEN:" in s)
    assert (
        "STANDINGS_MAX_REQUESTS: ${{ fromJSON(inputs.options || '{}').max_requests || 200 }}"
        in step
    )
    check = textwrap.dedent(validate.split("        run: |\n")[1])
    for opts, overrides, valid in [
        ({}, {}, True),
        ({"max_requests": 200}, {}, True),
        ({"max_requests": 201}, {}, False),
        ({"max_requests": True}, {}, False),
        ({"max_requests": 0}, {}, False),
        ({"max_requests": "10"}, {}, False),
        ({"slot": "auto"}, {}, False),
        ({}, {"LEAGUES": "39"}, False),
        ({}, {"SEASONS": "2021"}, False),
        ({}, {"ZUCAI_OPERATION": "daily"}, False),
        ({}, {"GITHUB_REF": "refs/tags/main"}, False),
        ({}, {"GITHUB_REF": "refs/heads/test"}, False),
    ]:
        env = dict(
            os.environ,
            DISPATCH_OPTIONS=json.dumps(dict(probe_kind="standings", **opts)),
            ZUCAI_OPERATION="probe",
            LEAGUES="",
            SEASONS="",
            GITHUB_REF="refs/heads/main",
        )
        result = subprocess.run(
            ["bash", "-eu", "-c", check], env=env | overrides, capture_output=True
        )
        assert result.returncode == (0 if valid else 1)
    script = textwrap.dedent(step.split("        run: |\n")[1])
    for limit in ("", "17"):
        env = dict(
            PATH=os.defpath,
            WORK_DIR=str(tmp_path / ("work" + limit)),
            GITHUB_RUN_ID="offline",
            GITHUB_RUN_ATTEMPT="1",
            PROBE_KIND="standings",
            STANDINGS_MAX_REQUESTS=limit,
        )
        cmd = 'python() { printf "%s\\n" "$@"; }\n' + script
        result = subprocess.run(
            ["bash", "-eu", "-c", cmd], env=env, check=True, capture_output=True, text=True
        )
        assert result.stdout.splitlines()[-6:] == [
            "--source",
            "apif",
            "--probe-kind",
            "standings",
            "--max-requests",
            limit or "200",
        ]
