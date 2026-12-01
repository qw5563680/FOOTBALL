"""T107 daily statistics keep missed fixtures and retry without changing backfill policy."""

from datetime import timedelta

from test_stats_schedule import NOW
from test_stats_schedule import daily_database as daily_database
from zucai.stats_schedule import (
    due,
    empty_cursor,
    match_units,
    plan,
    record,
    resume_units,
    unit,
)


def test_daily_finished_links_include_today_and_older_misses_but_not_future_or_unlinked(
    daily_database,
):
    database, now = daily_database
    rows = list(match_units(database, plan("39", "2026", "statistics", now), now, daily=True))
    assert [row["fixture_id"] for row, _ in rows] == ["204", "202", "201", "203"]
    assert all(row["phase"] == "history" for row, _ in rows)
    later = now + timedelta(days=30)
    assert {
        row["fixture_id"]
        for row, _ in match_units(
            database, plan("39", "2026", "statistics", later), later, daily=True
        )
    } >= {"201", "202", "203", "204"}


def test_daily_empty_retry_next_batch_does_not_permanently_stop_or_duplicate_same_clock():
    cursor = empty_cursor()
    row = unit("statistics", 39, 2026, "102", league="英超")
    for attempt in range(4):
        now = NOW + timedelta(hours=attempt)
        assert due(row, cursor, now, daily=True)
        record(cursor, row, "empty", now, requested=True, received=True)
        assert not due(row, cursor, now, daily=True)
    assert due(row, cursor, NOW + timedelta(hours=4), daily=True)
    assert not due(row, cursor, NOW + timedelta(days=100))
    record(cursor, row, "ok", NOW, requested=True, received=True)
    assert not due(row, cursor, NOW + timedelta(days=100), daily=True)


def test_daily_newest_work_and_older_retries_share_endpoint_budget():
    cursor = empty_cursor()
    rows = [(unit("statistics", 39, 2026, str(n), league="英超"), None) for n in (1, 2, 3, 4)]
    record(cursor, rows[1][0], "empty", NOW - timedelta(days=5), requested=True)
    record(cursor, rows[3][0], "error", NOW - timedelta(days=7), requested=True)
    ordered = list(resume_units(rows, cursor, True, daily=True))
    assert [row["fixture_id"] for row, _ in ordered] == ["1", "4", "3", "2"]
    # The existing historical backfill priority is preserved.
    assert [row["fixture_id"] for row, _ in resume_units(rows, cursor, True)] == [
        "2",
        "4",
        "1",
        "3",
    ]
