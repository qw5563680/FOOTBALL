"""Synthetic (合成) HTTP, release, weekly storage and digest scenarios. No real requests."""

import json
import re
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest
import responses

from test_daily_digest import digest_archive as digest_archive
from test_t225_standings_check import AT, A, B, census, page
from test_t225_standings_probe import env as env
from test_t225_standings_probe import sample
from zucai import cloud_standings_probe as probe
from zucai import standings_weekly as weekly
from zucai.cloud_feeds import archive_info, restore_feeds
from zucai.predict.base import utc

FRIDAY = utc("2026-12-25T00:00Z")
URL = re.compile(r"^https://v3\.football\.api-sports\.io/standings\?")


def reply(request):
    args = dict(parse_qsl(urlsplit(request.url).query))
    code, year = int(args["league"]), int(args["season"])
    country, name = next((co, n) for k, co, n in probe.LEAGUES.values() if k == code)
    doc = sample("single")
    doc["parameters"] = args
    doc["response"][0]["league"].update(id=code, country=country, name=name, season=year)
    if code == 39:
        doc.update(response=[], results=0)
    return 200, {}, json.dumps(doc)


@pytest.fixture
def collect(env, monkeypatch):
    monkeypatch.setenv("FEED_MODE", "apis")
    monkeypatch.setenv("ZUCAI_OPERATION", "daily")

    def run(n, now=FRIDAY):
        return weekly.collect(env.archive, f"225-{n}", now)

    return run


def test_friday_rollover_empty_zip_quota_manifest_and_restore_two_runs(
    collect, env, tmp_path, monkeypatch
):
    # Recreate the 12-26 configuration before individual 2027 seasons were added.
    zones = json.loads(probe.ZONES.read_bytes())
    for seasons in zones["leagues"].values():
        seasons.pop("2027", None)
    monkeypatch.setattr(probe, "ZONES", write(tmp_path, "zones.json", zones))
    before = archive_info(env.archive)["files"]
    with responses.RequestsMock() as http:
        http.add_callback("GET", URL, callback=reply)
        one = collect(1)
        assert one["complete"] and one["requests"] == len(http.calls) == 30
        assert one["seasons"][0]["outcome"] == "empty"
        assert "空表" in one["seasons"][0]["reason"]
        assert all(r["asset"]["name"] == "stats-raw-225-1-standings.zip" for r in one["seasons"])
        saved = (env.archive / weekly.WEEKLY).read_bytes()
        files = archive_info(env.archive)["files"]
        assert weekly.WEEKLY not in files and probe.REPORT not in files
        assert files[probe.QUOTA] != before[probe.QUOTA]
        assert files[probe.QUOTA] == sha256((env.archive / probe.QUOTA).read_bytes()).hexdigest()
        restore_feeds(env.archive, tmp_path / "second/data/db.sqlite")
        assert collect(2, FRIDAY + timedelta(days=7, seconds=-1)) is None
        assert len(http.calls) == 30 and (env.archive / weekly.WEEKLY).read_bytes() == saved
        next_week = collect(3, FRIDAY + timedelta(days=7))
        assert len(http.calls) == 60 and next_week["complete"]
        assert len(next_week["unconfigured"]) == 10
        assert ("中超", "2026") in {(r["league"], r["season"]) for r in next_week["seasons"]}
        assert all(r["source_run"] == "225-3-standings" for r in next_week["seasons"])
        restore_feeds(env.archive, tmp_path / "third/data/db.sqlite")


def test_failure_still_publishes_quota_and_retries_only_missing_season(collect, env):
    def first(request):
        if "league=39&" in request.url:
            return 503, {}, json.dumps({"errors": ["合成错误"]})
        return reply(request)

    with responses.RequestsMock() as http:
        http.add_callback("GET", URL, callback=first)
        report = collect(1)
        assert not report["complete"] and report["seasons"][0]["reason"]
        assert len(http.calls) == 30
    with responses.RequestsMock() as http:
        http.add_callback("GET", URL, callback=reply)
        again = collect(2)
        assert again["complete"] and len(http.calls) == 1
        assert again["seasons"][1]["source_run"] == "225-1-standings"
        assert again["seasons"][1]["fetched_utc"] == report["seasons"][1]["fetched_utc"]


def test_time_limit_saves_finished_pages_and_preserves_quota(collect, env, monkeypatch):
    clock = [0]
    monkeypatch.setattr(probe, "monotonic", lambda: clock[0])

    def slow(request):
        clock[0] = 481
        return reply(request)

    with responses.RequestsMock() as http:
        http.add_callback("GET", URL, callback=slow)
        start = collect(1)
        assert len(http.calls) == 1 and not start["complete"]
        assert start["seasons"][0]["asset"] and "时限" in start["seasons"][1]["reason"]
    monkeypatch.setattr(probe, "RESERVE", 99999)
    with responses.RequestsMock() as http:
        limited = collect(2)
        assert not http.calls and "额度" in limited["seasons"][1]["reason"]
        assert limited["seasons"][0]["asset"] == start["seasons"][0]["asset"]
        archive_info(env.archive)


