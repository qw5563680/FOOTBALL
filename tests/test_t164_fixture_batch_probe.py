"""Offline simulated batch response. Constructed fixtures, not a live API observation."""

import csv
import json
import os
import sqlite3
import subprocess
import textwrap
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode

import pytest
import responses

from zucai import cloud_fixture_batch_probe as probe
from zucai.cloud_feeds import archive_info, export_feeds
from zucai.db import get_engine, init_db, session_scope
from zucai.fixture_batch import batch_parameters, split_block, unpack_batch
from zucai.models import ApifFixtureIndex, Match, Result, Team
from zucai.sources.api_football import API
from zucai.sources.apif_stats import parse_endpoint
from zucai.stats_scope import DETAILS
from zucai.stats_storage import write_audit

ROOT = Path(__file__).parents[1]
CONSTRUCTED = ROOT / "data/fixtures/t164-1/fixture-batch.constructed.json"
CLOCK = datetime(2026, 12, 6, 9, tzinfo=UTC)


def constructed():
    fixture = json.loads(CONSTRUCTED.read_bytes())
    assert fixture["constructed"] is True
    return fixture


@pytest.fixture
def database(tmp_path):
    db = tmp_path / "working" / "feeds.db"
    engine = get_engine(db)
    init_db(engine)
    receipts = []
    with session_scope(engine) as session:
        session.add_all([Team(id=i, name=f"样本球队{i}", aliases=[]) for i in (1, 2)])
        session.flush()
        groups = [
            (1000, 20, 39, "英超", 2026, datetime(2026, 11, 23, 18, tzinfo=UTC)),
            (2000, 20, 79, "德乙", 2026, datetime(2026, 11, 23, 18, tzinfo=UTC)),
            (3000, 18, 79, "德乙", 2024, datetime(2024, 9, 1, 18, tzinfo=UTC)),
            (4000, 2, 115, "瑞典杯", 2024, datetime(2024, 9, 1, 18, tzinfo=UTC)),
            (5000, 2, 79, "德乙", 2026, datetime(2026, 11, 24, 18, tzinfo=UTC)),
        ]
        for first, count, league_id, league, season, kickoff in groups:
            for index in range(count):
                fixture = first + index
                match_id = f"apif:{fixture}"
                status = "PST" if fixture == 5000 else "NS" if fixture == 5001 else "FT"
                member = constructed()["response"][0]
                member["fixture"].update(
                    id=fixture, date=kickoff.isoformat(), status={"short": status}
                )
                member["league"].update(id=league_id, season=season)
                session.add(
                    Match(
                        match_id=match_id,
                        source="apif",
                        league=league,
                        home_team_id=1,
                        away_team_id=2,
                        kickoff_utc=kickoff,
                        status="finished" if status == "FT" else "cancelled",
                    )
                )
                session.flush()
                session.add(
                    ApifFixtureIndex(
                        provider_fixture_id=str(fixture),
                        match_id=match_id,
                        league=league,
                        provider_league_id=league_id,
                        season=season,
                        kickoff_utc=kickoff,
                        home_provider_id=1,
                        away_provider_id=2,
                        home_team_id=1,
                        away_team_id=2,
                        captured_utc=kickoff,
                        raw_sha256="a" * 64,
                        raw_location="constructed.json",
                        parser_version="constructed",
                        evidence={"fixture": member},
                    )
                )
                if status == "FT":
                    session.add(Result(match_id=match_id, home_goals=1, away_goals=0))
                if league_id == 39:
                    for endpoint in DETAILS:
                        receipts.append(
                            dict(
                                provider_fixture_id=str(fixture),
                                endpoint=endpoint,
                                outcome="ingested",
                                detail=dict(valid_keys=["example"]),
                                captured_utc="2026-11-24T00:00:00+00:00",
                                raw_sha256="b" * 64,
                                raw_location=f"stats-{endpoint}_constructed.json",
                            )
                        )
    receipts.append(
        {**receipts[0], "captured_utc": "2026-12-08T00:00:00+00:00", "raw_sha256": "c" * 64}
    )
    engine.dispose()
    write_audit(db.parent / "state/audit/stats_ingest_audit.csv", receipts)
    return db


