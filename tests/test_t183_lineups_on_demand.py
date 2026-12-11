"""T183: line-up rows are read per fixture; the whole table no longer enters memory."""

import json
from collections import defaultdict

from sqlalchemy import event, select

from test_injuries_storage import FIX, KICKOFF
from test_injuries_storage import injury_database as injury_database
from test_injury_features import lineup, setup_complete
from zucai.db import get_engine, session_scope
from zucai.features.injuries import InjuryFeatures
from zucai.models import MatchLineup


def _lineup_statements(engine):
    seen = []

    @event.listens_for(engine, "before_cursor_execute")
    def record(connection, cursor, statement, parameters, context, executemany):
        if "match_lineups" in statement:
            seen.append((" ".join(statement.split()), parameters))

    return seen


def _whole_table_groups(session):
    """The former read: every row, filtered and grouped in Python."""
    groups = defaultdict(list)
    for row in session.execute(select(MatchLineup.__table__)).mappings():
        if row["provider"] == "apif" and row["endpoint"] == "lineups":
            groups[row["provider_fixture_id"]].append(dict(row))
    return groups


def _second_capture(database):
    data = json.loads((FIX / "injuries_lineups.json").read_bytes())
    data["response"][0]["startXI"][0]["player"]["id"] = 13
    lineup(database, data=data, captured="2024-09-04T12:00:00Z")


def test_every_lineup_query_names_one_fixture(injury_database):
    setup_complete(injury_database)
    engine = get_engine(injury_database)
    seen = _lineup_statements(engine)
    with session_scope(engine) as session:
        builder = InjuryFeatures(session)
        assert seen == []
        row = builder.build(builder.matches["fd:target"], as_of=KICKOFF, mode="strict")
    engine.dispose()
    assert row["home"]["missing_last_starters_n"]["value"] == 1
    assert row["away"]["missing_last_starters_n"]["value"] == 1
    assert seen
    for statement, _ in seen:
        where = statement.split(" WHERE ", 1)[1]
        assert "match_lineups.provider_fixture_id = ?" in where
        assert "match_lineups.provider = ?" in where
        assert "match_lineups.endpoint = ?" in where
        assert statement.endswith("ORDER BY match_lineups.id")


def test_a_fixture_is_read_once_also_across_result_link_views(injury_database):
    setup_complete(injury_database)
    engine = get_engine(injury_database)
    seen = _lineup_statements(engine)
    with session_scope(engine) as session:
        builder = InjuryFeatures(session)
        first = builder.build(builder.matches["fd:target"], as_of=KICKOFF, mode="strict")
        fixtures = [parameters for _, parameters in seen]
        assert len(fixtures) == len(set(fixtures)) > 0
        again = builder.build(builder.matches["fd:target"], as_of=KICKOFF, mode="backfill_replay")
        assert [parameters for _, parameters in seen] == fixtures
    engine.dispose()
    assert first["home"]["missing_last_starters_n"]["value"] == 1
    assert again["home"]["missing_last_starters_n"]["value"] == 1


def test_per_fixture_rows_equal_the_whole_table_read_in_content_and_order(injury_database):
    setup_complete(injury_database)
    _second_capture(injury_database)
    engine = get_engine(injury_database)
    with session_scope(engine) as session:
        expected = _whole_table_groups(session)
        builder = InjuryFeatures(session)
        assert len(expected) == 2
        assert any(len({row["captured_utc"] for row in rows}) > 1 for rows in expected.values())
        for fixture_id, rows in expected.items():
            assert builder._lineups(fixture_id) == rows
        assert builder._lineups("no-such-fixture") == []
    engine.dispose()


def test_view_used_after_its_session_ended_leaves_the_session_closed(injury_database):
    setup_complete(injury_database)
    engine = get_engine(injury_database)
    with session_scope(engine) as session:
        builder = InjuryFeatures(session)
    row = builder.build(builder.matches["fd:target"], as_of=KICKOFF, mode="strict")
    assert row["home"]["missing_last_starters_n"]["value"] == 1
    assert not session.in_transaction()
    engine.dispose()
