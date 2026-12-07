"""T107 real collector/parser/cursor/archive with offline HTTP samples only."""

import copy
import json
from datetime import timedelta

import pytest
import responses
from sqlalchemy import delete, select

from test_stats_batch import DATA, FIX, NOW, register, response
from test_stats_batch import batch as batch
from zucai.cloud_feeds import export_feeds
from zucai.db import get_engine, session_scope
from zucai.models import ApifFixtureIndex, Match
from zucai.sources import api_football
from zucai.sources.base import RawStore
from zucai.stats_batch import collect_batch
from zucai.stats_cursor import load_cursor, save_cursor
from zucai.stats_schedule import empty_cursor, plan, record, unit


def only_one_fixture(batch, *, english=False):
    database, archive, _, _ = batch
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.execute(
            delete(ApifFixtureIndex).where(ApifFixtureIndex.provider_fixture_id == "102")
        )
        if english:
            for game in session.scalars(select(Match)):
                game.league = "英超"
            index = session.get(ApifFixtureIndex, "103")
            index.league, index.provider_league_id = "英超", 39
            fixture = index.evidence["fixture"]
            index.evidence = {"fixture": {**fixture, "league": {"id": 39, "season": 2024}}}
    engine.dispose()
    export_feeds(database, archive, NOW.date(), "daily-seed")


def collect(batch, run_id, now, *, league="2", maximum=300):
    database, archive, release, client = batch
    client.clock[0] = now
    return collect_batch(
        database,
        archive,
        plan(league, "2024", "statistics", now),
        release=release,
        run_id=run_id,
        now=now,
        daily=True,
        client_factory=client,
        max_requests=maximum,
    )


def test_daily_empty_remains_retryable_after_four_attempts_and_capture_is_real(batch):
    only_one_fixture(batch)
    for attempt in range(4):
        now = NOW + timedelta(hours=attempt)
        with responses.RequestsMock() as http:
            register(http, 103, empty=True)
            result = collect(batch, f"daily-{attempt}", now)
        assert result["requests"] == 1
        assert result["status"] == "partial"
        assert "RESPONSE_EMPTY" in result["reason_codes"]
    now = NOW + timedelta(hours=4)
    with responses.RequestsMock() as http:
        register(http, 103)
        final = collect(batch, "daily-complete", now)
    assert final["requests"] == 1 and final["status"] == "complete"
    cursor = load_cursor(batch[0].parent / "state/stats_backfill_cursor.json")
    row = next(iter(cursor["records"].values()))
    assert row["attempts"] == 5 and row["outcome"] == "ok"
    assert row["last_attempt_utc"] == now.isoformat()
    with responses.RequestsMock() as http:
        assert collect(batch, "daily-repeat", now + timedelta(hours=1))["requests"] == 0


def test_daily_budget_leaves_missed_old_link_for_next_batch(batch):
    with responses.RequestsMock() as http:
        register(http, 103)
        first = collect(batch, "daily-budget", NOW, maximum=1)
    assert first["requests"] == 1 and first["status"] == "partial"
    assert "REQUEST_LIMIT_REACHED" in first["reason_codes"]
    with responses.RequestsMock() as http:
        register(http, 102)
        second = collect(batch, "daily-resume", NOW + timedelta(hours=1), maximum=1)
    assert second["requests"] == 1 and second["status"] == "complete"


def test_old_fd_backfill_error_cannot_make_successful_apif_daily_step_partial(batch):
    cursor = empty_cursor()
    old = unit("fd", "E0", 2024, league="英超")
    record(cursor, old, "error", NOW - timedelta(days=7), requested=True, reason="old failure")
    (batch[0].parent / "state/stats_backfill_cursor.json").write_text(json.dumps(cursor))
    with responses.RequestsMock() as http:
        register(http, 102)
        register(http, 103)
        report = collect(batch, "unrelated-past-error", NOW)
    assert report["requests"] == 2 and report["status"] == "complete"
    assert not report.get("reason_codes")


@pytest.mark.parametrize("index_state", ["unlinked", "not_finished"])
def test_next_daily_batch_observes_real_ft_context_before_collecting_statistics(
    batch, tmp_path, monkeypatch, index_state
):
    only_one_fixture(batch)
    database, archive, _, _ = batch
    config = tmp_path / "config/team_aliases"
    config.mkdir(parents=True)
    (config / "api_football.json").write_bytes((FIX / "t31/aliases.json").read_bytes())
    monkeypatch.setattr("zucai.stats_context.CONFIG_ROOT", config.parent)
    engine = get_engine(database)
    with session_scope(engine) as session:
        index = session.get(ApifFixtureIndex, "103")
        if index_state == "unlinked":
            session.delete(index)
        else:
            fixture = copy.deepcopy(index.evidence["fixture"])
            fixture["fixture"]["status"]["short"] = "NS"
            index.evidence = {"fixture": fixture}
    engine.dispose()
    export_feeds(database, archive, NOW.date(), "pending-ft")
    with responses.RequestsMock() as http:
        first = collect(batch, "not-yet-linked-ft", NOW)
        assert first["requests"] == 0 and not http.calls
    if index_state == "not_finished":
        assert "FIXTURE_NOT_FINISHED" in first["reason_codes"]
    next_batch = NOW + timedelta(hours=1)
    fixture = copy.deepcopy(DATA["fixtures"][1])
    doc = {
        "get": "fixtures",
        "parameters": {"date": "2024-10-09"},
        "errors": [],
        "results": 1,
        "paging": {"current": 1, "total": 1},
        "response": [fixture],
    }
    RawStore(database.parent / "raw").save(
        "api-football",
        "fixtures",
        json.dumps(doc).encode(),
        "json",
        captured_at=next_batch,
        url=api_football.API + "/fixtures?date=2024-10-09",
        status_code=200,
    )
    with responses.RequestsMock() as http:
        register(http, 103)
        second = collect(batch, "observed-linked-ft", next_batch)
    assert second["context_updates"] == 1
    assert second["requests"] == 1 and second["status"] == "complete"


def test_daily_incomplete_xg_reopens_legacy_ok_cursor_and_zero_is_valid(batch):
    only_one_fixture(batch, english=True)
    partial = response(103)
    partial["response"][1]["statistics"] = [
        stat for stat in partial["response"][1]["statistics"] if stat["type"] != "expected_goals"
    ]
    with responses.RequestsMock() as http:
        http.get(api_football.API + "/fixtures/statistics?fixture=103", json=partial)
        first = collect(batch, "xg-incomplete", NOW, league="39")
    assert first["status"] == "partial" and "XG_MISSING" in first["reason_codes"]
    # An old deployment marked a partial statistics page ok. The next daily
    # collector must inspect the archived missing values and reopen that unit.
    cursor_path = batch[0].parent / "state/stats_backfill_cursor.json"
    cursor = load_cursor(cursor_path)
    next(iter(cursor["records"].values()))["outcome"] = "ok"
    save_cursor(cursor_path, cursor)
    with responses.RequestsMock() as http:
        register(http, 103)
        second = collect(batch, "xg-recovered", NOW + timedelta(hours=1), league="39")
    assert second["requests"] == 1 and second["status"] == "complete"
    with responses.RequestsMock() as http:
        assert collect(batch, "xg-repeat", NOW + timedelta(hours=2), league="39")["requests"] == 0
