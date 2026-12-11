"""Archived injury rows can be linked without changing their original evidence."""

import sqlite3
from datetime import date

import pandas as pd
import pytest

from test_injuries_archive import archived_injury_database as archived_injury_database
from test_injuries_archive import publish
from test_injuries_storage import CAPTURE, KICKOFF, document, ingest, rows
from test_injuries_storage import injury_database as injury_database
from test_injury_features import build
from test_stats_rows import LocalRelease
from test_t110_absence_pages import _seal
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.db import get_engine, session_scope
from zucai.injuries_storage import RELINK_AUDIT_NAME, relink_injuries
from zucai.models import ApifFixtureIndex, Match, Team
from zucai.predict.goal_pricing.absence_history import AbsenceHistory
from zucai.stats_rows import restore_rows


def _fixture(match_id="apif:100"):
    return dict(
        match_id=match_id, league="英超", home_id=1, away_id=2, kickoff_utc=pd.Timestamp(KICKOFF)
    )


def _prepare_direct(database, *, approved=True):
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            session.delete(session.get(ApifFixtureIndex, "100"))
            session.add(
                Match(
                    match_id="apif:100",
                    source="apif",
                    league="英超",
                    kickoff_utc=KICKOFF,
                    home_team_id=1,
                    away_team_id=2,
                    status="scheduled",
                )
            )
            if approved:
                for team in (1, 2):
                    session.get(Team, team).aliases = [f"apif:英超:team:{team}"]
    finally:
        engine.dispose()


def _history(database):
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            return AbsenceHistory.read(session, with_players=True)
    finally:
        engine.dispose()


def test_direct_binding_reaches_frozen_document_and_goal_pricing_reader(injury_database):
    _prepare_direct(injury_database)
    result = ingest(injury_database)
    assert (result["inserted"], result["unlinked"]) == (4, 0)
    assert {row["match_id"] for row in rows(injury_database)} == {"apif:100"}
    _seal(injury_database)
    history = _history(injury_database)
    players, feature = history.players(_fixture(), pd.Timestamp("2024-09-09T11:00:00Z"))
    assert players == ((10, 12), (20,))
    assert feature["home_absence"]["missing_n"] == 2
    assert feature["away_absence"]["missing_n"] == 1
    assert feature["home_absence"]["available_utc"] == pd.Timestamp(CAPTURE)
    assert (
        history.cells(_fixture(), pd.Timestamp(CAPTURE), mode="cutoff")["home_absence"]["missing_n"]
        is None
    )
    frozen = build(injury_database, match_id="apif:100")
    assert frozen["identity_path"] == "direct"
    assert frozen["home"]["missing_n"]["value"] == 2
    assert frozen["away"]["missing_n"]["value"] == 1


def test_direct_binding_rejects_wrong_provider_team(injury_database):
    _prepare_direct(injury_database)
    data = document()
    data["response"][0]["team"]["id"] = 99
    assert ingest(injury_database, data=data)["unlinked"] == 1
    unlinked = relink_injuries(injury_database)
    assert unlinked["unlinked_fixtures"] == 1
    assert unlinked["unlinked_by_reason"] == {"provider_team_id_not_in_fixture": 1}
    rejected = next(row for row in rows(injury_database) if row["provider_team_id"] == 99)
    assert (rejected["match_id"], rejected["team_id"], rejected["side"]) == (None, None, None)
    assert build(injury_database, match_id="apif:100")["home"]["missing_n"]["value"] is None


@pytest.mark.parametrize("direct", (True, False))
def test_relink_preserves_receipt_and_round_trips_history(
    archived_injury_database, tmp_path, direct
):
    db = archived_injury_database
    engine = get_engine(db)
    if direct:
        _prepare_direct(db, approved=False)
    else:
        with session_scope(engine) as session:
            index = session.get(ApifFixtureIndex, "100")
            original = {
                column.key: getattr(index, column.key) for column in index.__table__.columns
            }
            session.delete(index)
    assert ingest(db)["unlinked"] == 4
    release = LocalRelease(tmp_path / "release")
    old = publish(db, tmp_path / "out", release, "before")
    original_rows = {item["id"]: item for item in rows(db)}
    assert relink_injuries(db)["unlinked_fixtures"] == 1
    audit = db.parent / "state/audit" / RELINK_AUDIT_NAME
    unchanged_audit = audit.read_bytes()
    assert relink_injuries(db)["linked_rows"] == 0
    assert audit.read_bytes() == unchanged_audit
    with session_scope(engine) as session:
        if direct:
            for team in (1, 2):
                session.get(Team, team).aliases = [f"apif:英超:team:{team}"]
        else:
            session.add(ApifFixtureIndex(**original))
    engine.dispose()
    # Duplicate capture still retries the retained rows when identity improves.
    assert ingest(db)["relinked_rows"] == 4
    fixed = {item["id"]: item for item in rows(db)}
    match_id = "apif:100" if direct else "fd:target"
    assert {item["match_id"] for item in fixed.values()} == {match_id}
    changed_columns = {"match_id", "team_id", "side", "content_sha256"}
    for row_id, original_row in original_rows.items():
        assert {
            key for key in original_row if original_row[key] != fixed[row_id][key]
        } == changed_columns
    unchanged_audit = audit.read_bytes()
    assert relink_injuries(db)["linked_rows"] == 0
    assert audit.read_bytes() == unchanged_audit
    current = publish(db, tmp_path / "out", release, "after")
    assert current["injury_receipts"] == old["injury_receipts"]
    assert current["counts"]["match_injuries"] == old["counts"]["match_injuries"]
    archive = tmp_path / "archive"
    export_feeds(db, archive, date(2024, 9, 9), "relink")
    restored = tmp_path / "restored" / "feeds.db"
    restore_feeds(archive, restored)
    assert restore_rows(restored, archive, release=release)["match_injuries"] == 4
    assert {item["id"]: item for item in rows(restored)} == fixed
    assert (restored.parent / "state/audit" / RELINK_AUDIT_NAME).read_bytes() == unchanged_audit
    feature = _history(restored).cells(_fixture(match_id), pd.Timestamp(KICKOFF), mode="cutoff")
    assert feature["home_absence"]["missing_n"] == 2
    with sqlite3.connect(db) as sql:
        sql.execute("UPDATE match_injuries SET reason='unverified rewrite'")
    with pytest.raises(ValueError, match="ID 冲突"):
        publish(db, tmp_path / "out", release, "tamper")


def test_unusable_pregame_page_falls_back_only_for_historical_fit(injury_database):
    db = injury_database
    malformed = document()
    malformed["results"] += 1
    assert ingest(db, data=malformed)["invalid"]
    ingest(db, daily=False, captured="2024-09-15T12:00:00Z")
    _seal(db)
    history = _history(db)
    game = _fixture("fd:target")
    monday = pd.Timestamp("2024-09-16T12:00:00Z")
    assert not history.cells(game, monday, mode="training")["home_absence"]["listed"]
    accepted = history.cells(game, monday + pd.Timedelta(seconds=1), mode="training")
    assert accepted["home_absence"]["missing_n"] == 2
    assert accepted["home_absence"]["available_utc"] == monday
    assert accepted["home_absence"]["source"] == "backfilled"
    target = history.cells(game, monday + pd.Timedelta(seconds=1), mode="cutoff")
    assert target["home_absence"]["reason"] == "unusable"
    assert target["home_absence"]["missing_n"] is None
