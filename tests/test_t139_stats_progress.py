"""Offline T139 progress counts and report placement."""

import json
from datetime import timedelta
from pathlib import Path

from test_stats_schedule import daily_database as daily_database
from zucai.daily_digest import _stats_collection_warnings
from zucai.db import get_engine, session_scope
from zucai.models import MatchStat
from zucai.stats_progress import progress, progress_line
from zucai.stats_schedule import empty_cursor, match_units, plan, record
from zucai.stats_scope import catalogue_same_calendar_year

FIXTURE = Path(__file__).parents[1] / "data/fixtures/t32/archive_store.json"


def _display_group(fixtures, collected, pending):
    return {
        "fixtures": fixtures,
        "collected": dict(
            zip(("statistics", "events", "lineups", "players"), collected, strict=True)
        ),
        "pending": pending,
    }


def _summary(now, *, pending=13):
    return dict(
        observed_utc=now.isoformat(),
        current=_display_group(10, [9, 8, 7, 6], pending),
        history=_display_group(40, [28, 7, 4, 3], 41),
    )


def test_progress_counts_distinct_collected_matches_and_remaining_scope(daily_database):
    database, now = daily_database
    engine = get_engine(database)
    with session_scope(engine) as session:
        entry = json.loads(FIXTURE.read_text())["stat"]
        for number, sha in ((1, "a"), (2, "b")):
            session.add(
                MatchStat(
                    **dict(
                        entry,
                        match_id="fd:204",
                        provider_fixture_id="fd:204",
                        captured_utc=(now - timedelta(hours=1)).isoformat(),
                        raw_sha256=sha * 64,
                        version=number,
                    )
                )
            )
    engine.dispose()
    selection = plan("39", "2026", "statistics,events,lineups,players", now)
    cursor = empty_cursor()
    match, _ = next(
        (row, context)
        for row, context in match_units(database, selection, now, daily=True, phase="recent")
        if row["fixture_id"] == "204" and row["endpoint"] == "events"
    )
    record(cursor, match, "ok", now, requested=True, received=True)
    summary = progress(database, selection, cursor, now)
    assert summary["current"] == _display_group(4, [1, 0, 0, 0], 15)
    assert summary["history"] == _display_group(0, [0, 0, 0, 0], 0)
    assert catalogue_same_calendar_year(113, 2026) is True
    assert catalogue_same_calendar_year(39, 2026) is False


def test_progress_lines_cover_current_older_and_tail_stopping(daily_database):
    _, now = daily_database
    tail = dict(
        observed_utc=now.isoformat(),
        tail_status="partial",
        requests_by_beijing_day={"2026-11-03": 8},
        tail_stop="reserve",
    )
    active = progress_line(_summary(now), tail, now)
    assert "本赛季 10 场里" in active and "昨天补采 8 次" in active and "约 2 天" in active
    assert "剩余额度不足 1,000 次" in active
    historical = progress_line(_summary(now, pending=0), tail, now)
    assert "本赛季可请求项已采完" in historical and "更早历史 40 场里" in historical
    assert "约 6 天" in historical


def test_digest_shows_progress_next_to_statistics_and_ignores_later_snapshot(daily_database):
    _, now = daily_database
    stats = {
        "daily_statistics": {"run_id": "fixture", "observed_utc": now.isoformat(), "requests": 9},
        "stats_progress": _summary(now),
    }
    tail = {"stats_progress": _summary(now + timedelta(minutes=1), pending=0)}
    lines = _stats_collection_warnings({}, stats, run_id="fixture", at=now, tail=tail)
    assert lines[0] == "统计：本班请求 9 次。"
    assert lines[1].startswith("技术数据补采：本赛季 10 场里")
    assert not any("更早历史" in line for line in lines)
