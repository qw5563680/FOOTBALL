"""T173 uses the real offline collector to advance past work owned by another run."""

from copy import deepcopy
from datetime import timedelta

import pytest
import responses
from requests import ConnectionError

from test_stats_batch import NOW, register, response
from test_stats_batch import batch as batch
from test_t141_people_tail import calls, register_people
from test_t167_tail_collection import REJECTED, _fixture, _receipt, _register
from zucai import stats_people_queue
from zucai.cloud_feeds import archive_info, export_feeds
from zucai.db import get_engine, session_scope
from zucai.models import ApifFixtureIndex, Match
from zucai.sources.api_common import LocalValidationError
from zucai.sources.api_football import API
from zucai.stats_batch import collect_batch
from zucai.stats_cursor import CURSOR_FILE, load_cursor, save_cursor
from zucai.stats_people_queue import TeamScope
from zucai.stats_schedule import match_units, plan, record, unit
from zucai.stats_tail import TailBudget


@pytest.fixture
def one_team(monkeypatch):
    monkeypatch.setattr(
        stats_people_queue,
        "people_teams",
        lambda *_: ([TeamScope(47, False, NOW, True)], {}),
    )


def _seed(batch, *, recent=False):
    database, archive, _, _ = batch
    current = _fixture(database, 104, 2026)
    newer = _fixture(database, 105, 2025)
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            if recent:
                kickoff = NOW - timedelta(days=1)
                index = session.get(ApifFixtureIndex, "104")
                session.get(Match, index.match_id).kickoff_utc = kickoff
                index.kickoff_utc = kickoff
                evidence = deepcopy(index.evidence)
                evidence["fixture"]["fixture"].update(
                    date=kickoff.isoformat(), timestamp=int(kickoff.timestamp())
                )
                index.evidence = evidence
                current = deepcopy(evidence["fixture"])
            older = [
                deepcopy(session.get(ApifFixtureIndex, number).evidence["fixture"])
                for number in ("103", "102")
            ]
    finally:
        engine.dispose()
    export_feeds(database, archive, NOW.date(), "t173-constructed-seed")
    return current, [newer, *older]


def _prior_errors(batch, count):
    database, archive, _, _ = batch
    path = database.parent / CURSOR_FILE
    cursor = load_cursor(path)
    row = unit("statistics", 2, 2026, 104, league="欧冠")
    for _ in range(count):
        record(
            cursor,
            row,
            "error",
            NOW,
            requested=True,
            received=True,
            reason=REJECTED,
            raw_sha256="f" * 64,
            raw_location="release:offline-constructed/previous.zip#104.json",
            review_errors=True,
            response_error=True,
        )
    save_cursor(path, cursor)
    export_feeds(database, archive, NOW.date(), "t173-constructed-prior-errors")
    return deepcopy(cursor["records"].get(row["key"]))


def _run(batch, run_id, *, bundled):
    database, archive, release, client = batch
    client.clock[0] = NOW
    result = collect_batch(
        database,
        archive,
        plan("2", "2024-2026", "statistics", NOW),
        release=release,
        run_id=run_id,
        now=NOW,
        daily=True,
        phase="tail",
        include_people=True,
        tail_budget=TailBudget(NOW, lambda: False),
        client_factory=client,
        fixture_batch_charge=1 if bundled else None,
    )
    assert not result.get("archive_failed"), result
    return result


def _history_responses(http, history, *, bundled):
    if bundled:
        _register(http, *history)
    else:
        for fixture in history:
            register(http, fixture["fixture"]["id"])


def _expected_history(history, *, bundled):
    ids = [str(fixture["fixture"]["id"]) for fixture in history]
    assert ids == ["105", "103", "102"]  # 2025 precedes the two 2024 fixtures.
    if bundled:
        return [("fixtures", {"ids": ["-".join(ids)]})]
    return [("fixtures/statistics", {"fixture": [number]}) for number in ids]


def _people_calls():
    return [(endpoint, {"team": ["47"]}) for endpoint in ("coachs", "transfers", "players/squads")]


