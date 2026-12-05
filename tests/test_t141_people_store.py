"""Real cropped APIF people pages and strict historical read boundaries."""

import json
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path

import pytest
from sqlalchemy import func, inspect, select

from zucai.db import get_engine, init_db, session_scope
from zucai.models import CoachTenure, PlayerTransfer, TeamSquadSnapshot
from zucai.stats_people_store import (
    PEOPLE_COLUMNS,
    ingest_people,
    ingest_people_pages,
    migrate_people,
    parse_people,
    people_as_of,
    people_page_count,
)

FIXTURES = Path(__file__).resolve().parents[1] / "data" / "fixtures" / "t141"
CAPTURED = datetime(2026, 12, 5, 8, 30, tzinfo=UTC)
BOOTSTRAP = CAPTURED - timedelta(days=1)


def content(name):
    return (FIXTURES / f"{name}.json").read_bytes()


def encoded(document):
    return json.dumps(document, ensure_ascii=False).encode()


def sample(
    session, name, endpoint, provider=47, *, at=CAPTURED, bootstrap=False, raw=None, **options
):
    raw = content(name) if raw is None else raw
    return ingest_people(
        session,
        raw,
        endpoint=endpoint,
        provider_team_id=provider,
        captured_utc=at,
        raw_sha256=sha256(raw).hexdigest(),
        raw_location=f"probe/{name}.json",
        initial_capture_utc=BOOTSTRAP,
        bootstrap=bootstrap,
        **options,
    )


@pytest.fixture
def db(tmp_path):
    engine = get_engine(tmp_path / "people.db")
    init_db(engine)
    migrate_people(engine)
    yield engine
    engine.dispose()


def test_real_probe_sample_fields_and_national_empty(db):
    with session_scope(db) as session:
        assert sample(session, "transfers-47", "transfers", team_ids={47: 145})["inserted"] == 17
        assert sample(session, "transfers-287", "transfers", 287)["inserted"] == 6
        squad = sample(session, "squads-47", "players/squads", team_ids={47: 145})
        assert squad == {
            "outcome": "ok",
            "records": 3,
            "inserted": 3,
            "rejected": [],
            "total_pages": 1,
        }
        assert sample(session, "coachs-47", "coachs")["inserted"] == 3
        empty = sample(session, "transfers-772", "transfers", 772)
        assert empty["outcome"] == "empty" and not empty["rejected"]
        records = session.scalars(select(PlayerTransfer)).all()
        assert len(records) == 23
        assert any(r.from_provider_team_id is None and r.to_team_id == 145 for r in records)
        assert any(r.to_provider_team_id is None for r in records)
        assert any(r.suspicious_date and r.transfer_date == "1926-02-01" for r in records)
        assert all(
            r.player_id > 0 and r.player_name and r.api_updated and r.type_text for r in records
        )
        assert {r.raw_sha256 for r in records} == {
            sha256(content("transfers-47")).hexdigest(),
            sha256(content("transfers-287")).hexdigest(),
        }
        squads = session.scalars(select(TeamSquadSnapshot)).all()
        assert all(r.team_id == 145 and r.row_kind == "player" and r.age > 0 for r in squads)
        assert {r.shirt_number for r in squads} == {39, 40, 46}
        assert all(r.position and r.player_name for r in squads)
        coaches = session.scalars(select(CoachTenure)).all()
        assert {r.coach_id for r in coaches} == {2424, 27686, 28389}
        assert {r.start_date for r in coaches} == {"2025-09-01", "2025-11-01"}
        assert all(r.end_date is None and r.team_id is None for r in coaches)


