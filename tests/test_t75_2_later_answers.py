"""T75-2: which full-time answer decides, who waits, and one odd reply never blocks."""

import sqlite3
from datetime import timedelta
from hashlib import sha256

import pytest
import responses

from test_stats_batch import NOW
from test_stats_batch import batch as batch
from test_t75_2_tail import URL, answer, many, tail
from test_t75_2_tail import full as full
from test_t75_half_statistics import set_stat
from zucai import stats_halves
from zucai.cloud_feeds import archive_info
from zucai.league_registry import provider_entries
from zucai.stats_halves import DIRECTORY, eligible_fixtures, read_halves
from zucai.stats_schedule import plan

ROWS = "provider = 'apif' and endpoint = 'statistics' and provider_fixture_id = '103'"


def _other_answer(database, basis, captured):
    """Give fixture 103 another stored answer, on its own capture, for the same items."""
    with sqlite3.connect(database) as conn:
        conn.row_factory = sqlite3.Row
        query = f"select * from match_stats where {ROWS} and period_basis = '90'"
        rows = [dict(row) for row in conn.execute(query)]
        top, version = conn.execute("select max(id), max(version) from match_stats").fetchone()
        for number, row in enumerate(rows, 1):
            row.update(id=top + number, version=version + 1, period_basis=basis)
            row.update(
                eligible_90=int(basis == "90"), extra_time_included=int(basis == "incl_extra_time")
            )
            row.update(captured_utc=captured, raw_sha256=sha256(basis.encode()).hexdigest())
            marks = ",".join("?" * len(row))
            conn.execute(
                f"insert into match_stats ({','.join(row)}) values ({marks})", list(row.values())
            )


def _queued(database):
    fixtures = eligible_fixtures(database, plan("2", "2024", "statistics", NOW), NOW)
    return [fixture["fixture"]["id"] for fixture in fixtures]


def test_only_the_last_answer_decides_the_period(full):
    database = full[0]
    assert _queued(database) == [103, 102]
    # First asked before the way of ending was known, asked again since: ready.
    _other_answer(database, "unknown", "2026-01-01T00:00:00.000000Z")
    assert _queued(database) == [103, 102]
    # The other way round the match waits.
    _other_answer(database, "incl_extra_time", "2027-01-01T00:00:00.000000Z")
    assert _queued(database) == [102]


def test_an_item_missing_from_the_last_answer_keeps_no_old_label(full):
    database = full[0]
    _other_answer(database, "unknown", "2026-01-01T00:00:00.000000Z")
    with sqlite3.connect(database) as conn:
        conn.execute(
            f"delete from match_stats where {ROWS} and period_basis = '90' and stat_key = 'corners'"
        )
    assert _queued(database) == [103, 102]


def test_history_only_competitions_wait_for_their_own_decision(full, monkeypatch):
    assert _queued(full[0]) == [103, 102]
    routes = {
        code: dict(entry, history_only=code == "2")
        for code, entry in provider_entries("apif").items()
    }
    monkeypatch.setattr(stats_halves, "provider_entries", lambda _: routes, raising=False)
    assert not _queued(full[0])


def test_an_answer_nobody_foresaw_is_one_error_and_the_rest_go_on(full, monkeypatch):
    real = stats_halves.observation

    def odd(fixture, *args, **kwargs):
        if fixture["fixture"]["id"] == 103 and "raw" in kwargs:
            raise RuntimeError("offline surprise")
        return real(fixture, *args, **kwargs)

    monkeypatch.setattr(stats_halves, "observation", odd)
    with responses.RequestsMock() as http:
        for key in (102, 103):
            http.get(URL.format(key), json=answer(key))
        report = tail(full, "odd")
    rows = read_halves(full[1] / DIRECTORY)
    assert report["status"] == "complete" and report["half_statistics"]["remaining"] == 0
    assert (rows[102].outcome, rows[103].outcome) == ("ok", "error")
    assert rows[103].attempts == 1 and rows[103].sha256 and "RuntimeError" in rows[103].reason


def test_an_empty_last_answer_cannot_borrow_values_from_an_earlier_one(full):
    database = full[0]
    later = "2026-11-04T09:00:11.000000Z"
    _other_answer(database, "90", later)
    with sqlite3.connect(database) as conn:
        conn.execute(f"update match_stats set value=null where {ROWS} and captured_utc=?", (later,))
    assert _queued(database) == [102]


@pytest.mark.parametrize("checkpoint", [600, 20])
def test_twenty_consecutive_errors_keep_the_whole_batch_and_resume(full, monkeypatch, checkpoint):
    many(monkeypatch, 22)
    monkeypatch.setattr("zucai.stats_tail.CHECKPOINT_REQUESTS", checkpoint)
    archive = full[1]
    published = []
    with responses.RequestsMock() as http:
        http.get(URL.format(10000), json=answer(10000))
        for key in range(10001, 10021):
            http.get(URL.format(key), status=500, json={})
        report = tail(full, "outage", publish=lambda path, r: published.append(r["requests"]))
        assert [call.request.url for call in http.calls] == [
            URL.format(i) for i in range(10000, 10021)
        ]
    assert published == ([21] if checkpoint == 600 else [20, 1])
    assert report["status"] == "partial" and not report.get("archive_failed")
    assert report["issues"] == [
        {"provider": "apif", "endpoint": "statistics_half", "code": "COLLECTION_FAILED"}
    ]
    counts = report["half_statistics"]
    assert counts["stop_reason"] == "consecutive_errors" and counts["consecutive_errors"] == 20
    assert counts["requests"] == report["saved_requests"] == 21
    assert (counts["ok"], counts["error"], counts["remaining"]) == (1, 20, 1)
    saved = archive_info(archive)["collection"]["stats_tail"]
    assert saved["half_statistics"] == counts and saved["issues"] == report["issues"]
    rows = read_halves(archive / DIRECTORY)
    assert list(rows) == list(range(10000, 10021))
    assert rows[10000].outcome == "ok"
    for key in range(10001, 10021):
        row = rows[key]
        assert (row.outcome, row.reason, row.attempts) == ("error", "HTTP 500", 1)
        assert not row.due(NOW + timedelta(days=7, microseconds=-1))
        assert row.due(NOW + timedelta(days=7))
    with responses.RequestsMock() as http:
        http.get(URL.format(10021), json=answer(10021))
        resumed = tail(full, "resume")
        assert resumed["requests"] == len(http.calls) == 1
    assert resumed["status"] == "complete" and resumed["half_statistics"]["remaining"] == 0
    assert read_halves(archive / DIRECTORY)[10021].outcome == "ok"


@pytest.mark.parametrize("outcome", ["ok", "none", "refused"])
def test_non_error_breaks_the_streak(full, monkeypatch, outcome):
    many(monkeypatch, 40)
    middle = answer(10019)
    if outcome == "none":
        middle.update(results=0, response=[])
    elif outcome == "refused":
        for label in ("Total Shots", "Offsides", "Goalkeeper Saves", "Corner Kicks"):
            set_stat(middle, "statistics_1h", label, 999)
    with responses.RequestsMock() as http:
        for key in range(10000, 10039):
            if key != 10019:
                http.get(URL.format(key), status=500, json={})
        http.get(URL.format(10019), json=middle)
        http.get(URL.format(10039), json=answer(10039))
        report = tail(full, "intermittent")
        assert report["requests"] == len(http.calls) == 40
    assert report["status"] == "complete" and not report.get("issues")
    assert report["half_statistics"]["error"] == 38
    rows = read_halves(full[1] / DIRECTORY)
    assert rows[10019].outcome == outcome and rows[10039].outcome == "ok"
