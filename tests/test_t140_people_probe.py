"""People probe tests use only a synthetic DB and mocked response.json fixtures."""

import csv
import json
import sqlite3
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import responses

from zucai.db import get_engine, init_db
from zucai.sources.api_football import API
from zucai.stats_client import StatsClient

ROOT = Path(__file__).parents[1]
FIXTURE = json.loads((ROOT / "data/fixtures/t140/people.synthetic.json").read_bytes())
KINDS = (
    "英超",
    "西甲",
    "意甲",
    "德甲",
    "德乙",
    "英甲",
    "日职",
    "中超",
    "欧国联",
    "国际友谊赛",
    "英足总杯",
    "葡萄牙杯",
)
ENDPOINTS = ("coachs", "transfers", "players/squads")
NOW = datetime(2026, 12, 4, 4, tzinfo=UTC)
SECRET = "t140-never-persist-synthetic-key"


@pytest.fixture
def db(tmp_path):
    database = tmp_path / "data/zucai.db"
    engine = get_engine(database)
    try:
        init_db(engine)
    finally:
        engine.dispose()
    with sqlite3.connect(database) as con:
        for pos, kind in enumerate(KINDS, 1):
            home, away = pos, pos + 50
            name = f"Offline Home {pos}" if pos % 2 else f"apif:team:{100 + pos}"
            aliases = [f"apif:{kind}:team:{100 + pos}"] if pos % 2 else []
            con.executemany(
                "INSERT INTO teams (id,name,aliases) VALUES (?,?,?)",
                ((home, name, json.dumps(aliases)), (away, f"Offline Away {pos}", "[]")),
            )
            # The first category proves indexed non-APIF fixture lookup.
            source = "jc" if pos == 1 else "apif"
            con.execute(
                "INSERT INTO matches (match_id,source,league,home_team_id,away_team_id,"
                "kickoff_utc,status) VALUES (?,?,?,?,?,?,?)",
                (
                    f"{source}:{pos}",
                    source,
                    kind,
                    home,
                    away,
                    "2026-11-15T12:00:00.000000Z",
                    "finished",
                ),
            )
            if pos == 1:
                con.execute(
                    "INSERT INTO apif_fixture_index (provider_fixture_id,provider,endpoint,"
                    "match_id,league,provider_league_id,season,kickoff_utc,home_provider_id,"
                    "away_provider_id,home_team_id,away_team_id,captured_utc,availability_basis,"
                    "raw_sha256,raw_location,parser_version,evidence,version)"
                    "VALUES ('900','apif','fixtures','jc:1',?,39,2026,?,101,151,1,51,?,"
                    "'backfilled',?,?,'offline','{}',1)",
                    (
                        kind,
                        "2026-11-15T12:00:00.000000Z",
                        "2026-11-16T12:00:00.000000Z",
                        "a" * 64,
                        "synthetic",
                    ),
                )
        # The most recent cup has a top-flight away-side participant as its home entrant.
        con.execute(
            "INSERT INTO matches (match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) "
            "VALUES ('apif:99','apif','英足总杯',51,61,'2026-11-16T12:00:00.000000Z','finished')"
        )
        con.execute("UPDATE teams SET aliases='[\"apif:英足总杯:team:151\"]' WHERE id=51")
    return database


def test_fixed_sample_uses_archived_ids_and_checks_both_sides_for_cups(db):
    from zucai.cloud_people_probe import sample_teams

    before = db.read_bytes()
    sample = sample_teams(db, NOW)
    assert sample == sample_teams(db, NOW)
    assert [(r.category, r.team_id) for r in sample] == list(
        zip(KINDS, range(101, 113), strict=True)
    )
    assert sample[0].match_id == "jc:1"
    assert sample[10].match_id == "apif:11"
    assert db.read_bytes() == before
    with sqlite3.connect(db) as con:
        con.execute("DELETE FROM matches WHERE match_id='apif:12'")
    assert sample_teams(db, NOW)[-1].team_id is None