def test_replay_preserves_original_rows_and_unchanged_roster_references(db):
    with session_scope(db) as session:
        pairs = (
            ("transfers-47", "transfers", PlayerTransfer),
            ("coachs-47", "coachs", CoachTenure),
        )
        for fixture, endpoint, model in pairs:
            sample(session, fixture, endpoint, bootstrap=True)
            original = session.scalars(select(model).order_by(model.id)).first()
            columns = PEOPLE_COLUMNS[model.__tablename__]
            first = {c: getattr(original, c) for c in columns}
            same = sample(session, fixture, endpoint, bootstrap=True)
            then = sample(session, fixture, endpoint, at=CAPTURED + timedelta(days=7))
            assert same["inserted"] == then["inserted"] == 0
            session.refresh(original)
            updated = {c: getattr(original, c) for c in columns}
            assert updated.pop("last_captured_utc") == "2026-12-12T08:30:00.000000Z"
            first.pop("last_captured_utc")
            assert updated == first
        sample(session, "squads-47", "players/squads", bootstrap=True)
        assert sample(session, "squads-47", "players/squads")["inserted"] == 0
        unchanged = json.loads(content("squads-47"))
        unchanged["response"][0]["players"].reverse()
        for days in (7, 14):
            at = CAPTURED + timedelta(days=days)
            assert (
                sample(session, "squads-47", "players/squads", at=at, raw=encoded(unchanged))[
                    "inserted"
                ]
                == 1
            )
            assert sample(session, "squads-47", "players/squads", at=at)["inserted"] == 0
        roster = session.scalars(select(TeamSquadSnapshot).order_by(TeamSquadSnapshot.id)).all()
        assert [r.row_kind for r in roster] == ["player"] * 3 + ["unchanged"] * 2
        assert {r.snapshot_ref_utc for r in roster if r.row_kind == "unchanged"} == {
            roster[0].captured_utc
        }
        assert {r.content_sha256 for r in roster} == {roster[0].content_sha256}


@pytest.mark.parametrize(
    ("endpoint", "name", "bootstrap", "expected", "basis"),
    [
        ("transfers", "transfers-47", True, "2007-07-02T00:00:00Z", "transfer_date_backfill"),
        ("transfers", "transfers-47", False, CAPTURED, "captured"),
        ("coachs", "coachs-47", True, "2025-10-01T00:00:00Z", "coach_month_backfill"),
        ("coachs", "coachs-47", False, CAPTURED, "captured"),
        ("players/squads", "squads-47", True, CAPTURED, "captured"),
    ],
)
def test_time_rules_and_strict_asof(db, endpoint, name, bootstrap, expected, basis):
    clock = datetime.fromisoformat(expected) if isinstance(expected, str) else expected
    with session_scope(db) as session:
        raw = json.loads(content(name))
        if endpoint == "transfers":
            raw["response"] = raw["response"][:1]
            raw["results"] = 1
            raw["response"][0]["transfers"] = raw["response"][0]["transfers"][:1]
            raw["response"][0]["transfers"][0]["date"] = "2007-07-01"
        elif endpoint == "coachs":
            raw["response"] = raw["response"][:1]
            raw["response"][0]["career"][0]["start"] = "2025-09-01"
            raw["results"] = 1
        sample(session, name, endpoint, bootstrap=bootstrap, raw=encoded(raw))
        assert people_as_of(session, clock, endpoint=endpoint) == []
        assert people_as_of(session, clock - timedelta(microseconds=1), endpoint=endpoint) == []
        visible = people_as_of(session, clock + timedelta(microseconds=1), endpoint=endpoint)
        assert len(visible) == (3 if endpoint == "players/squads" else 1)
        assert all(datetime.fromisoformat(r["available_utc"]) == clock for r in visible)
        assert {r["availability_basis"] for r in visible} == {basis}


def test_history_that_starts_between_bootstrap_and_first_team_capture_uses_actual_evidence(db):
    with session_scope(db) as session:
        raw = json.loads(content("transfers-47"))
        raw["response"] = raw["response"][:1]
        raw["response"][0]["transfers"] = raw["response"][0]["transfers"][:1]
        raw["response"][0]["transfers"][0]["date"] = "2026-12-04"
        raw["results"] = 1
        sample(session, "transfers-47", "transfers", bootstrap=True, raw=encoded(raw))
        assert people_as_of(session, CAPTURED, endpoint="transfers") == []
        assert (
            people_as_of(session, CAPTURED + timedelta(seconds=1), endpoint="transfers")[0][
                "availability_basis"
            ]
            == "captured"
        )