@pytest.mark.parametrize(
    "key,value",
    [("FEED_MODE", "probe"), ("GITHUB_REF", "refs/heads/fix"), ("GITHUB_ACTIONS", "false")],
)
def test_collect_requires_main_daily(collect, monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with responses.RequestsMock() as http, pytest.raises(ValueError):
        collect(1)
    assert not http.calls


def write(root, name, doc):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False))
    return path


def report(*rows, at=AT):
    return dict(
        fetched_utc=at.isoformat(),
        week="2026-06-19",
        seasons=list(rows),
        complete=True,
        run_id="225-1-standings",
        unconfigured=[],
    )


def result(kind, season="2026", team=1, league="中超"):
    return dict(league=league, season=season, outcome=kind, official=[{"team_id": team}], ours=[])


def test_skip_without_restore_config_changes_force_check_and_failure_keeps_file(
    tmp_path, monkeypatch
):
    from zucai.predict.goal_pricing import standings_check as check

    calls = []

    def restore(archive, database):
        calls.append(archive)
        database.parent.mkdir(parents=True, exist_ok=True)
        database.write_bytes(b"synthetic")

    monkeypatch.setattr(weekly, "restore_feeds", restore)
    monkeypatch.setattr(weekly, "model_tables", lambda *a: (census((0, [A, B])), {}, {}))
    paths = [write(tmp_path, p.name, json.loads(p.read_bytes())) for p in weekly.CONFIGS]
    monkeypatch.setattr(weekly, "CONFIGS", paths)
    weekly_path = write(tmp_path, weekly.WEEKLY, report(page(A, B)))
    write(tmp_path, probe.REPORT, report(page(A)))
    first = weekly.run_check(tmp_path, AT)
    assert first["seasons"][0]["outcome"] == "一样"
    assert len(first["config_sha256"]) == 3
    assert weekly.run_check(tmp_path, AT) is None and len(calls) == 1
    for i, p in enumerate(paths, 2):
        p.write_bytes(p.read_bytes() + b"\n")
        assert weekly.run_check(tmp_path, AT) and len(calls) == i
    before = (tmp_path / weekly.CHECK).read_bytes()
    weekly_path.write_text(json.dumps(report(page(A), at=AT + timedelta(days=1))))

    def fail(*args):
        raise OSError("合成写文件错")

    monkeypatch.setattr(weekly, "_atomic_write", fail)
    with pytest.raises(OSError):
        weekly.run_check(tmp_path, AT + timedelta(days=1))
    assert (tmp_path / weekly.CHECK).read_bytes() == before and len(calls) == 5
    # The approved list has to load. What is in it is data, not code.
    check.read_exceptions()


def test_weekly_digest_and_old_changes(tmp_path):
    now = utc("2027-01-02T00:00Z")
    current = result("只差积分")
    old = result("进失球也差", "2025")
    source = report(page(A, B), at=now)
    write(tmp_path, weekly.WEEKLY, source)
    previous = report(current, old, at=now)
    previous.update(checked_utc=now.isoformat(), last_success_utc=now.isoformat())
    weekly.mark_history(previous, None, source, now)
    assert old["original"]
    write(tmp_path, weekly.CHECK, previous)
    msg = weekly.digest(tmp_path, now)
    assert (
        "现在这一季 1 个联赛对不上" in msg
        and "中超" in msg
        and "只差积分" in msg
        and "往季" not in msg
    )
    for kind in ["官方多 1 场，等下周", "还没成表", "还没开踢", "已查清", "一样"]:
        current["outcome"] = kind
        write(tmp_path, weekly.CHECK, previous)
        assert not weekly.digest(tmp_path, now)
    for kind, team in [("只差积分", 1), ("进失球也差", 2)]:
        changed = dict(previous, seasons=[current, result(kind, "2025", team)])
        weekly.mark_history(changed, previous, source, now)
        write(tmp_path, weekly.CHECK, changed)
        assert "往季新冒出 1 季对不上" in weekly.digest(tmp_path, now)
        assert "往季" not in weekly.digest(tmp_path, now + timedelta(days=8))
    assert "9 天没对成" in weekly.digest(tmp_path, now + timedelta(days=9))
    source["unconfigured"] = ["中超", "美职"]
    write(tmp_path, weekly.WEEKLY, source)
    assert "2 个联赛这一季没配积分表" in weekly.digest(tmp_path, now)
    assert "没配积分表" in weekly.digest(tmp_path, now + timedelta(hours=23))
    assert "没配积分表" not in weekly.digest(tmp_path, now + timedelta(days=1))
    assert "没对成" not in weekly.digest(tmp_path, now + timedelta(days=8))
    assert "没对成" in weekly.digest(tmp_path, now + timedelta(days=9))
    assert not weekly.digest(tmp_path / "empty", now)