@pytest.fixture
def actions(monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    monkeypatch.setenv("API_FOOTBALL_KEY", SECRET)
    monkeypatch.setattr("zucai.stats_client.time.sleep", lambda _: None)


def register_status(http, current):
    doc = deepcopy(FIXTURE["status"])
    doc["response"]["requests"]["current"] = current
    http.get(API + "/status", json=doc, headers=headers(7500 - current))


def headers(remaining):
    return {"x-ratelimit-requests-limit": "7500", "x-ratelimit-requests-remaining": str(remaining)}


def register_people(http, ids, *, current=10):
    for team in ids:
        for i, endpoint in enumerate(ENDPOINTS):
            current += i != 1  # Distinguishable count for the synthetic transfer sample.
            doc = deepcopy(FIXTURE[endpoint])
            serialized = (
                json.dumps(doc, ensure_ascii=False)
                .replace('"101"', f'"{team}"')
                .replace("101", str(team))
            )
            http.get(
                API + f"/{endpoint}?team={team}", body=serialized, headers=headers(7500 - current)
            )
    return current


def read_audit(db):
    path = db.parent / "state/audit/apif_people_probes.csv"
    with path.open(newline="", encoding="utf-8") as stream:
        return path, list(csv.DictReader(stream))


def test_complete_probe_two_statuses_first_pages_counts_and_audit_prefix(db, actions, caplog):
    from zucai.cloud_people_probe import collect_people_probe

    before = db.read_bytes()
    with responses.RequestsMock() as http:
        register_status(http, 10)
        end = register_people(http, range(101, 113))
        register_status(http, end + 1)
        report = collect_people_probe(db, "synthetic-1", now=NOW)
        assert len(http.calls) == 38
        assert all("page=" not in call.request.url for call in http.calls)
    assert report["status"] == "complete"
    assert report["billing"]["coachs"]["counted"] == 12
    assert report["billing"]["transfers"]["counted"] == 0
    assert report["billing"]["players/squads"]["counted"] == 12
    path, rows = read_audit(db)
    assert len(rows) == 38 and all(row["raw_sha256"] for row in rows)
    coach, transfers, roster = rows[1:4]
    assert json.loads(coach["paging"]) == {"current": 1, "total": 3}
    assert "[].career[].end" in json.loads(coach["null_fields"])
    assert json.loads(coach["details"])["ongoing_career_rows"] == 1
    assert json.loads(coach["details"])["latest_tenures"][0]["start"] == "2026-02-01"
    assert json.loads(transfers["details"])["types"] == {"Free": 1, "Loan": 2}
    assert json.loads(transfers["details"])["earliest_date"] == "2024-02-01"
    assert json.loads(transfers["details"])["missing_out_team"] == 1
    assert json.loads(roster["details"])["missing_player_ids"] == 1
    assert (
        json.loads(roster["details"])["has_number"]
        and json.loads(roster["details"])["has_position"]
    )
    prefix = path.read_bytes()
    with sqlite3.connect(db) as con:
        con.execute("DELETE FROM matches WHERE match_id='apif:12'")
    with responses.RequestsMock() as http:
        register_status(http, 50)
        end = register_people(http, range(101, 112), current=50)
        register_status(http, end)
        result = collect_people_probe(db, "synthetic-2", now=NOW)
        assert len(http.calls) == 35
    assert result["status"] == "partial"
    assert any(
        row["outcome"] == "skipped" and row["category"] == "葡萄牙杯" for row in result["probes"]
    )
    assert path.read_bytes().startswith(prefix)
    assert SECRET.encode() not in path.read_bytes()
    assert SECRET not in caplog.text
    assert before != db.read_bytes()  # Only the explicit fixture edit above changes the DB.


@pytest.mark.parametrize("failure", ["429", "quota", "non-json", "unsafe"])
def test_stops_immediately_and_audits_failed_attempt(db, actions, failure):
    from zucai.cloud_people_probe import collect_people_probe

    old = db.read_bytes()
    with responses.RequestsMock() as http:
        register_status(http, 7490 if failure == "quota" else 10)
        if failure in ("429", "non-json", "unsafe"):
            response = "<html>not JSON</html>"
            if failure == "429":
                response = json.dumps({**FIXTURE["coachs"], "errors": {"rate": "Synthetic limit"}})
            elif failure == "unsafe":
                response = json.dumps({"secret": SECRET})
            http.get(
                API + "/coachs?team=101", body=response, status=429 if failure == "429" else 200
            )
        report = collect_people_probe(db, f"stop-{failure}", now=NOW)
        assert len(http.calls) == (1 if failure == "quota" else 2)
    assert report["status"] == "partial" and report["stopped_reason"]
    path, rows = read_audit(db)
    assert len(rows) == 2
    row = rows[-1]
    assert row["endpoint"] == "coachs" and row["outcome"] == "error"
    assert bool(row["raw_sha256"]) == (failure == "429")
    assert row["http"] == {"429": "429", "non-json": "200", "unsafe": "200", "quota": ""}[failure]
    assert SECRET.encode() not in path.read_bytes()
    assert db.read_bytes() == old


def test_stats_client_allows_people_only_in_manual_probe(actions, tmp_path):
    client = StatsClient(quota_path=tmp_path / "quota.json")
    client._request = Mock()
    for endpoint in ENDPOINTS:
        with pytest.raises(ValueError):
            client.fetch(endpoint, league_id=39, season=2026)
        with pytest.raises(ValueError):
            client.fetch_people(endpoint, team_id=101)
    client._request.assert_not_called()
    probe = StatsClient(people_probe=True, quota_path=tmp_path / "quota.json")
    probe._request = Mock()
    for endpoint in ENDPOINTS:
        probe.fetch_people(endpoint, team_id=101)
        assert probe._request.call_args.args[0] == API + f"/{endpoint}?team=101"
    with pytest.raises(ValueError):
        probe.fetch_people("players", team_id=101)


def test_duplicate_team_across_categories_uses_one_endpoint_observation(db, actions):
    from zucai.cloud_people_probe import collect_people_probe

    with sqlite3.connect(db) as con:
        con.execute("UPDATE matches SET home_team_id=10 WHERE match_id='apif:9'")
    with responses.RequestsMock() as http:
        register_status(http, 10)
        end = register_people(http, [i for i in range(101, 113) if i != 109])
        register_status(http, end)
        report = collect_people_probe(db, "same-national-side", now=NOW)
        assert len(http.calls) == 35
    shared = [row for row in report["probes"] if row["category"] == "欧国联、国际友谊赛"]
    assert len(shared) == 3
    assert {row["match_id"] for row in shared} == {"apif:9,apif:10"}


@pytest.mark.parametrize("failure", [None, "selection", "rejected"])
def test_manual_cli_publishes_only_audit_quota_and_checked_release_receipt(
    db, actions, monkeypatch, failure
):
    import sys
    from hashlib import sha256
    from io import BytesIO
    from zipfile import ZipFile

    from zucai.cloud_feeds import archive_info, export_feeds, main, restore_feeds
    from zucai.cloud_people_probe import ASSET_FILE, AUDIT_FILE, QUOTA_FILE
    from zucai.stats_release import ReleaseRejectedError, descriptor

    with sqlite3.connect(db) as con:
        con.execute("DELETE FROM apif_fixture_index")  # Other test exercises the index witness.
        con.execute(
            "INSERT INTO results (match_id,home_goals,away_goals,available_utc,available_source) "
            "SELECT match_id,1,0,'2026-11-18T12:00:00.000000Z','captured' FROM matches"
        )
    archive = db.parents[1] / "archive"
    first = export_feeds(db, archive, NOW.date(), "seed")
    maintained = {key: (archive / key).read_bytes() for key in first["files"]}
    work = db.parents[1] / "probe"
    work.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cloud_feeds",
            "probe",
            "--probe-kind",
            "people",
            "--archive",
            str(archive),
            "--run-id",
            "manual-offline",
        ],
    )
    uploads = {}
    upload_tags = []
    release = Mock()

    def select(base):
        assert not http.calls
        if failure == "selection":
            raise RuntimeError("offline inventory failure")
        tag = base + "-2"
        return SimpleNamespace(tag=tag, usage=lambda: {"tag": tag, "used": len(uploads)})

    release.select_monthly_release.side_effect = select
    summary = work / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    def upload(tag, path):
        upload_tags.append(tag)
        if failure == "rejected" and path.name.startswith("SHA256SUMS"):
            raise ReleaseRejectedError(422, "offline rejection")
        uploads[path.name] = path.read_bytes()
        return descriptor(tag, path)

    release.upload.side_effect = upload
    monkeypatch.setattr("zucai.cloud_people_probe.ReleaseStore", lambda: release)
    with responses.RequestsMock() as http:
        if failure != "selection":
            register_status(http, 10)
            end = register_people(http, range(102, 113))
            register_status(http, end + 1)
        main()
        assert len(http.calls) == (0 if failure == "selection" else 35)
    release.select_monthly_release.assert_called_once()
    assert release.session.close.called
    updated = archive_info(archive)
    if failure == "selection":
        assert updated == first
        assert all((archive / key).read_bytes() == value for key, value in maintained.items())
        assert not upload_tags
        assert "RuntimeError" in summary.read_text()
        assert "offline inventory failure" not in summary.read_text()
        assert "原件保存在运行附件" not in summary.read_text()
        return
    (base_tag,), _ = release.select_monthly_release.call_args
    tag = base_tag + "-2"
    assert upload_tags == [tag, tag]
    assert f"`{tag}` 已用 {len(uploads)} / 1000" in summary.read_text()
    if failure == "rejected":
        assert updated == first
        assert all((archive / key).read_bytes() == value for key, value in maintained.items())
        assert not (archive / ASSET_FILE).exists()
        assert (work / "data" / AUDIT_FILE).is_file()
        assert (work / "data" / QUOTA_FILE).is_file()
        assert "release_rejected" in summary.read_text()
        assert "原件保存在运行附件" in summary.read_text()
        return
    assert set(updated["files"]) - set(maintained) == {AUDIT_FILE, ASSET_FILE, QUOTA_FILE}
    assert {k: v for k, v in updated.items() if k != "files"} == {
        k: v for k, v in first.items() if k != "files"
    }
    assert all((archive / key).read_bytes() == value for key, value in maintained.items())
    assert not (archive / "raw").exists()
    with (archive / ASSET_FILE).open(newline="", encoding="utf-8") as stream:
        (asset,) = csv.DictReader(stream)
    assert asset["tag"] == tag
    assert asset["sha256"] == sha256(uploads[asset["name"]]).hexdigest()
    assert asset["checksums_sha256"] == sha256(uploads[asset["checksums_name"]]).hexdigest()
    with (archive / AUDIT_FILE).open(newline="", encoding="utf-8") as stream:
        originals = {
            row["raw_path"]: row["raw_sha256"] for row in csv.DictReader(stream) if row["raw_path"]
        }
    with ZipFile(BytesIO(uploads[asset["name"]])) as contents:
        assert set(contents.namelist()) == {
            *originals,
            *(name + ".meta.json" for name in originals),
        }
        for key, expected_sha in originals.items():
            assert sha256(contents.read(key)).hexdigest() == expected_sha
            assert SECRET.encode() not in contents.read(key)
            assert SECRET.encode() not in contents.read(key + ".meta.json")
    restored = db.parents[1] / "new/data/feeds.db"
    restore_feeds(archive, restored)
    assert (restored.parent / AUDIT_FILE).read_bytes() == (archive / AUDIT_FILE).read_bytes()
    assert (restored.parent / ASSET_FILE).read_bytes() == (archive / ASSET_FILE).read_bytes()
    next_work = work.with_name("again")
    next_work.mkdir()
    monkeypatch.chdir(next_work)
    with responses.RequestsMock() as http, pytest.raises(ValueError, match="已有审计"):
        main()
    assert len(http.calls) == 0


