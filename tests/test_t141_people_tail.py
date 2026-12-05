"""The actual post-digest entry uses fixture priority, existing stops and frozen raw pages."""

import json
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
import responses

from test_stats_batch import NOW, register
from test_stats_batch import batch as batch
from zucai import cloud_stats, stats_people_queue
from zucai.cloud_feeds import archive_info
from zucai.db import get_engine, session_scope
from zucai.models import Match, Team
from zucai.sources.api_football import API
from zucai.stats_batch import collect_batch
from zucai.stats_people_queue import AUDIT, TeamScope, people_teams
from zucai.stats_people_rows import PEOPLE_MANIFEST, restore_people_rows
from zucai.stats_schedule import plan
from zucai.stats_storage import read_audit
from zucai.stats_tail import TailBudget


@pytest.fixture
def two_teams(monkeypatch):
    monkeypatch.setattr(
        stats_people_queue,
        "people_teams",
        lambda *_: ([TeamScope(47, False, NOW, True), TeamScope(772, True, NOW, False)], {}),
    )


def tail(batch, run_id, *, clock=NOW, budget=None, limit=7000, enabled=True):
    database, archive, release, source = batch
    source.clock[0] = clock
    return collect_batch(
        database,
        archive,
        plan("2", "2024", "statistics", clock),
        release=release,
        client_factory=source,
        run_id=run_id,
        now=clock,
        daily=True,
        phase="tail",
        tail_budget=budget or TailBudget(clock, lambda: False),
        max_requests=limit,
        include_people=enabled,
    )


def people_response(endpoint, team, *, page=1, total=1):
    parameters = {"team": str(team)}
    if page > 1:
        parameters["page"] = str(page)
    return {
        "get": endpoint,
        "parameters": parameters,
        "errors": [],
        "results": 0,
        "paging": {"current": page, "total": total},
        "response": [],
    }


def register_people(http, teams, endpoints=("coachs", "transfers", "players/squads")):
    for team in teams:
        for endpoint in endpoints:
            http.get(API + "/" + endpoint + f"?team={team}", json=people_response(endpoint, team))


def calls(http):
    return [
        (
            urlparse(call.request.url).path.removeprefix("/"),
            parse_qs(urlparse(call.request.url).query),
        )
        for call in http.calls
    ]


def test_waits_for_due_fixture_then_refreshes_and_preserves_model_shards(batch, two_teams):
    database, archive, release, _ = batch
    with responses.RequestsMock() as http:
        register(http, 103)
        cut = tail(batch, "fixture-only", limit=1)
        assert cut["tail_stop"] == "quota" and cut["requests"] == 1
        assert set(endpoint for endpoint, _ in calls(http)) == {"fixtures/statistics"}
    with responses.RequestsMock() as http:
        register(http, 102)
        register_people(http, (47, 772))
        result = tail(batch, "teams", clock=NOW + timedelta(seconds=1))
        assert result["people"]["empty"] == 6
        assert calls(http) == [("fixtures/statistics", {"fixture": ["102"]})] + [
            (endpoint, {"team": [str(team)]})
            for team in (47, 772)
            for endpoint in ("coachs", "transfers", "players/squads")
        ]
    receipts = [r for r in read_audit(archive / AUDIT) if r["endpoint"] == "transfers"]
    assert len(receipts) == 2 and all(r["outcome"] == "empty" for r in receipts)
    assert all(r["raw_sha256"] and r["raw_location"].startswith("release:") for r in receipts)
    assert PEOPLE_MANIFEST in archive_info(archive)["files"]
    stats_path = archive / "state/stats_rows_manifest.json"
    before = stats_path.read_bytes()
    with responses.RequestsMock() as http:
        early = tail(batch, "too-early", clock=NOW + timedelta(days=6))
        assert early["requests"] == len(http.calls) == 0
    with responses.RequestsMock() as http:
        register_people(http, (47,))
        register_people(http, (772,), ("coachs", "players/squads"))
        fresh = tail(batch, "due", clock=NOW + timedelta(days=7, seconds=2))
        assert fresh["people"]["empty"] == len(http.calls) == 5
    assert stats_path.read_bytes() == before
    assert not any(restore_people_rows(database, archive, release=release).values())


@pytest.mark.parametrize(
    "reason", ["next_daily", "elapsed", "reserve", "queued", "queue_unavailable"]
)
def test_people_obey_each_tail_stop_before_request(batch, two_teams, reason):
    database, _, _, _ = batch
    with responses.RequestsMock() as http:
        for fixture in (102, 103):
            register(http, fixture)
        assert tail(batch, "prepare", enabled=False)["requests"] == 2
    start = clock = NOW
    if reason == "next_daily":
        start = NOW.replace(hour=5, minute=0)
        clock = NOW.replace(hour=7, minute=20, second=0)
    elif reason == "elapsed":
        start = NOW.replace(hour=10, minute=0)
        clock = start + timedelta(minutes=240)
    elif reason == "reserve":
        quota = database.parent / "state/api_football_quota.json"
        quota.write_text(json.dumps(dict(json.loads(quota.read_bytes()), remaining=999)))

    def waiting():
        if reason == "queue_unavailable":
            raise ValueError("offline queue response")
        return reason == "queued"

    with responses.RequestsMock() as http:
        result = tail(batch, reason, clock=clock, budget=TailBudget(start, waiting))
        assert result["tail_stop"] == reason and result["requests"] == len(http.calls) == 0