def test_samples_exactly_three_disjoint_groups_from_small_database(database):
    groups = probe.sample_batch_groups(database, CLOCK)
    assert [len(rows) for rows in groups.values()] == [20, 20, 20]
    assert [{row["league_id"] for row in rows} for rows in groups.values()] == [
        {39},
        {79},
        {79, 115},
    ]
    assert Counter(row["league_id"] for row in groups["historical_missing"]) == {79: 18, 115: 2}
    assert {row["season"] for row in groups["historical_missing"]} == {2024}
    ids = [row["fixture_id"] for rows in groups.values() for row in rows]
    assert len(ids) == len(set(ids)) == 60 and not {"5000", "5001"} & set(ids)


def test_constructed_four_blocks_match_single_parser_and_keep_missing_empty_distinct():
    document = constructed()
    member = document["response"][0]
    assert unpack_batch(document, [1000])[1:] == ({}, [])
    for endpoint in DETAILS:
        outcome, payload, count = split_block(member, 1000, endpoint)
        single = {
            "get": f"fixtures/{endpoint}",
            "parameters": {"fixture": "1000"},
            "errors": [],
            "paging": {"current": 1, "total": 1},
            "results": len(member[endpoint]),
            "response": member[endpoint],
        }
        expected = parse_endpoint(single, endpoint=endpoint, fixture=member, captured_utc=CLOCK)
        assert (
            expected
            and parse_endpoint(payload, endpoint=endpoint, fixture=member, captured_utc=CLOCK)
            == expected
        )
        assert outcome == "ok" and count == len(member[endpoint])
    member.pop("lineups")
    member["events"] = []
    assert split_block(member, 1000, "lineups") == ("missing", None, None)
    assert split_block(member, 1000, "events")[::2] == ("empty", 0)
    assert split_block(member, 1001, "statistics") == ("mismatch", None, None)
    member["fixture"]["id"] = 1001
    assert unpack_batch(document, [1000]) == ({}, {"1000": "返回缺少该比赛编号"}, ["1001"])


@pytest.mark.parametrize("ids", [[], range(1, 22), [1, 1], [True], ["01"]])
def test_invalid_batch_request_bounds(ids):
    with pytest.raises(ValueError):
        batch_parameters(ids)


def test_quota_requires_adjacent_valid_same_day_headers():
    now = CLOCK.date()
    yesterday = now.replace(day=5)
    assert probe.quota_charge((now, 7500, 7014), (now, 7500, 6994)) == 20
    assert probe.quota_charge(None, (now, 7500, 6994)) is None
    assert probe.quota_charge((yesterday, 7500, 7014), (now, 7500, 7010)) is None
    assert probe.quota_charge((now, 7500, 6994), (now, 7500, 7010)) is None
    assert probe._quota_clock({"quota_headers": {}, "quota_headers_valid": True}) is None


def _register_responses(http, groups):
    members = {}
    for fixtures in groups.values():
        for item in fixtures:
            identity = item["identity"]
            member = constructed()["response"][0]
            member["fixture"].update(
                id=int(item["fixture_id"]), date=identity["kickoff_utc"].isoformat()
            )
            member["league"].update(id=item["league_id"], season=item["season"])
            members[item["fixture_id"]] = member
    first, second = [item["fixture_id"] for item in groups[probe.GROUPS[0]][:2]]
    controls = [(key, endpoint) for key in (first, second) for endpoint in DETAILS]
    requests = [
        ("single", controls[0]),
        *(("batch", group) for group in groups),
        *(("single", cell) for cell in controls[1:]),
    ]
    remaining = 7300
    for kind, target in requests:
        doc = constructed()
        if kind == "batch":
            ids = [item["fixture_id"] for item in groups[target]]
            endpoint = "fixtures"
            doc.update(parameters=batch_parameters(ids), response=[members[key] for key in ids])
            remaining -= 7
            if target == probe.GROUPS[1]:
                doc["response"][0] = {**doc["response"][0], "events": []}
        else:
            key, detail = target
            endpoint = f"fixtures/{detail}"
            doc.update(get=endpoint, parameters={"fixture": key}, response=members[key][detail])
            remaining -= 1
        doc["results"] = len(doc["response"])
        headers = {
            "x-ratelimit-requests-limit": "7500",
            "x-ratelimit-requests-remaining": str(remaining),
        }
        http.get(f"{API}/{endpoint}?{urlencode(doc['parameters'])}", json=doc, headers=headers)
    return controls


