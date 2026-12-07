"""Exercise fixture error retries, legacy promotion and the saved cursor offline."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path

import pytest

from zucai.stats_cursor import CURSOR_FILE, cursor_files, empty_cursor, load_cursor, save_cursor
from zucai.stats_schedule import (
    coverage,
    due,
    is_error_review,
    migrate_review_errors,
    record,
    unit,
)

NOW = datetime(2026, 12, 7, 9, tzinfo=UTC)
SOURCE = Path("data/fixtures/t164-1/fixture-batch.constructed.json")
ORIGINAL = {
    "raw_location": f"offline:{SOURCE.as_posix()}",
    "raw_sha256": sha256(SOURCE.read_bytes()).hexdigest(),
}
REASONS = (
    "端点响应结构或所属联赛季不符；保留原件待核",
    "技术行解析或身份校验拒绝，详见审计",
    "批量回答的比赛编号、状态、开球或主客联赛季与已存记录不符",
)


def fixture(endpoint="events", fixture_id="123", *, phase="history"):
    return unit(endpoint, 39, 2026, fixture_id, league="英超", phase=phase)


def rejection(cursor, row, stamp, *, tail=True, reason=REASONS[0], **receipt):
    return record(
        cursor,
        row,
        "error",
        stamp,
        requested=True,
        received=True,
        review_errors=tail,
        response_error=True,
        reason=reason,
        **(ORIGINAL | receipt),
    )


def legacy(cursor, row, attempts, **changes):
    entry = {
        "unit": row,
        "attempts": attempts,
        "batch_attempts": attempts,
        "received": True,
        "last_attempt_utc": NOW.isoformat(),
        "outcome": "error",
        "reason": REASONS[0],
        **ORIGINAL,
        **changes,
    }
    cursor["records"][row["key"]] = entry
    return entry


def test_three_retained_rejections_hold_only_the_fixture_endpoint_and_retry_weekly(tmp_path):
    cursor, row = empty_cursor(), fixture()
    same_fixture = fixture("lineups")
    for nth in range(2):
        stamp = NOW + timedelta(hours=nth)
        assert due(row, cursor, stamp, daily=True, review_errors=True)
        assert rejection(cursor, row, stamp)["response_errors"] == nth + 1
        assert not is_error_review(row, cursor)

    held_at = NOW + timedelta(hours=2)
    entry = rejection(cursor, row, held_at)
    assert entry["response_errors"] == 3
    assert entry["last_response_error_utc"] == held_at.isoformat()
    assert is_error_review(row, cursor)
    assert due(same_fixture, cursor, held_at, daily=True, review_errors=True)
    assert due(row, cursor, held_at, daily=True)
    assert not due(row, cursor, held_at + timedelta(days=6, hours=23), review_errors=True)

    path = tmp_path / CURSOR_FILE
    save_cursor(path, cursor)
    assert len(cursor_files(path)) == 2
    cursor = load_cursor(path)
    retry_at = held_at + timedelta(days=7)
    assert due(row, cursor, retry_at, review_errors=True)
    assert is_error_review(row, cursor)
    assert rejection(cursor, row, retry_at, reason=REASONS[2])["response_errors"] == 4
    assert not due(row, cursor, retry_at, review_errors=True)

    success = retry_at + timedelta(days=7)
    assert due(row, cursor, success, review_errors=True)
    entry = record(cursor, row, "ok", success, requested=True, received=True, **ORIGINAL)
    assert entry["attempts"] == 5
    assert "response_errors" not in entry
    assert not is_error_review(row, cursor)
    assert not due(row, cursor, success, review_errors=True)
    assert "error_review" not in coverage(cursor, success)["rows"][0]


@pytest.mark.parametrize("http", [None, 429, 503])
def test_network_and_service_rejections_do_not_spend_review_count(http):
    cursor, row = empty_cursor(), fixture()
    for _ in range(5):
        entry = record(
            cursor,
            row,
            "error",
            NOW,
            requested=True,
            received=http is not None,
            reason="Network or service failure",
            review_errors=True,
            # Even a retained 429/503 body is no qualifying answer. A
            # disconnected request has no receipt to validate.
            response_error=True,
            http=http,
            **(ORIGINAL if http is not None else {}),
        )
    assert entry["attempts"] == 5
    assert entry["response_errors"] == 0
    assert not is_error_review(row, cursor)
    assert due(row, cursor, NOW, review_errors=True)
    assert rejection(cursor, row, NOW)["response_errors"] == 1


def test_network_retry_keeps_last_invalid_answer_and_starts_a_new_weekly_interval():
    cursor, row = empty_cursor(), fixture()
    for _ in range(3):
        rejection(cursor, row, NOW)
    retry = NOW + timedelta(days=7)
    assert due(row, cursor, retry, review_errors=True)
    entry = record(
        cursor,
        row,
        "error",
        retry,
        requested=True,
        reason="网络失败",
        review_errors=True,
        raw_sha256=None,
        raw_location=None,
        http=503,
    )
    assert entry["response_errors"] == 3
    assert entry["last_response_error_utc"] == NOW.isoformat()
    assert entry["last_attempt_utc"] == retry.isoformat()
    assert entry["reason"] == REASONS[0]
    assert {key: entry[key] for key in ORIGINAL} == ORIGINAL
    assert is_error_review(row, cursor)
    assert not due(row, cursor, retry + timedelta(days=6), review_errors=True)
    assert due(row, cursor, retry + timedelta(days=7), review_errors=True)


@pytest.mark.parametrize("reason", REASONS)
def test_legacy_active_scope_uses_archived_answer_counters_and_keeps_shard_compatibility(
    tmp_path, reason
):
    cursor = empty_cursor()
    held, next_error, no_receipt, wrong_reason, people, pregame = (
        fixture("events"),
        fixture("players"),
        fixture("events", "456"),
        fixture("events", "789"),
        fixture("injuries"),
        fixture("lineups", phase="pregame"),
    )
    old = legacy(cursor, held, 12, reason=reason)
    below = legacy(cursor, next_error, 2, reason=reason)
    no_proof = legacy(cursor, no_receipt, 12, reason=reason, raw_location=None)
    transport = legacy(cursor, wrong_reason, 12, reason="网络错误")
    for row in people, pregame:
        legacy(cursor, row, 12, reason=reason)

    path = tmp_path / CURSOR_FILE
    save_cursor(path, cursor)
    cursor = load_cursor(path)
    assert all("response_errors" not in entry for entry in cursor["records"].values())

    assert is_error_review(held, cursor)
    assert not due(held, cursor, NOW, daily=True, review_errors=True)
    migrate_review_errors(cursor)
    migrate_review_errors(cursor)
    assert cursor["records"][held["key"]] == {
        **old,
        "response_errors": 12,
        "last_response_error_utc": NOW.isoformat(),
    }
    assert cursor["records"][next_error["key"]] == {
        **below,
        "response_errors": 2,
        "last_response_error_utc": NOW.isoformat(),
    }
    assert cursor["records"][no_receipt["key"]] == no_proof
    assert cursor["records"][wrong_reason["key"]] == transport
    assert not any(
        is_error_review(row, cursor) for row in (no_receipt, wrong_reason, people, pregame)
    )
    assert due(next_error, cursor, NOW, review_errors=True)
    assert rejection(cursor, next_error, NOW)["response_errors"] == 3
    save_cursor(path, cursor)
    assert cursor == load_cursor(path)
    events = next(entry for entry in coverage(cursor, NOW)["rows"] if entry["endpoint"] == "events")
    assert events["error_review"] == 1
    assert events["failed"] == 2


def test_non_tail_fixture_errors_do_not_create_a_review_history():
    cursor, row = empty_cursor(), fixture()
    migrate_review_errors(cursor)
    for _ in range(5):
        entry = rejection(cursor, row, NOW, tail=False)
    assert entry["attempts"] == 5
    assert "response_errors" not in entry
    migrate_review_errors(cursor)
    assert not is_error_review(row, cursor)
    assert due(row, cursor, NOW, daily=True)
    assert rejection(cursor, row, NOW)["response_errors"] == 1


@pytest.mark.parametrize("outcome", ["empty", "unsupported"])
def test_successful_review_can_use_preexisting_empty_or_unsupported_behavior(outcome):
    cursor, row = empty_cursor(), fixture()
    for _ in range(3):
        rejection(cursor, row, NOW)
    retry = NOW + timedelta(days=7)
    result = record(cursor, row, outcome, retry, requested=True, received=True, review_errors=True)
    assert result["outcome"] == outcome
    assert not is_error_review(row, cursor)
    assert not due(row, cursor, retry, review_errors=True)
    assert due(row, cursor, retry + timedelta(days=7), review_errors=True) == (outcome == "empty")