def _current_response(http, current, *, bundled, failure=None):
    if bundled:
        if failure == "missing":
            http.get(
                API + "/fixtures?ids=104",
                json=dict(
                    get="fixtures",
                    parameters={"ids": "104"},
                    errors=[],
                    results=0,
                    paging={"current": 1, "total": 1},
                    response=[],
                ),
            )
        else:
            _register(http, current, rejected=failure == "response")
        return ("fixtures", {"ids": ["104"]})
    if failure == "connection":
        http.get(
            API + "/fixtures/statistics?fixture=104", body=ConnectionError("offline disconnect")
        )
    elif failure == "response":
        body = response(104)
        body["response"][0]["team"]["id"] = 99999  # Explicit constructed identity conflict.
        http.get(API + "/fixtures/statistics?fixture=104", json=body)
    else:
        register(http, 104)
    return ("fixtures/statistics", {"fixture": ["104"]})


@pytest.mark.parametrize("bundled", [False, True])
@pytest.mark.parametrize("recent_errors", [0, 1, 2])
def test_recent_daily_work_never_blocks_people_or_2025_history(
    batch, one_team, bundled, recent_errors
):
    database, archive, _, _ = batch
    _, history = _seed(batch, recent=True)
    previous = _prior_errors(batch, recent_errors) if recent_errors else None
    selection = plan("2", "2024-2026", "statistics", NOW)
    recent = list(match_units(database, selection, NOW, daily=True, phase="recent"))
    tail = list(match_units(database, selection, NOW, daily=True, phase="tail"))
    assert any(row["fixture_id"] == "104" for row, _ in recent)
    assert all(row["fixture_id"] != "104" for row, _ in tail)
    with responses.RequestsMock() as http:
        register_people(http, (47,))
        _history_responses(http, history, bundled=bundled)
        result = _run(batch, "recent-belongs-to-daily", bundled=bundled)
        assert calls(http) == _people_calls() + _expected_history(history, bundled=bundled)
        assert result["requests"] == len(http.calls)
    cursor = load_cursor(archive / CURSOR_FILE)
    key = unit("statistics", 2, 2026, 104, league="欧冠")["key"]
    assert cursor["records"].get(key) == previous
    assert result["people"]["empty"] == 3
    assert result["stats_progress"]["current"]["pending"] == 1
    assert result["stats_progress"]["history"]["pending"] == 0
    assert not result.get("tail_stop")


@pytest.mark.parametrize("bundled", [False, True])
@pytest.mark.parametrize("prior_errors", [0, 1])
def test_first_and_second_current_errors_allow_this_run_forward_but_retry_next_run(
    batch, one_team, bundled, prior_errors, without_halves
):
    database, archive, _, _ = batch
    current, history = _seed(batch)
    if prior_errors:
        _prior_errors(batch, prior_errors)
    with responses.RequestsMock() as http:
        first = _current_response(http, current, bundled=bundled, failure="response")
        register_people(http, (47,))
        _history_responses(http, history, bundled=bundled)
        result = _run(batch, "current-rejected", bundled=bundled)
        assert calls(http) == [first] + _people_calls() + _expected_history(
            history, bundled=bundled
        )
    receipt, held = _receipt(archive)
    assert receipt["outcome"] == "error" and receipt["response_errors"] == prior_errors + 1
    assert receipt["attempts"] == prior_errors + 1 and not held
    assert not result.get("tail_stop") and result["people"]["empty"] == 3
    assert result["stats_progress"]["history"]["pending"] == 0
    before = archive_info(archive)["technical_data"]["counts"]["match_stats"]
    # The next run deliberately has the identical clock. Actual requests, not the
    # persisted last_attempt_utc, must decide whether this new run already tried it.
    with responses.RequestsMock() as http:
        first = _current_response(http, current, bundled=bundled)
        recovered = _run(batch, "next-run-retries-first", bundled=bundled)
        assert calls(http) == [first] and recovered["requests"] == 1
    receipt, held = _receipt(archive)
    assert receipt["outcome"] == "ok" and not held and "response_errors" not in receipt
    assert archive_info(archive)["technical_data"]["counts"]["match_stats"] > before