def test_future_provider_update_and_coach_end_are_masked_at_historical_cutoff(db):
    with session_scope(db) as session:
        sample(session, "transfers-47", "transfers", bootstrap=True)
        raw = json.loads(content("coachs-47"))
        raw["response"] = raw["response"][:1]
        raw["results"] = 1
        career = raw["response"][0]["career"][0]
        career.update(start="2025-05-01", end="2025-11-01", team={"id": None, "name": "Unnamed ID"})
        sample(session, "coachs-47", "coachs", bootstrap=True, raw=encoded(raw))
        at = datetime(2025, 12, 1, tzinfo=UTC)
        visible = people_as_of(session, at)
        assert all(row["api_updated"] is None for row in visible["player_transfers"])
        (coach,) = visible["coach_tenures"]
        assert coach["provider_team_id"] is None and coach["provider_team_name"] == "Unnamed ID"
        assert coach["end_date"] is None and coach["end_available_utc"] is None
        (coach,) = people_as_of(session, at + timedelta(seconds=1), endpoint="coachs")
        assert coach["end_date"] == "2025-11-01"


def test_squad_bad_player_is_audited_and_conflicting_page_is_rejected(db):
    raw = json.loads(content("squads-47"))
    players = raw["response"][0]["players"]
    players.append(dict(players[0], id=True))
    with session_scope(db) as session:
        receipt = sample(session, "squads-47", "players/squads", raw=encoded(raw))
        assert receipt["outcome"] == "partial" and receipt["inserted"] == 3
        assert receipt["rejected"] == [
            {"record_key": "player:3", "reason": "invalid_player_id", "page": 1}
        ]
        players.append(dict(players[0], name="Conflict"))
        with pytest.raises(ValueError, match="球员重复"):
            sample(session, "squads-47", "players/squads", raw=encoded(raw))
        with pytest.raises(ValueError, match="球队或页码"):
            parse_people(raw, endpoint="players/squads", provider_team_id=772)
        assert session.scalar(select(func.count()).select_from(TeamSquadSnapshot)) == 3


def test_paginated_squads_are_one_complete_snapshot_at_latest_page_clock(db):
    fixture = json.loads(content("squads-47"))
    pages = []
    for number, player in enumerate(fixture["response"][0]["players"], 1):
        document = dict(
            fixture,
            paging={"current": number, "total": 3},
            response=[dict(fixture["response"][0], players=[player])],
        )
        raw = encoded(document)
        assert (
            people_page_count(raw, endpoint="players/squads", provider_team_id=47, page=number) == 3
        )
        pages.append(
            dict(
                raw=raw,
                page=number,
                raw_sha256=sha256(raw).hexdigest(),
                raw_location=f"page-{number}",
                captured_utc=CAPTURED + timedelta(seconds=number),
            )
        )
    with session_scope(db) as session:
        with pytest.raises(ValueError, match="分页不完整"):
            ingest_people_pages(session, pages[:2], endpoint="players/squads", provider_team_id=47)
        assert (
            ingest_people_pages(session, pages, endpoint="players/squads", provider_team_id=47)[
                "inserted"
            ]
            == 3
        )
        cutoff = CAPTURED + timedelta(seconds=3)
        assert people_as_of(session, cutoff, endpoint="players/squads") == []
        rows = people_as_of(session, cutoff + timedelta(microseconds=1), endpoint="players/squads")
        assert {r["raw_location"] for r in rows} == {"page-1", "page-2", "page-3"}


def test_additive_install_on_existing_database(db):
    with db.begin() as conn:
        for table in PEOPLE_COLUMNS:
            conn.exec_driver_sql(f"DROP TABLE {table}")
    with db.connect() as conn:
        before = set(conn.exec_driver_sql("SELECT name, sql FROM sqlite_master").all())
    migrate_people(db)
    migrate_people(db)
    assert PEOPLE_COLUMNS.keys() <= set(inspect(db).get_table_names())
    with db.connect() as conn:
        assert before <= set(conn.exec_driver_sql("SELECT name, sql FROM sqlite_master").all())