def test_workflow_probe_passes_fixed_argv_and_checks_dispatch_scope(tmp_path):
    import os
    import subprocess
    import textwrap

    workflow = (ROOT / ".github/workflows/football-feeds.yml").read_text()
    job = workflow.split("  apis:\n", 1)[1].split("  okooo-public-probe:\n", 1)[0]
    step = next(
        step for step in job.split("      - name:") if "Probe API-Football permissions" in step
    )
    shell = textwrap.dedent(step.split("        run: |\n", 1)[1])
    validator = next(
        step for step in job.split("      - name:") if "Validate dispatch options" in step
    )
    validate = textwrap.dedent(validator.split("        run: |\n", 1)[1])
    for operation, options, code in (
        ("probe", '{"probe_kind":"people"}', 0),
        ("daily", '{"probe_kind":"people"}', 1),
        ("probe", '{"probe_kind":"people","per_scope":2}', 1),
    ):
        env = dict(
            os.environ, DISPATCH_OPTIONS=options, ZUCAI_OPERATION=operation, LEAGUES="", SEASONS=""
        )
        outcome = subprocess.run(["bash", "-eu", "-c", validate], env=env, capture_output=True)
        assert outcome.returncode == code
    fake = tmp_path / "python"
    fake.write_text('#!/bin/bash\nprintf "%s\\n" "$@" > "$CAPTURE_ARGS"\n')
    fake.chmod(0o755)
    capture = tmp_path / "argv"
    env = dict(
        PATH=str(tmp_path) + os.pathsep + os.defpath,
        WORK_DIR=str(tmp_path / "work"),
        CAPTURE_ARGS=str(capture),
        GITHUB_RUN_ID="local",
        GITHUB_RUN_ATTEMPT="1",
        ZUCAI_OPERATION="probe",
        PROBE_KIND="people",
        PROBE_LEAGUES="",
        PROBE_SEASONS="",
        PROBE_PER_SCOPE="1",
    )
    subprocess.run(["bash", "-eu", "-c", shell], env=env, check=True, capture_output=True)
    assert capture.read_text().splitlines() == [
        "-m",
        "zucai.cloud_feeds",
        "probe",
        "--archive",
        "../cloud-data",
        "--run-id",
        "local-1",
        "--source",
        "apif",
        "--probe-kind",
        "people",
    ]
