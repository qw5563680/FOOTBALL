"""Read-only T199 counts at the same boundary as the published technical coverage."""

import json
import sqlite3

import responses

from test_stats_batch import batch as batch
from test_stats_batch import register, run
from test_t199_fd_split_identities import AT, _aliases, _game
from test_t199_fd_split_identities import database as database
from test_t199_fd_split_identities import two_clubs as two_clubs
from zucai import stats_identity
from zucai.db import get_engine, session_scope
from zucai.models import Team
from zucai.sources.fd_ingest import _append_audit


def _suspects(db, entries):
    path = db.parent / "state/audit/fd_suspected_duplicates.csv"
    rows = [
        dict(div_code=div, home=home, away=away, kickoff_utc=kickoff, row_number=i)
        for i, (div, home, away, kickoff) in enumerate(entries, start=1)
    ]
    _append_audit(path, rows)
    return path


def test_fd_split_pairs_count_both_sides_once_per_team_and_clear_after_merge(two_clubs):
    engine = get_engine(two_clubs)
    with session_scope(engine) as session:
        session.get(Team, 4).aliases = ["Pau FC", "Pau"]
        session.get(Team, 5).aliases = ["Toulouse FC"]
        session.add(_game("fd:shared", 7, 8, "2024-12-10T12:00:00Z"))
    engine.dispose()
    before = stats_identity.fd_coverage(two_clubs)
    assert before["fd_split_identities"] == {"pairs": 2, "matches": 4}
    assert before["fd_suspected_missing"] == {"matches": 0, "by_league": {}}
    assert stats_identity.reconcile_fd_aliases(two_clubs, "merge")["merged_teams"] == 2
    after = stats_identity.fd_coverage(two_clubs)
    assert after["fd_split_identities"] == {"pairs": 0, "matches": 0}


def test_missing_games_deduplicate_and_disappear_after_arrival(database, monkeypatch, tmp_path):
    _aliases(
        tmp_path, monkeypatch, {"法乙": {"Pau FC": dict(status="auto_verified", canonical="波城")}}
    )
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.get(Team, 3).aliases = ["Red Star FC"]
        session.add(_game("jc:verified", 3, 4, "2026-11-21T22:00:00Z"))
    engine.dispose()
    path = _suspects(
        database,
        [
            ("F2", "Red Star", "Pau FC", AT),
            ("F2", "Red  STAR", "Pau FC", "2026-11-21T19:00:00Z"),
            ("F2", "Pau FC", "Red Star", "2026-11-21T20:00:00Z"),
            ("F2", "Pau FC", "Red Star", "2026-11-21T19:00:00Z"),
        ],
    )
    before = path.read_bytes(), database.read_bytes()
    assert stats_identity.fd_coverage(database)["fd_suspected_missing"] == {
        "matches": 1,
        "by_league": {"法乙": 1},
    }
    assert (path.read_bytes(), database.read_bytes()) == before
    with session_scope(engine) as session:
        session.add(_game("fd:F2:20261121:pau-fc:red-star", 7, 3, "2026-11-21T19:00:00Z"))
    engine.dispose()
    assert stats_identity.fd_coverage(database)["fd_suspected_missing"] == {
        "matches": 0,
        "by_league": {},
    }


def test_strict_group_window_league_and_proposed_alias_do_not_hide_missing_games(
    database, tmp_path, monkeypatch
):
    _aliases(
        tmp_path,
        monkeypatch,
        {
            "法乙": {"Lyon": dict(status="proposed", canonical="红星")},
            "英冠": {"Lyon": dict(status="approved", canonical="红星")},
        },
    )
    _suspects(
        database,
        [
            ("F2", "Lyon", "Pau", AT),
            ("F2", "Lyon", "Pau", "2026-11-20T22:00:00Z"),
            ("E1", "Lyon", "Pau", AT),
            ("F2", "Lyon FC", "Pau", AT),
        ],
    )
    assert stats_identity.fd_coverage(database)["fd_suspected_missing"] == {
        "matches": 4,
        "by_league": {"法乙": 3, "英冠": 1},
    }


def test_match_id_after_utc_midnight_covers_both_reports_without_matching_team_names(database):
    _suspects(
        database,
        [
            ("F2", "Red Star", "Pau FC", "2026-11-19T23:30:00Z"),
            ("F2", "Red Star", "Pau FC", "2026-11-20T00:30:00Z"),
        ],
    )
    # FD is in the database on November 20 at 19:00, outside either time window.
    assert stats_identity.fd_coverage(database)["fd_suspected_missing"]["matches"] == 0


def test_split_excludes_existing_aliases_and_clubs_without_fd_matches(database):
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.get(Team, 4).aliases = ["Pau FC", "海牙"]
        session.get(Team, 7).aliases = ["Other"]
        session.add(_game("jc:unrelated", 1, 3))
    engine.dispose()
    assert stats_identity.fd_coverage(database)["fd_split_identities"] == {
        "pairs": 0,
        "matches": 0,
    }


def test_each_batch_saves_both_counts_beside_apif_and_refreshes_previous_values(batch):
    db, archive, *_ = batch
    path = _suspects(db, [("F2", "Missing", "Visitor", AT)])
    with responses.RequestsMock() as http:
        register(http, 102)
        register(http, 103)
        first = run(batch)
    saved = json.loads((archive / "state/stats_coverage.json").read_bytes())
    assert "split_identities" in saved
    assert saved["fd_split_identities"] == {"pairs": 0, "matches": 0}
    assert (
        saved["fd_suspected_missing"]
        == first["coverage"]["fd_suspected_missing"]
        == {
            "matches": 1,
            "by_league": {"法乙": 1},
        }
    )
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM matches WHERE source='fd'").fetchone() == (0,)
    path.unlink()
    again = run(batch, "second")
    assert again["requests"] == 0
    saved = json.loads((archive / "state/stats_coverage.json").read_bytes())
    assert saved["fd_suspected_missing"] == {"matches": 0, "by_league": {}}
