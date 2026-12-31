"""T197-1. Synthetic catalogue, season pages and a local immutable Release."""

import csv
import hashlib
import json
import logging
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
import responses

from test_stats_rows import LocalRelease
from zucai import cloud_season_pages_probe as probe
from zucai.cloud_feeds import MANIFEST, archive_info, export_feeds, main, restore_feeds
from zucai.db import get_engine, init_db

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data/fixtures/t197"
LATEST = "state/catalogue/latest.json"
RAW = "state/catalogue/seed/apif-raw.json"
META = "state/catalogue/seed/apif-meta.json"
API = "https://v3.football.api-sports.io/fixtures"
FIRST = API + "?league=9004&season=2025"
SECOND = API + "?league=9005&season=2027"


def put(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj))
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def env(tmp_path, monkeypatch):
    # Season-only cases must not inherit the approved list from a later data PR.
    monkeypatch.setattr(probe, "QUESTIONS", tmp_path / "questions.json")
    put(probe.QUESTIONS, [])
    for k, v in dict(
        GITHUB_ACTIONS="true",
        GITHUB_EVENT_NAME="workflow_dispatch",
        RUNNER_ENVIRONMENT="github-hosted",
        GITHUB_REF_NAME="main",
        GITHUB_REF="refs/heads/main",
        ZUCAI_OPERATION="probe",
        API_FOOTBALL_KEY="offline-season-pages-placeholder",
        GITHUB_STEP_SUMMARY=str(tmp_path / "summary"),
    ).items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("ZUCAI_APIF_DAILY_CAP", raising=False)
    monkeypatch.setattr("zucai.sources.base.RateLimiter.wait", lambda self: None)
    release = LocalRelease(tmp_path / "release")
    release.session = SimpleNamespace(close=lambda: None)
    monkeypatch.setattr(probe, "ReleaseStore", lambda: release)
    archive = tmp_path / "archive"
    db = tmp_path / "seed" / "zucai.db"
    db.parent.mkdir()
    engine = get_engine(db)
    init_db(engine)
    engine.dispose()
    catalogue = json.loads((SAMPLE / "leagues.json").read_bytes())
    # The two selected routes now require an explicit history registration.
    registry = probe.load_registry()
    for code in ("9004", "9005"):
        registry["providers"]["apif"][code] = dict(status="verified", history_only=True)
    monkeypatch.setattr(probe, "load_registry", lambda: registry)
    for row in catalogue["response"]:
        if row["league"]["id"] in (9004, 9005):
            row["seasons"] = row["seasons"][-1:]
            season = row["seasons"][-1]
            season["start"] = f"{season['year']}-02-01"
    digest = put(db.parent / RAW, catalogue)
    put(db.parent / META, dict(sha256=digest, fetched_at_utc="2027-02-10T12:00:00Z"))
    meta = dict(path="state/catalogue/seed/apif.json", raw_sha256=digest)
    put(db.parent / LATEST, dict(version=1, providers=dict(apif=meta)))
    now = datetime.now(UTC)
    q = json.loads((SAMPLE.parent / "t22/quota_cases.json").read_bytes())["paid"]
    q.update(date_utc=now.date().isoformat(), observed_utc=now.isoformat())
    put(db.parent / probe.QUOTA, q)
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
                "season-pages",
                *args,
            ],
        )
        main()
        assert not (work / "data/zucai.db").exists()
        return json.loads(
            (archive / f"state/catalogue/{name}/season-pages/summary.json").read_bytes()
        )

    return SimpleNamespace(db=db, archive=archive, release=release, run=run, root=tmp_path)


def rows(report):
    return {r["league_id"]: r for r in report["leagues"]}


def change(archive, key, update):
    payload = json.loads((archive / key).read_bytes())
    update(payload)
    meta = archive_info(archive)
    meta["files"][key] = put(archive / key, payload)
    put(archive / MANIFEST, meta)


def season(year, start=None, current=True, end=None):
    return dict(year=year, start=start, end=end, current=current)


