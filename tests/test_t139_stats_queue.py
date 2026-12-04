"""T139 fixture-first technical queue and circuit state, using offline scheduling data."""

import json
from datetime import timedelta

from test_stats_schedule import daily_database as daily_database
from zucai.db import get_engine, session_scope
from zucai.models import Match, Team
from zucai.stats_schedule import (
    DETAILS,
    empty_cursor,
    load_cursor,
    match_units,
    plan,
    record,
    scope_key,
    unit,
    unsupported,
)


def test_detail_queue_unites_indexes_and_finished_apif_matches(daily_database):
    database, now = daily_database
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.add_all([Team(id=3, name="apif:team:1103"), Team(id=4, name="apif:team:1104")])
        session.flush()
        for fixture_id, days in (("204", 7), ("1024", 1)):
            session.add(
                Match(
                    match_id=f"apif:{fixture_id}",
                    source="apif",
                    league="英超",
                    home_team_id=3,
                    away_team_id=4,
                    kickoff_utc=now - timedelta(days=days),
                    status="finished",
                )
            )
    engine.dispose()
    selection = plan("39", "2026", "statistics,events,lineups,players", now)
    all_units = list(match_units(database, selection, now, daily=True))
    direct = [(row, context) for row, context in all_units if row["fixture_id"] == "1024"]
    assert [row["endpoint"] for row, _ in direct] == list(DETAILS)
    assert all(row["match_id"] == "apif:1024" for row, _ in direct)
    assert all(context["direct"] for _, context in direct)
    assert all(context["fixture"]["status"]["short"] == "UNKNOWN" for _, context in direct)
    assert sum(row["fixture_id"] == "204" for row, _ in all_units) == 4


def test_daily_partitions_keep_status_window_and_finish_each_fixture(daily_database):
    database, now = daily_database
    engine = get_engine(database)
    with session_scope(engine) as session:
        for fixture_id, days in (("5001", 5), ("5002", 9)):
            session.add(
                Match(
                    match_id=f"apif:{fixture_id}",
                    source="apif",
                    league="英超",
                    home_team_id=1,
                    away_team_id=2,
                    kickoff_utc=now - timedelta(days=days),
                    status="finished",
                )
            )
    engine.dispose()
    selection = plan("39", "2026", "statistics,events,lineups,players", now)
    recent = list(match_units(database, selection, now, daily=True, phase="recent"))
    tail = list(match_units(database, selection, now, daily=True, phase="tail"))
    pregame = [(row, context) for row, context in recent if row["phase"] == "pregame"]
    assert pregame
    assert recent[: len(pregame)] == pregame
    assert not any(row["phase"] == "pregame" for row, _ in tail)
    assert tail
    assert [row["fixture_id"] for row, _ in tail] == ["5001"] * 4 + ["5002"] * 4
    for pairs in (recent[len(pregame) :], tail):
        assert len(pairs) % 4 == 0
        for offset in range(0, len(pairs), 4):
            rows = [row for row, _ in pairs[offset : offset + 4]]
            assert len({row["fixture_id"] for row in rows}) == 1
            assert [row["endpoint"] for row in rows] == list(DETAILS)
    assert {(row["fixture_id"], row["endpoint"]) for row, _ in tail}.isdisjoint(
        (row["fixture_id"], row["endpoint"]) for row, _ in recent if row["phase"] == "history"
    )


def test_norway_cup_2027_enters_recent_and_tail_queues_in_2026(daily_database):
    database, now = daily_database
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.add_all([Team(id=3, name="apif:team:1103"), Team(id=4, name="apif:team:1104")])
        session.flush()
        for fixture, days in (("105001", 1), ("105002", 14)):
            session.add(
                Match(
                    match_id=f"apif:{fixture}",
                    source="apif",
                    league="挪威杯",
                    home_team_id=3,
                    away_team_id=4,
                    kickoff_utc=now - timedelta(days=days),
                    status="finished",
                )
            )
    engine.dispose()

    selection = plan("105", None, ",".join(DETAILS), now)
    cursor = empty_cursor()
    for phase, fixture in (("recent", "105001"), ("tail", "105002")):
        queued = list(match_units(database, selection, now, daily=True, phase=phase))
        assert [row["endpoint"] for row, _ in queued] == list(DETAILS)
        assert all(row["fixture_id"] == fixture and row["season"] == 2027 for row, _ in queued)
        assert all(ctx["league"]["season"] == 2027 for _, ctx in queued)
        assert [row["endpoint"] for row, ctx in queued if not unsupported(row, cursor, ctx)] == [
            "events",
            "lineups",
        ]


def _unit(fixture, *, endpoint="statistics", season=2026):
    return unit(endpoint, 39, season, fixture, league="英超")


def test_circuit_trips_once_after_ten_distinct_valid_empty_fixtures(daily_database, tmp_path):
    _, now = daily_database
    cursor = empty_cursor()
    for fixture in range(1, 10):
        request = _unit(fixture)
        assert unsupported(request, cursor) is None
        entry = record(
            cursor, request, "empty", now, requested=True, received=True, response_empty=True
        )
        assert not entry.get("circuit_opened")
    record(cursor, _unit(1), "empty", now, requested=True, received=True, response_empty=True)
    assert unsupported(_unit(10), cursor) is None
    file = tmp_path / "cursor.json"
    file.write_text(json.dumps(cursor))
    cursor = load_cursor(file)
    request = _unit(10)
    entry = record(
        cursor, request, "empty", now, requested=True, received=True, response_empty=True
    )
    assert entry["circuit_opened"]
    assert unsupported(_unit(11), cursor) == "实测为空"
    assert unsupported(_unit(11, endpoint="events"), cursor) is None
    assert unsupported(_unit(11, season=2025), cursor) is None
    assert not record(cursor, request, "unsupported", now).get("circuit_opened")


def test_circuit_resets_on_nonempty_observation_even_if_xg_is_missing(daily_database):
    _, now = daily_database
    cursor = empty_cursor()
    for fixture in range(1, 10):
        record(
            cursor, _unit(fixture), "empty", now, requested=True, received=True, response_empty=True
        )
    record(
        cursor,
        _unit(10),
        "empty",
        now,
        requested=True,
        received=True,
        response_empty=False,
        reason="XG_MISSING",
    )
    record(cursor, _unit(11), "empty", now, requested=True, received=True, response_empty=True)
    assert cursor["empty_circuits"][scope_key(_unit(11))]["fixture_ids"] == ["11"]
    assert unsupported(_unit(12), cursor) is None