def test_paginated_team_request_is_capped_and_audited(batch, two_teams):
    database, archive, _, _ = batch
    with responses.RequestsMock() as http:
        for fixture in (102, 103):
            register(http, fixture)
        tail(batch, "prior", enabled=False)
    with responses.RequestsMock() as http:
        for page in range(1, 6):
            suffix = "" if page == 1 else f"&page={page}"
            http.get(
                API + f"/coachs?team=47{suffix}",
                json=people_response("coachs", 47, page=page, total=6),
            )
        stopped = tail(batch, "capped", clock=NOW + timedelta(minutes=1), limit=5)
        assert len(http.calls) == 5 and stopped["tail_stop"] == "quota"
    rows = [row for row in read_audit(database.parent / AUDIT) if row["endpoint"] == "coachs"]
    terminal = next(row for row in rows if row["outcome"] == "partial")
    assert "共 6 页，本次上限 5 页" == terminal["reason"]
    assert len({row["raw_location"] for row in rows}) == 5
    assert PEOPLE_MANIFEST in archive_info(archive)["files"]


def test_all_api_teams_include_unbound_and_prioritize_seven_day_games(batch):
    database, _, _, _ = batch
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            teams = [Team(name=f"apif:team:{value}") for value in (51, 52, 53)]
            session.add_all(teams)
            session.flush()
            for n, day, side, status in ((1, 5, 0, "scheduled"), (2, -1, 1, "finished")):
                session.add(
                    Match(
                        match_id=f"apif:478451{n}",
                        league="国际友谊赛",
                        source="apif",
                        home_team_id=teams[side].id,
                        away_team_id=teams[2].id,
                        kickoff_utc=(NOW + timedelta(days=day)).isoformat(),
                        status=status,
                    )
                )
            session.flush()
            scope, bindings = people_teams(session, NOW, aliases={})
            rows = {row.provider_id: row for row in scope}
            assert rows[51].upcoming and rows[53].upcoming and not rows[52].upcoming
            assert all(rows[key].national for key in (51, 52, 53))
            assert not set(bindings) & {51, 52, 53}
            assert [row.provider_id for row in scope].index(51) < [
                row.provider_id for row in scope
            ].index(52)
    finally:
        engine.dispose()


@pytest.mark.parametrize("command,event", [("daily", "schedule"), ("tail", "workflow_run")])
def test_normal_entry_only_enables_people_in_tail(batch, monkeypatch, command, event):
    database, archive, release, _ = batch
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", event)
    monkeypatch.setenv("GITHUB_RUN_ID", "123")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(cloud_stats, "actions_client", lambda: object())
    monkeypatch.setattr(cloud_stats, "ReleaseStore", lambda: release)
    # The archive is already restored. Routing uses a local dependency.
    monkeypatch.setattr(
        release, "session", type("Offline", (), {"close": lambda self: None})(), raising=False
    )
    received = {}

    def fake_collect(*args, **kwargs):
        received.update(kwargs)
        return {"requests": 0, "status": "complete", "inserted": 0}

    monkeypatch.setattr(cloud_stats, "collect_batch", fake_collect)
    assert (
        cloud_stats.main(
            [command, "--archive", str(archive), "--db", str(database), "--run-id", "123"]
        )
        == 0
    )
    assert received["include_people"] is (command == "tail")


def test_missing_team_shards_do_not_stop_fixture_ingestion(batch, two_teams, monkeypatch):
    database, archive, _, _ = batch
    from zucai import stats_batch

    with responses.RequestsMock() as http:
        register(http, 103)
        tail(batch, "fixture-first", limit=1)
    with responses.RequestsMock() as http:
        register(http, 102)
        register_people(http, (47, 772))
        tail(batch, "people-once", clock=NOW + timedelta(seconds=1))
    descriptor = (archive / PEOPLE_MANIFEST).read_bytes()

    def missing(*_, **__):
        raise ValueError("local fixture: missing people shard")

    monkeypatch.setattr(stats_batch, "restore_people_rows", missing)
    # Reopen one verified fixture observation, as if its latest retry were due.
    path = database.parent / "state/stats_backfill_cursor.json"
    cursor = json.loads(path.read_bytes())
    for record in cursor["records"].values():
        if record["unit"]["fixture_id"] == "102":
            record["outcome"] = "pending"
    path.write_text(json.dumps(cursor), encoding="utf-8")
    with responses.RequestsMock() as http:
        register(http, 102)
        result = tail(batch, "people-partial", clock=NOW + timedelta(days=8))
        assert result["people_stop"] == "restore_rows" and not result.get("archive_failed")
        assert calls(http) == [("fixtures/statistics", {"fixture": ["102"]})]
    assert (archive / PEOPLE_MANIFEST).read_bytes() == descriptor
    assert "RESTORE_ROWS_FAILED" in result["reason_codes"]