def catalogue_plan(tmp_path, seasons, *, fetched="2026-12-26T00:20:02.709594Z"):
    doc = json.loads((SAMPLE / "leagues.json").read_bytes())
    for row in doc["response"]:
        if row["league"]["id"] in seasons:
            row["seasons"] = seasons[row["league"]["id"]]
    digest = put(tmp_path / RAW, doc)
    put(tmp_path / META, dict(sha256=digest, fetched_at_utc=fetched))
    pointer = dict(path="state/catalogue/seed/apif.json", raw_sha256=digest)
    put(tmp_path / LATEST, dict(version=1, providers=dict(apif=pointer)))
    return probe.season_plan(tmp_path, {RAW, META, LATEST})


@pytest.mark.parametrize(
    "seasons,expected,reason",
    [
        ([season(2026, "2026-03-20"), season(2027, "2027-04-03")], 2026, None),
        ([season(2026, "2026-12-26"), season(2025, "2025-01-01")], 2026, None),
        ([season(2027, "2027-01-01"), season(2026, "2286-11-20", False, "1970-01-01")], 2026, None),
        ([season(2027, "2027-04-03")], 2027, None),
        ([season(2028, "2028-03-01"), season(2027, "2027-03-01")], 2027, None),
        (
            [season(2026, None, False), season(2027), season(2029), season(2028, None, False)],
            2026,
            None,
        ),
        ([season(2026, "2026-02-30"), season(2025, None, False)], 2025, None),
        ([season(2026, ""), season(2025, None, False)], 2025, None),
        ([season(2025, "2025-01-01"), season(2026, "2026-01-01", False)], 2025, None),
        ([season(2026, "2026-01-01", False)], None, "没有当季"),
        ([season(2027, "2027-01-01"), season(2024, None, False)], 2024, "当季太老"),
    ],
)
def test_season_choice(tmp_path, seasons, expected, reason):
    row = rows(catalogue_plan(tmp_path, {9004: seasons}))[9004]
    assert (row["season"], row["skip_reason"]) == (expected, reason or "未登记")
    assert row["outcome"] == "skipped"


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize(
    "start,other_start,year",
    [
        ("2027-04-03", None, 2026),
        ("2026-12-26", None, 2027),
        (None, "2026-12-26", 2027),
    ],
)
def test_duplicate_year_keeps_flag_and_start_independently(
    tmp_path, reverse, start, other_start, year
):
    pair = [season(2027, start, end="2027-10-30"), season(2027, other_start, False)]
    if reverse:
        pair.reverse()
    result = catalogue_plan(tmp_path, {9004: [season(2026, None, False), *pair]})
    row = rows(result)[9004]
    assert row["season"] == year and row["outcome"] == "skipped"


def test_utc_catalogue_day_and_log_only_count_selected_leagues(tmp_path, caplog, monkeypatch):
    multi = [season(2026, "2026-12-26"), season(2027, "2026-12-27")]
    previous = [season(2025, None, False), season(2026, "2026-12-27")]
    with caplog.at_level(logging.INFO, logger=probe.__name__):
        report = catalogue_plan(
            tmp_path,
            {3: multi, 40: previous, 9001: multi, 9004: multi, 9005: previous},
            fetched="2026-12-27T00:01:00+08:00",
        )
    assert [rows(report)[i]["season"] for i in (9004, 9005)] == [2026, 2025]
    assert "取上一季的 1 个、几季都标当季的 1 个" in caplog.messages
    assert set(report) == {"catalogue", "raw_sha256", "leagues"}

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2030, 1, 1, tzinfo=tz)

    monkeypatch.setattr(probe, "datetime", Later)
    assert probe.season_plan(tmp_path, {RAW, META, LATEST}) == report