def test_probe_uses_11_requests_and_preserves_archive(database, monkeypatch, tmp_path):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    monkeypatch.setenv("API_FOOTBALL_KEY", "offline-t164-placeholder")
    monkeypatch.setattr("zucai.sources.base.RateLimiter.wait", lambda self: None)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    groups = probe.sample_batch_groups(database, CLOCK)
    archive = tmp_path / "archive"
    manifest = export_feeds(database, archive, CLOCK.date(), "88-1")
    before = (archive / "state/matches.jsonl").read_bytes()
    target = tmp_path / "probe" / "feeds.db"
    with responses.RequestsMock() as http:
        _register_responses(http, groups)
        report = probe.archive_fixture_batch_probe(archive, target, "89-1", now=CLOCK)
        assert len(http.calls) == 11
    assert report["requests"] == 11
    batch = [row for row in report["probes"] if row["endpoint"] == "fixtures"]
    assert [row["charged"] for row in batch] == [7, 7, 7]
    singles = [row for row in report["probes"] if row["endpoint"] != "fixtures"]
    assert [row["comparisons"]["status"] for row in singles] == ["equal"] * 8
    with (archive / probe.AUDIT).open(encoding="utf-8", newline="") as file:
        audit = list(csv.DictReader(file))
    assert len(audit) == 11 and all(len(row["raw_sha256"]) == 64 for row in audit)
    assert (archive / "state/matches.jsonl").read_bytes() == before
    assert archive_info(archive)["counts"] == manifest["counts"]
    sample = target.parent / report["sample"]
    assert sample.stat().st_size <= 50_000
    cropped = json.loads(sample.read_bytes())
    assert cropped["source_sha256"] == batch[0]["raw_sha256"] and len(cropped["singles"]) == 8
    assert "实际 HTTP 请求 11 次" in (tmp_path / "summary.md").read_text()


def test_probe_needs_actions_and_skips_when_sample_incomplete(database, monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    with pytest.raises(ValueError, match="workflow_dispatch"):
        probe.collect_fixture_batch_probe(database, "89-1", now=CLOCK)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE matches SET status='cancelled' WHERE match_id='apif:1000'")
    with responses.RequestsMock() as http:
        result = probe.collect_fixture_batch_probe(database, "89-1", now=CLOCK)
    assert result["requests"] == len(http.calls) == 0 and result["status"] == "partial"


def test_workflow_routes_only_fixed_fixture_batch_arguments(tmp_path):
    text = (ROOT / ".github/workflows/football-feeds.yml").read_text()
    step = next(
        step for step in text.split("      - name:") if "Probe API-Football permissions" in step
    )
    script = textwrap.dedent(step.split("        run: |\n", 1)[1])
    recorder = tmp_path / "python"
    recorder.write_text('#!/bin/bash\nprintf "%s\\n" "$@" > "$CAPTURE_ARGS"\n')
    recorder.chmod(0o755)
    captured = tmp_path / "args"
    subprocess.run(
        ["bash", "-eu", "-c", script],
        check=True,
        capture_output=True,
        env=dict(
            PATH=str(tmp_path) + os.pathsep + os.defpath,
            WORK_DIR=str(tmp_path / "work"),
            CAPTURE_ARGS=str(captured),
            GITHUB_RUN_ID="89",
            GITHUB_RUN_ATTEMPT="1",
            PROBE_KIND="fixture-batch",
            PROBE_LEAGUES="",
            PROBE_SEASONS="",
            PROBE_PER_SCOPE="1",
        ),
    )
    args = captured.read_text().splitlines()
    assert args == [
        "-m",
        "zucai.cloud_feeds",
        "probe",
        "--archive",
        "../cloud-data",
        "--run-id",
        "89-1",
        "--source",
        "apif",
        "--probe-kind",
        "fixture-batch",
    ]
