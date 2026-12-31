"""Offline tail stops at a request boundary and resumes the durable cursor."""

import json
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
import responses

from test_stats_batch import NOW, register
from test_stats_batch import batch as batch_fixture
from zucai.cloud_feeds import archive_info, export_feeds
from zucai.db import get_engine, session_scope
from zucai.models import ApifFixtureIndex, Match, Result
from zucai.stats_batch import collect_batch
from zucai.stats_cursor import load_cursor
from zucai.stats_schedule import plan
from zucai.stats_tail import TailBudget

batch = batch_fixture


def _tail(batch, run_id, now, budget):
    database, archive, release, client = batch
    client.clock[0] = now
    return collect_batch(
        database,
        archive,
        plan("2", "2024", "statistics", now),
        release=release,
        run_id=run_id,
        now=now,
        daily=True,
        phase="tail",
        tail_budget=budget,
        client_factory=client,
    )


def _ids(http):
    return [parse_qs(urlparse(call.request.url).query)["fixture"][0] for call in http.calls]


@pytest.mark.parametrize("expected", ["next_daily", "elapsed", "reserve"])
def test_tail_stops_before_request_and_resumes_next_time(batch, expected):
    database, archive, _, _ = batch
    quota = database.parent / "state/api_football_quota.json"
    original_quota = quota.read_bytes()
    if expected == "next_daily":
        started, stopped = NOW.replace(hour=5, minute=0), NOW.replace(hour=7, minute=20, second=0)
    elif expected == "elapsed":
        started = NOW.replace(hour=10, minute=0)
        stopped = started + timedelta(minutes=240)
    else:
        started = stopped = NOW
        quota.write_text(json.dumps(dict(json.loads(original_quota), remaining=999)))
    with responses.RequestsMock() as http:
        report = _tail(batch, "stop", stopped, TailBudget(started, lambda: False))
        assert report.get("tail_stop") == expected, report
        assert report["requests"] == len(http.calls) == 0
    stopped_meta = archive_info(archive)
    assert stopped_meta["collection"]["jc"] == {"status": "complete"}
    assert stopped_meta["collection"]["stats_tail"]["tail_stop"] == expected
    assert "state/stats_backfill_cursor/meta.json" in stopped_meta["files"]
    quota.write_bytes(original_quota)
    with responses.RequestsMock() as http:
        for fixture in (102, 103):
            register(http, fixture)
        report = _tail(batch, "resume", NOW, TailBudget(NOW, lambda: False))
        assert report["requests"] == 2 and set(_ids(http)) == {"102", "103"}, report
    resumed_meta = archive_info(archive)
    assert "state/audit/stats_ingest_audit/000001.csv" in resumed_meta["files"]
    assert resumed_meta["technical_data"]["counts"]["match_stats"] == 72


def test_tail_leaves_quota_drop_rechecks_to_daily_collection(batch):
    quota = batch[0].parent / "state/api_football_quota.json"
    state = json.loads(quota.read_bytes())
    state.update(used=6100, limit_day=5000, remaining=1500, limit_source="header")
    state["quota_drop_recheck"] = {
        "date_utc": NOW.date().isoformat(),
        "active": True,
        "incident": {
            "detected_utc": NOW.isoformat(),
            "previous_limit_day": 7500,
            "header_limit_day": 5000,
            "header_remaining": 1500,
            "local_used": 6100,
            "header_sha256": None,
        },
        "events": [],
    }
    quota.write_text(json.dumps(state))
    with responses.RequestsMock() as http:
        report = _tail(batch, "dropped-quota", NOW, TailBudget(NOW, lambda: False))
        assert report["tail_stop"] == "quota"
        assert report["requests"] == len(http.calls) == 0
    saved = json.loads(quota.read_bytes())
    assert saved["used"] == 6100
    assert saved["quota_drop_recheck"]["events"] == []


def _many_indexed_fixtures(batch):
    database, archive, _, _ = batch
    engine = get_engine(database)
    with session_scope(engine) as session:
        original = session.get(ApifFixtureIndex, "102")
        template = session.get(Match, original.match_id)
        for ident in range(1000, 1050):
            key = f"fd:t139-tail-{ident}"
            row = Match(
                match_id=key,
                source="fd",
                league=template.league,
                home_team_id=template.home_team_id,
                away_team_id=template.away_team_id,
                kickoff_utc=template.kickoff_utc,
                status="finished",
            )
            session.add(row)
            session.flush()
            values = {
                column.name: getattr(original, column.name) for column in original.__table__.columns
            }
            context = deepcopy(original.evidence)
            context["fixture"]["fixture"]["id"] = ident
            session.add(
                ApifFixtureIndex(
                    **dict(values, provider_fixture_id=str(ident), match_id=key, evidence=context)
                )
            )
            session.add(Result(match_id=key, home_goals=1, away_goals=0))
    engine.dispose()
    export_feeds(
        database, archive, NOW.date(), "seed-tail-many", collection={"jc": {"status": "complete"}}
    )


def test_tail_yields_on_fiftieth_request_and_archives_before_resuming(batch, without_halves):
    _many_indexed_fixtures(batch)
    checks = iter((False, True))
    all_fixtures = {102, 103, *range(1000, 1050)}
    with responses.RequestsMock(assert_all_requests_are_fired=False) as http:
        for fixture in all_fixtures:
            register(http, fixture)
        first = _tail(batch, "fifty", NOW, TailBudget(NOW, lambda: next(checks)))
        fetched = set(_ids(http))
        assert first.get("tail_stop") == "queued" and first["requests"] == len(fetched) == 50, first
    meta = archive_info(batch[1])
    assert meta["technical_data"]["counts"]["match_stats"] == 50 * 36
    cursor = load_cursor(batch[1] / "state/stats_backfill_cursor.json")
    assert sum(row["outcome"] == "ok" for row in cursor["records"].values()) == 50
    assert any(Path(name).name == "stats-raw-fifty.zip" for name in batch[2].uploads)
    with responses.RequestsMock() as http:
        remaining = all_fixtures - {int(key) for key in fetched}
        for fixture in remaining:
            register(http, fixture)
        second = _tail(batch, "after-fifty", NOW, TailBudget(NOW, lambda: False))
        assert second["requests"] == len(remaining) == 2 and set(map(int, _ids(http))) == remaining
    assert archive_info(batch[1])["technical_data"]["counts"]["match_stats"] == 52 * 36