@pytest.mark.parametrize(
    "problem", ["missing", "unlisted", "sha256", "missing_time", "bad_time", "naive"]
)
def test_bad_catalogue_meta_stops_before_requests(env, problem):
    if problem in {"missing", "unlisted"}:
        manifest = archive_info(env.archive)
        del manifest["files"][META]
        put(env.archive / MANIFEST, manifest)
        if problem == "missing":
            (env.archive / META).unlink()
    elif problem == "sha256":

        def corrupt(meta):
            old = meta["sha256"]
            meta["sha256"] = ("0" if old[0] != "0" else "1") + old[1:]

        change(env.archive, META, corrupt)
    elif problem == "missing_time":
        change(env.archive, META, lambda m: m.pop("fetched_at_utc"))
    else:
        stamp = "2026-12-26T12:00:00" if problem == "naive" else "invalid"
        change(env.archive, META, lambda m: m.update(fetched_at_utc=stamp))
    with responses.RequestsMock() as http, pytest.raises(ValueError):
        env.run("badmeta")
    assert not http.calls and not env.release.selections
    assert not (env.archive / "state/catalogue/badmeta").exists()


def test_season_pages_and_resume(env):
    old = env.db.read_bytes()
    base = archive_info(env.archive)
    with responses.RequestsMock() as http:
        http.get(FIRST, body=(SAMPLE / "9004.json").read_bytes())
        first = env.run("one", "--max-requests", "1")
        assert first["requests"] == 1 and len(http.calls) == 1
        data = rows(first)
        assert [data[i]["skip_reason"] for i in [3, 40, 9001, 9002, 9003]] == [
            "已登记",
            "已登记",
            "World",
            "没有当季",
            "当季太老",
        ]
        assert data[9005]["outcome"] == "pending"
        assert data[9004]["outcome"] == "complete"
        assert [
            data[9004][k]
            for k in ["http", "results", "fixtures", "finished", "teams", "first_date", "last_date"]
        ] == [200, 4, 4, 3, 5, "2025-02-01", "2025-02-04"]
        http.get(SECOND, body=(SAMPLE / "9005.json").read_bytes())
        second = env.run("two")
        assert rows(second)[9004]["outcome"] == "reused"
        assert rows(second)[9005]["outcome"] == "complete"
        assert env.run("three")["requests"] == 0
        assert [c.request.url for c in http.calls] == [FIRST, SECOND]
    assert env.db.read_bytes() == old
    updated = archive_info(env.archive)
    changed = {k for k, v in updated["files"].items() if base["files"].get(k) != v}
    assert changed == {probe.QUOTA, probe.ASSETS} | {
        f"state/catalogue/{run}/season-pages/{item}.json"
        for run in ("one", "two", "three")
        for item in ("manifest", "summary", "teams")
    }
    with (env.archive / probe.ASSETS).open() as f:
        assets = list(csv.DictReader(f))
    assert [r["run_id"] for r in assets] == ["one", "two"]
    folder = env.archive / "state/catalogue/one/season-pages"
    [entry] = json.loads((folder / "manifest.json").read_bytes())["pages"]
    assert entry["name"] == assets[0]["name"]
    path = env.release.root / assets[0]["tag"] / entry["name"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == assets[0]["sha256"]
    with ZipFile(path) as z:
        assert z.read(entry["member"]) == (SAMPLE / "9004.json").read_bytes()
        assert hashlib.sha256(z.read(entry["member"])).hexdigest() == entry["raw_sha256"]
    index = json.loads((env.archive / "state/catalogue/two/season-pages/teams.json").read_bytes())
    assert index["101"] == [
        dict(league_id=9004, season=2025, matches=4),
        dict(league_id=9005, season=2027, matches=1),
    ]
    restore = env.root / "restore" / "zucai.db"
    restore.parent.mkdir()
    restore_feeds(env.archive, restore)
    for k in changed:
        assert (restore.parent / k).read_bytes() == (env.archive / k).read_bytes()


@pytest.mark.parametrize("remaining", [1000, 1001])
def test_quota_before_each_request(env, remaining):
    change(env.archive, probe.QUOTA, lambda q: q.update(used=7500 - remaining, remaining=remaining))
    with responses.RequestsMock() as http:
        if remaining > 1000:
            http.get(FIRST, body=(SAMPLE / "9004.json").read_bytes())
        report = env.run("cap")
        assert len(http.calls) == remaining - 1000
    assert report["remaining_quota"] == 1000 and report["stopped_reason"] == "quota"


def test_reject_tampered_raw_pointer_before_any_request(env):
    def corrupt(meta):
        p = meta["providers"]["apif"]
        p["raw_sha256"] = ("0" if p["raw_sha256"][0] != "0" else "1") + p["raw_sha256"][1:]

    change(env.archive, LATEST, corrupt)
    with responses.RequestsMock() as http, pytest.raises(ValueError, match="SHA256"):
        env.run("bad")
    assert not http.calls and not env.release.selections


@pytest.mark.parametrize(
    "key,value",
    [
        ("GITHUB_ACTIONS", "false"),
        ("GITHUB_EVENT_NAME", "schedule"),
        ("RUNNER_ENVIRONMENT", "self-hosted"),
        ("GITHUB_REF_NAME", "other"),
        ("ZUCAI_OPERATION", "apis"),
    ],
)
def test_probe_only_on_manual_hosted_main(env, monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with responses.RequestsMock() as http, pytest.raises(ValueError):
        env.run("refuse")
    assert not http.calls and not env.release.selections


@pytest.mark.parametrize("problem", ["http", "paging", "season", "league", "error", "network"])
def test_failed_pages_are_retried_next_run_only(env, problem):
    import requests

    doc = json.loads((SAMPLE / "9004.json").read_bytes())
    if problem == "paging":
        doc["paging"]["total"] = 2
    if problem == "season":
        doc["parameters"]["season"] = "2026"
    if problem == "league":
        doc["response"][0]["league"]["id"] = 9005
    if problem == "error":
        doc["errors"] = {"plan": "not available"}
    with responses.RequestsMock() as http:
        if problem == "network":
            http.get(FIRST, body=requests.ConnectionError("private"))
        else:
            http.get(FIRST, json=doc, status=503 if problem == "http" else 200)
        bad = env.run("failed", "--max-requests", "1")
        assert len(http.calls) == 1 and bad["requests"] == 1
        r = rows(bad)[9004]
        assert r["outcome"] == "failed" and r["reason"] and "private" not in str(r)
        if problem == "error":
            assert r["api_errors"] == doc["errors"]
        if problem == "http":
            assert r["http"] == 503
        http.get(FIRST, body=(SAMPLE / "9004.json").read_bytes())
        good = env.run("retry", "--max-requests", "1")
        assert len(http.calls) == 2 and rows(good)[9004]["outcome"] == "complete"


@pytest.mark.parametrize(
    "extra",
    [
        ["--max-requests", "0"],
        ["--max-requests", "1001"],
        ["--leagues", "3"],
        ["--seasons", "2025"],
        ["--resume"],
        ["--per-scope", "1"],
    ],
)
def test_no_custom_scope_or_budget_escape(env, extra):
    with responses.RequestsMock() as http, pytest.raises(SystemExit):
        env.run("invalid", *extra)
    assert not http.calls and not env.release.selections


@pytest.mark.parametrize("mismatch", ["zip", "member"])
def test_resume_rechecks_hash_before_skipping(env, mismatch):
    with responses.RequestsMock() as http:
        http.get(FIRST, body=(SAMPLE / "9004.json").read_bytes())
        env.run("initial", "--max-requests", "1")
        if mismatch == "zip":
            [old] = env.release.root.rglob("*.zip")
            old.write_bytes(b"invalid")
        else:
            change(
                env.archive,
                "state/catalogue/initial/season-pages/manifest.json",
                lambda doc: doc["pages"][0].update(raw_sha256="a" * 64),
            )
        retry = env.run("again", "--max-requests", "1")
        assert [c.request.url for c in http.calls] == [FIRST, FIRST]
        assert rows(retry)[9004]["outcome"] == "complete"


def test_workflow_validates_options_and_forwards_only_probe_limit(tmp_path):
    import textwrap

    text = (ROOT / ".github/workflows/football-feeds.yml").read_text()
    apis = text.split("  apis:\n", 1)[1].split("  okooo-public-probe:\n", 1)[0]
    steps = apis.split("      - name:")
    check = next(s for s in steps if "Validate dispatch options" in s)
    step = next(s for s in steps if "Probe API-Football permissions" in s)
    validate = textwrap.dedent(check.split("        run: |\n", 1)[1])
    run = textwrap.dedent(step.split("        run: |\n", 1)[1])
    token = next(line for line in step.splitlines() if "GITHUB_TOKEN:" in line)
    assert "'season-pages'" in token and "'people'" in token and "secrets.GITHUB_TOKEN" in token
    limit = next(line for line in step.splitlines() if "SEASON_PAGES_MAX_REQUESTS:" in line)
    assert "fromJSON(inputs.options" in limit and ".max_requests || 300" in limit
    assert "inputs.max_requests" not in step
    for operation, branch, opts, code in [
        ("probe", "main", {}, 0),
        ("probe", "main", {"max_requests": 1}, 0),
        ("probe", "main", {"max_requests": 1000}, 0),
        ("probe", "main", {"max_requests": 1001}, 1),
        ("probe", "main", {"max_requests": True}, 1),
        ("probe", "main", {"max_requests": 0}, 1),
        ("probe", "main", {"slot": "auto"}, 1),
        ("daily", "main", {}, 1),
        ("probe", "dev", {}, 1),
    ]:
        env = dict(
            os.environ,
            DISPATCH_OPTIONS=json.dumps(dict(probe_kind="season-pages", **opts)),
            LEAGUES="",
            SEASONS="",
            ZUCAI_OPERATION=operation,
            GITHUB_REF_NAME=branch,
        )
        result = subprocess.run(["bash", "-eu", "-c", validate], env=env, capture_output=True)
        assert result.returncode == code
    recorder = tmp_path / "python"
    recorder.write_text('#!/bin/bash\nprintf "%s\\n" "$@" > "$CAPTURE_ARGS"\n')
    recorder.chmod(0o755)
    captured = tmp_path / "args"
    for n in ("", "999"):
        env = dict(
            PATH=str(tmp_path) + os.pathsep + os.defpath,
            WORK_DIR=str(tmp_path / ("work" + n)),
            CAPTURE_ARGS=str(captured),
            GITHUB_RUN_ID="offline",
            GITHUB_RUN_ATTEMPT="1",
            PROBE_KIND="season-pages",
            SEASON_PAGES_MAX_REQUESTS=n,
            ZUCAI_OPERATION="probe",
            BACKFILL_MAX_REQUESTS="7000",
        )
        subprocess.run(["bash", "-eu", "-c", run], env=env, check=True, capture_output=True)
        assert captured.read_text().splitlines()[-4:] == [
            "--probe-kind",
            "season-pages",
            "--max-requests",
            n or "300",
        ]


def test_bad_release_does_not_claim_pages_or_lose_quota(env, monkeypatch):
    before = json.loads((env.archive / probe.QUOTA).read_bytes())["used"]
    with responses.RequestsMock() as http:
        http.get(FIRST, body=(SAMPLE / "9004.json").read_bytes())
        with monkeypatch.context() as patch:
            patch.setattr(env.release, "upload", lambda tag, path: {})
            failed = env.run("badasset", "--max-requests", "1")
        assert failed["archive_error"] and rows(failed)[9004]["outcome"] == "failed"
        assert not (env.archive / probe.ASSETS).exists()
        assert json.loads((env.archive / probe.QUOTA).read_bytes())["used"] == before + 1
        assert not json.loads(
            (env.archive / "state/catalogue/badasset/season-pages/teams.json").read_bytes()
        )
        good = env.run("next", "--max-requests", "1")
        assert len(http.calls) == 2 and rows(good)[9004]["outcome"] == "complete"


def test_quota_header_can_stop_batch_and_empty_page_is_reusable(env):
    empty = json.loads((SAMPLE / "9004.json").read_bytes())
    empty.update(results=0, response=[])
    with responses.RequestsMock() as http:
        http.get(
            FIRST,
            json=empty,
            headers={
                "X-RateLimit-Requests-Limit": "7500",
                "X-RateLimit-Requests-Remaining": "1000",
            },
        )
        report = env.run("empty")
        assert len(http.calls) == 1 and report["max_requests"] == 300
        assert report["remaining_quota"] == 1000 and report["stopped_reason"] == "quota"
        again = env.run("repeat")
        assert again["requests"] == 0 and rows(again)[9004]["outcome"] == "reused"
        assert rows(again)[9004]["teams"] == 0 and rows(again)[9004]["first_date"] is None


def test_rollback_on_manifest_write_error(env, monkeypatch):
    before = archive_info(env.archive)
    write = probe._atomic_write

    def reject(path, data):
        if path == env.archive / MANIFEST:
            raise OSError("offline write failure")
        write(path, data)

    monkeypatch.setattr(probe, "_atomic_write", reject)
    with responses.RequestsMock() as http:
        http.get(FIRST, body=(SAMPLE / "9004.json").read_bytes())
        with pytest.raises(OSError, match="offline write failure"):
            env.run("rollback", "--max-requests", "1")
    assert archive_info(env.archive) == before
    assert not (env.archive / probe.ASSETS).exists()
    assert not list((env.archive / "state/catalogue/rollback").rglob("*.json"))


def test_batch_uses_one_zip_and_keeps_only_unchanged_seasons(env):
    with responses.RequestsMock() as http:
        http.get(FIRST, body=(SAMPLE / "9004.json").read_bytes())
        http.get(SECOND, body=(SAMPLE / "9005.json").read_bytes())
        initial = env.run("batch")
        assert initial["requests"] == 2
        assert len(env.release.selections) == 1
        [path] = env.release.root.rglob("*.zip")
        with ZipFile(path) as z:
            assert len(z.namelist()) == 4

        def newer(doc):
            seasons = doc["response"][-2]["seasons"]
            assert seasons[-1]["year"] == 2025
            seasons[-1]["year"] = 2026

        change(env.archive, RAW, newer)
        digest = hashlib.sha256((env.archive / RAW).read_bytes()).hexdigest()
        change(env.archive, LATEST, lambda d: d["providers"]["apif"].update(raw_sha256=digest))
        change(env.archive, META, lambda d: d.update(sha256=digest))
        doc = json.loads((SAMPLE / "9004.json").read_bytes())
        doc["parameters"]["season"] = "2026"
        for fixture in doc["response"]:
            fixture["league"]["season"] = 2026
        http.get(API + "?league=9004&season=2026", json=doc)
        later = env.run("changed")
        assert len(http.calls) == 3 and later["requests"] == 1
        assert rows(later)[9004]["outcome"] == "complete"
        assert rows(later)[9005]["outcome"] == "reused"
        assert len(env.release.downloads) == 1


def test_only_registered_history_routes_and_distinct_years_since_2023(tmp_path, monkeypatch):
    registry = probe.load_registry()
    registry["providers"]["apif"]["9004"] = dict(status="verified", history_only=True)
    monkeypatch.setattr(probe, "load_registry", lambda: registry)
    report = catalogue_plan(
        tmp_path,
        {
            9004: [
                season(2022, current=False),
                season(2023, current=False),
                season(2023, current=False),
                season(2025),
                season(2027, "2027-02-01"),
            ],
            9005: [season(2026, "2026-02-01")],
        },
    )
    assert [
        (r["league_id"], r["season"]) for r in report["leagues"] if r["outcome"] == "pending"
    ] == [(9004, 2023), (9004, 2025), (9004, 2027)]
    assert rows(report)[9005]["skip_reason"] == "未登记"