@pytest.mark.parametrize(
    "official,ours,known",
    [
        ([10], [5], True),  # Two records of the club are merged and our number changes.
        ([12], [4], False),
        ([10, 11], [4, 6], False),
        ([10], [4, 6], False),
    ],
)
def test_a_merged_club_is_no_new_difference_of_a_past_season(official, ours, known):
    def past(official, ours):
        sides = dict(official=official, ours=ours)
        return result("只差积分", "2025") | {
            side: [{"team_id": number} for number in numbers] for side, numbers in sides.items()
        }

    now = utc("2027-01-02T00:00Z")
    source = report(page(A), at=now)
    before, after = report(past([10], [4])), report(past(official, ours))
    weekly.mark_history(before, None, source, now - timedelta(days=7))
    weekly.mark_history(after, before, source, now)
    (row,) = after["seasons"]
    assert row["original"] is known and ("notice_utc" in row) is not known


def test_workflow_steps_are_bounded_and_independent_of_first_friday():
    workflow = (Path(__file__).parents[1] / ".github/workflows/football-feeds.yml").read_text()
    apis = workflow.split("\n  apis:", 1)[1].split("      - name: Publish verified data")[0]
    score = workflow.split("\n  scoreboard:", 1)[1].split("      - name: Publish scoreboard")[0]
    for section, operation, minutes in [(apis, "collect", 10), (score, "check", 12)]:
        step = section.rsplit("      - name:", 1)[1]
        assert "continue-on-error: true" in step and f"timeout-minutes: {minutes}" in step
        assert "zucai.standings_weekly " + operation in step and "40 2 * * *" not in step
        if operation == "collect":
            assert "env.FEED_MODE == 'apis'" in step
            assert "github.ref_type == 'branch'" in step and "github.ref_name == 'main'" in step


def test_real_restore_and_check_without_model_or_changes_to_the_daily_archive(env, monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "penaltyblog", None)
    path = write(env.archive, weekly.WEEKLY, report(page()))
    before = archive_info(env.archive)["files"]
    result_doc = weekly.run_check(env.archive, AT)
    saved = json.loads((env.archive / weekly.CHECK).read_bytes())
    assert saved["counts"] == {"还没开踢": 1}
    assert saved["database_sha256"] == result_doc["database_sha256"]
    assert saved["weekly_sha256"] == sha256(path.read_bytes()).hexdigest()
    assert archive_info(env.archive)["files"] == before


def test_notices_do_not_restart_at_recheck_and_show_actual_timeout_source(tmp_path):
    now = AT + timedelta(days=10)
    source = report(page(A, B), at=now)
    source["first_attempt_utc"] = AT.isoformat()
    write(tmp_path, weekly.WEEKLY, source)
    current = [result("一样", "2025")]
    old = report(*current)
    changed = report(result("进失球也差", "2025"))
    weekly.mark_history(changed, old, source, AT)
    same = report(result("进失球也差", "2025"))
    weekly.mark_history(same, changed, source, now)
    write(tmp_path, weekly.CHECK, same)
    note = weekly.digest(tmp_path, now)
    assert "往季" not in note and "10 天没对成（取到了没对成）" in note
    write(tmp_path, weekly.WEEKLY, dict(source, complete=False))
    assert "10 天没对成（没取到）" in weekly.digest(tmp_path, now)
    (tmp_path / weekly.CHECK).write_text("{")
    assert not weekly.digest(tmp_path, now)


def test_digest_limit_includes_stopped_seasons(tmp_path):
    leagues = ("中超", "美职", "英超", "日乙")
    rows = [result("咱们的表停了", league=league) for league in leagues]
    doc = report(*rows)
    write(tmp_path, weekly.WEEKLY, doc)
    write(tmp_path, weekly.CHECK, doc)
    msg = weekly.digest(tmp_path, AT)
    assert "4 个联赛对不上" in msg and msg.count("咱们的表停了") == 3


def test_a_configured_season_is_not_fetched_before_it_begins():
    # 巴甲 already has 2027 on file while 2026 is still the season being played.
    for now, season in (("2026-12-31T23:59Z", "2026"), ("2027-01-01T00:00Z", "2027")):
        pages, _ = weekly._plan(utc(now))
        assert {r["season"] for r in pages if r["league"] == "巴甲"} == {season}
        assert len(pages) == 30


def test_the_report_shows_the_line_next_to_the_other_open_checks(digest_archive, tmp_path):
    from zucai.daily_digest import generate

    at = utc("2026-11-03T10:00Z")
    doc = report(result("只差积分"), at=at)
    write(digest_archive, weekly.WEEKLY, doc)
    write(digest_archive, weekly.CHECK, dict(doc, last_success_utc=at.isoformat()))
    text = generate(digest_archive, tmp_path / "out", now=at).read_text(encoding="utf-8")
    line = "官方积分榜：现在这一季 1 个联赛对不上（中超 只差积分）。"
    assert text.count(line) == 1
    assert text.index("采集状态：") < text.index(line) < text.index("采集归档 UTC：")
