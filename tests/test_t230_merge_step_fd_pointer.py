"""T230 exercises both merge routes on the synthetic T41 and T68 databases."""

import sqlite3

import pytest

from test_reconcile_jc import SAMPLE, add_copy, audit, inventory
from test_reconcile_jc import make_database as make_database
from test_t68_scoped_reconcile import invoke
from test_t68_scoped_reconcile import scoped_db as scoped_db
from zucai.db import get_engine, session_scope
from zucai.models import Match, Team
from zucai.sources.apif_reconcile import reconcile

PAIR = SAMPLE["pairs"][0]
API = f"apif:{PAIR['api_id']}"
JC = PAIR["jc_id"]
FD = "fd:elsewhere"
OCCUPIED = "同场比赛已有其他来源占用"


@pytest.fixture
def provider():
    return "apif"


@pytest.fixture
def ordinary(make_database):
    db = make_database()
    engine = get_engine(db)
    with session_scope(engine) as session:
        opponent = session.get(Team, PAIR["home"])
        opponent.aliases.append(f"apif:{PAIR['league']}:team:999")
        session.get(Match, JC).counterpart_id = FD
    engine.dispose()
    return db


def _check_pair(db, api, jc, teams):
    with sqlite3.connect(db) as con:
        assert (
            con.execute(
                "SELECT home_team_id,away_team_id FROM matches WHERE match_id=?", (api,)
            ).fetchone()
            == teams
        )
        assert con.execute(
            "SELECT provider_match_id,counterpart_id FROM result_source_links"
        ).fetchall() == [(api, jc)]
        assert con.execute(
            "SELECT counterpart_id FROM matches WHERE match_id=?", (jc,)
        ).fetchone() == (FD,)
        assert con.execute("SELECT 1 FROM matches WHERE match_id=?", (FD,)).fetchone() is None


def test_missing_fd_row_keeps_pointer_and_records_proof_once(ordinary):
    report = reconcile(ordinary, "first")
    assert report["rekeyed_matches"] == 1
    (row,) = audit(ordinary, "apif_identity_merges")
    assert row["reason"] == "merged_and_linked"
    _check_pair(ordinary, API, JC, (PAIR["home"], PAIR["canonical_id"]))
    frozen = inventory(ordinary)
    assert reconcile(ordinary, "repeat")["rekeyed_matches"] == 0
    assert inventory(ordinary) == frozen


def _refused(db, reason):
    before = db.read_bytes()
    report = reconcile(db, "conflict")
    assert report["skipped_conflicts"] == 1 and report["rekeyed_matches"] == 0
    (row,) = audit(db, "apif_identity_merges")
    assert row["reason"] == reason
    assert db.read_bytes() == before


def test_fd_row_outside_window_still_occupies_pointer(ordinary):
    engine = get_engine(ordinary)
    with session_scope(engine) as session:
        add_copy(session, session.get(Match, JC), FD, kickoff_utc=SAMPLE["historical_utc"])
    engine.dispose()
    _refused(ordinary, OCCUPIED)


@pytest.mark.parametrize("pointer", ["apif:other", "fdorg:other"])
def test_other_jc_pointers_still_block_the_move(ordinary, pointer):
    with sqlite3.connect(ordinary) as con:
        con.execute("UPDATE matches SET counterpart_id=? WHERE match_id=?", (pointer, JC))
    _refused(ordinary, OCCUPIED)


def test_missing_fd_row_on_provider_still_blocks_the_move(ordinary):
    with sqlite3.connect(ordinary) as con:
        con.execute("UPDATE matches SET counterpart_id=? WHERE match_id=?", ("fd:other", API))
    _refused(ordinary, OCCUPIED)


@pytest.mark.parametrize("both", [False, True])
def test_legacy_kickoff_rolls_back_ordinary_move(ordinary, both):
    with sqlite3.connect(ordinary) as con:
        con.execute(
            "UPDATE matches SET kickoff_utc=? WHERE match_id=? OR ?",
            (SAMPLE["kickoff_utc"], JC, both),
        )
    _refused(ordinary, "赛果关联观察与当前已存比赛快照不符")


def test_scoped_move_keeps_fd_pointer_and_reports_pending_link(scoped_db):
    db, _ = scoped_db
    with sqlite3.connect(db) as con:
        con.execute(
            "UPDATE matches SET kickoff_utc=replace(kickoff_utc, 'Z', '.000000Z') "
            "WHERE league='沙职'"
        )
        con.execute("UPDATE matches SET counterpart_id=? WHERE match_id='jc:10'", (FD,))
    report = invoke(scoped_db)
    assert report["rekeyed_matches"] == 1
    assert report["linked"] == 0
    assert [(row["match_id"], row["reason"]) for row in report["pending_links"]] == [
        ("apif:10", "jc 行已有不同 counterpart")
    ]
    _check_pair(db, "apif:10", "jc:10", (1, 2))