@pytest.mark.parametrize(("bundled", "failure"), [(False, "connection"), (True, "missing")])
def test_non_stopping_unanswered_current_request_advances_and_is_retried(
    batch, one_team, bundled, failure, without_halves
):
    _, archive, _, _ = batch
    current, history = _seed(batch)
    with responses.RequestsMock() as http:
        first = _current_response(http, current, bundled=bundled, failure=failure)
        register_people(http, (47,))
        _history_responses(http, history, bundled=bundled)
        result = _run(batch, "no-current-answer", bundled=bundled)
        assert calls(http) == [first] + _people_calls() + _expected_history(
            history, bundled=bundled
        )
    receipt, held = _receipt(archive)
    assert receipt["outcome"] == "error" and receipt["attempts"] == 1 and not held
    if failure == "connection":
        assert receipt.get("response_errors", 0) == 0
    assert not result.get("tail_stop") and result["people"]["empty"] == 3
    with responses.RequestsMock() as http:
        first = _current_response(http, current, bundled=bundled)
        assert _run(batch, "unanswered-retried", bundled=bundled)["requests"] == 1
        assert calls(http) == [first]


@pytest.mark.parametrize("bundled", [False, True])
def test_third_current_rejection_remains_pending_review_without_blocking_history(
    batch, one_team, bundled, without_halves
):
    _, archive, _, _ = batch
    current, history = _seed(batch)
    _prior_errors(batch, 2)
    with responses.RequestsMock() as http:
        first = _current_response(http, current, bundled=bundled, failure="response")
        register_people(http, (47,))
        _history_responses(http, history, bundled=bundled)
        result = _run(batch, "third-current-error", bundled=bundled)
        assert calls(http) == [first] + _people_calls() + _expected_history(
            history, bundled=bundled
        )
    receipt, held = _receipt(archive)
    assert held and receipt["response_errors"] == 3 and receipt["outcome"] == "error"
    assert result["stats_progress"]["current"]["review_pending"] == 1
    assert result["stats_progress"]["history"]["pending"] == 0
    with responses.RequestsMock() as http:
        assert _run(batch, "not-due-for-seven-days", bundled=bundled)["requests"] == 0
        assert calls(http) == []
    assert _receipt(archive)[1]


@pytest.mark.parametrize("another_current_requested", [False, True])
def test_actionable_current_item_not_actually_requested_still_blocks_later_groups(
    batch, one_team, monkeypatch, another_current_requested
):
    database, archive, _, client_factory = batch
    _seed(batch)
    if another_current_requested:
        _fixture(database, 106, 2026)
    _prior_errors(batch, 1)  # Its old last_attempt already equals this run's NOW.
    real_fetch = None

    def local_validation_factory(**kwargs):
        nonlocal real_fetch
        source = client_factory(**kwargs)
        real_fetch = source.fetch

        def local_validation(endpoint, **options):
            if str(options.get("fixture_id")) == "104":
                raise LocalValidationError("offline local rejection before any HTTP request")
            return real_fetch(endpoint, **options)

        monkeypatch.setattr(source, "fetch", local_validation)
        return source

    local_validation_factory.clock = client_factory.clock
    private_batch = (*batch[:3], local_validation_factory)
    with responses.RequestsMock() as http:
        if another_current_requested:
            register(http, 106)
        result = _run(private_batch, "current-not-requested", bundled=False)
        assert result["requests"] == int(another_current_requested)
        assert calls(http) == (
            [("fixtures/statistics", {"fixture": ["106"]})] if another_current_requested else []
        )
    assert not result.get("tail_stop") and not result.get("people")
    receipt, held = _receipt(archive)
    assert receipt["attempts"] == 1 and receipt["outcome"] == "error" and not held
    assert result["stats_progress"]["history"]["pending"] == 3


def test_whole_batch_connection_failure_still_stops_before_people_and_history(batch, one_team):
    _, archive, _, _ = batch
    current, _ = _seed(batch)
    with responses.RequestsMock() as http:
        _register(http, current, transport=ConnectionError("offline whole-batch disconnect"))
        result = _run(batch, "batch-transport-stop-unchanged", bundled=True)
        assert calls(http) == [("fixtures", {"ids": ["104"]})] * 2
        assert result["requests"] == 2 and result["tail_stop"] == "collection_failed"
    assert not result.get("people")
    assert result["stats_progress"]["history"]["pending"] == 3
    receipt, held = _receipt(archive)
    assert receipt["attempts"] == 1 and receipt.get("response_errors", 0) == 0 and not held
