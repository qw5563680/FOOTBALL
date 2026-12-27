"""Rows that were valid when stored must not block every later restore of the archive."""

import sqlite3
from datetime import timedelta
from types import SimpleNamespace

import pytest

from test_stats_batch import NOW as BATCH_NOW
from test_stats_batch import batch as batch
from test_stats_direct_period import _collect
from test_stats_direct_period import direct_batch as direct_batch
from test_stats_rows import LocalRelease
from test_t139_missing_player_id import FIXTURE_ID, _fixture
from test_t139_missing_player_id import lineup_database as lineup_database
from test_t143_pregame import KICK, RAW
from test_t143_pregame import observe as observe
from test_t211_pregame_routes import IDS, NOW, direct, no_index
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.db import get_engine, session_scope
from zucai.models import Match, Result
from zucai.pregame_import import import_pending
from zucai.result_source_links import record_result_link
from zucai.sources.api_common import ApiGame
from zucai.sources.apif_ingest import import_apif_games
from zucai.sources.apif_stats import instant
from zucai.stats_direct import validate_direct_row
from zucai.stats_rows import publish_rows, restore_rows
from zucai.stats_schema import STATS_COLUMNS

VOID = ("PST", "CANC", "ABD")
APPROVED = dict(
    status="approved",
    approved_by="offline",
    approved_utc="2026-11-01T00:00:00Z",
    approval_pr="https://github.com/qw5563680/FOOTBALL/pull/1",
)


def _daily(archive, path, league, fixture, names, ids, status, seen, score=None, kickoff=None):
    """The daily collection has no technical rows: restore feeds, read one page, save."""
    restore_feeds(archive, path)
    with sqlite3.connect(path) as db:
        (stamp,) = db.execute(
            "SELECT kickoff_utc FROM matches WHERE match_id=?", (f"apif:{fixture}",)
        ).fetchone()
    game = ApiGame(
        "apif",
        fixture,
        "X",
        league,
        kickoff or instant(stamp),
        status,
        *names,
        *ids,
        score,
        score,
        "regular" if score else "missing",
    )
    engine = get_engine(path)
    with session_scope(engine) as session:
        report = import_apif_games(
            session,
            [game],
            seen=seen,
            assume=None,
            aliases={
                league: {
                    str(n): dict(APPROVED, name=x, canonical=x)
                    for n, x in zip(ids, names, strict=True)
                }
            },
            retain_results=True,
            origin_sha256="a" * 64,
        )
    engine.dispose()
    export_feeds(path, archive, seen.date(), "daily")
    return [row["outcome"] for row in report["outcomes"]]


def _restore(archive, path, release, match):
    restore_feeds(archive, path)
    restore_rows(path, archive, release=release)
    with sqlite3.connect(path) as db:
        (status,) = db.execute("SELECT status FROM matches WHERE match_id=?", (match,)).fetchone()
        return status, *(
            db.execute(f"SELECT count(*) FROM {table} WHERE match_id=?", (match,)).fetchone()[0]
            for table in ("match_stats", "match_lineups")
        )


@pytest.mark.parametrize("status", VOID)
def test_called_off_after_the_lineup_was_stored(tmp_path, lineup_database, observe, status):
    no_index(lineup_database, "scheduled")
    observe(45, RAW, games=[direct()])
    assert import_pending(lineup_database, observe.release, {}, NOW)["inserted"] == 39
    release = LocalRelease(tmp_path / "parts")
    publish_rows(
        lineup_database, tmp_path / "out", release=release, tag="stats-raw-202611", run_id="one"
    )
    archive = tmp_path / "archive"
    export_feeds(lineup_database, archive, NOW.date(), "one")
    match = f"apif:{FIXTURE_ID}"
    assert _restore(archive, tmp_path / "a/feeds.db", release, match) == ("scheduled", 0, 39)

    names = [_fixture()["teams"][side]["name"] for side in ("home", "away")]
    outcome = _daily(
        archive,
        tmp_path / "b/feeds.db",
        "挪超",
        int(FIXTURE_ID),
        names,
        IDS,
        status,
        KICK + timedelta(hours=3),
    )
    assert outcome == ["cancelled"]
    assert _restore(archive, tmp_path / "c/feeds.db", release, match) == ("cancelled", 0, 39)


@pytest.mark.parametrize("status", VOID)
def test_finished_match_is_voided_reinstated_and_rescheduled(direct_batch, tmp_path, status):
    (database, archive, release, _), _ = direct_batch
    _collect(direct_batch)
    before = _restore(archive, tmp_path / "a/feeds.db", release, "apif:201")
    assert before[0] == "finished" and min(before[1:]) > 0

    with sqlite3.connect(database) as db:
        names = [
            db.execute("SELECT name FROM teams WHERE id=?", (n,)).fetchone()[0] for n in (1, 2)
        ]
    new_date = BATCH_NOW + timedelta(days=10)
    for hours, answer, outcome, score, kickoff, stored in (
        (1, status, "cancelled", None, None, "cancelled"),
        (2, "FT", "corrected", (2, 0), None, "finished"),
        (3, status, "cancelled", None, None, "cancelled"),
        (4, "NS", "updated", None, new_date, "scheduled"),
    ):
        path = tmp_path / f"b{hours}/feeds.db"
        seen = BATCH_NOW + timedelta(hours=hours)
        page = (archive, path, "欧冠", 201, names, (1, 2), answer, seen, score)
        assert _daily(*page, kickoff=kickoff) == [outcome]
        with sqlite3.connect(path) as db:
            query = "SELECT home_goals,away_goals FROM results WHERE match_id='apif:201'"
            assert db.execute(query).fetchone() == score
        after = _restore(archive, tmp_path / f"c{hours}/feeds.db", release, "apif:201")
        assert after == (stored, *before[1:])


def test_linked_score_is_withdrawn_after_the_statistics(direct_batch, tmp_path):
    (database, archive, release, _), _ = direct_batch
    _collect(direct_batch)
    engine = get_engine(database)
    with session_scope(engine) as session:
        own = session.get(Match, "apif:201")
        fields = {k: getattr(own, k) for k in ("league", "home_team_id", "away_team_id")}
        sale = Match(
            match_id="jc:900",
            source="jc",
            jc_num="周三001",
            kickoff_utc=instant(own.kickoff_utc),
            status="finished",
            **fields,
        )
        session.add(sale)
        session.flush()
        session.add(Result(match_id="jc:900", home_goals=1, away_goals=0))
        session.flush()
        assert record_result_link(session, own, sale, BATCH_NOW)
        session.delete(session.get(Result, "apif:201"))
        own.status = "scheduled"
    engine.dispose()
    export_feeds(database, archive, BATCH_NOW.date(), "linked")
    before = _restore(archive, tmp_path / "a/feeds.db", release, "apif:201")
    assert before[0] == "scheduled" and min(before[1:]) > 0

    path = tmp_path / "b/feeds.db"
    restore_feeds(archive, path)
    with sqlite3.connect(path) as db:
        db.execute("DELETE FROM results WHERE match_id='jc:900'")
        db.execute("UPDATE matches SET status='cancelled' WHERE match_id='jc:900'")
    export_feeds(path, archive, BATCH_NOW.date(), "withdrawn")
    assert _restore(archive, tmp_path / "c/feeds.db", release, "apif:201") == before


@pytest.mark.parametrize("status", ["scheduled", "cancelled"])
def test_new_rows_still_need_a_finished_match(direct_batch, status):
    (database, *_), _ = direct_batch
    _collect(direct_batch)
    columns = STATS_COLUMNS["match_stats"]
    with sqlite3.connect(database) as db:
        values = db.execute(
            f"SELECT {','.join(columns)} FROM match_stats WHERE match_id='apif:201' LIMIT 1"
        ).fetchone()
    row = dict(zip(columns, values, strict=True))
    engine = get_engine(database)
    with session_scope(engine) as session:
        match = session.get(Match, "apif:201")
        validate_direct_row(session, row, match=match)
        stored = {k: getattr(match, k) for k in ("match_id", "source", "league", "kickoff_utc")}
        stored.update(home_team_id=match.home_team_id, away_team_id=match.away_team_id)
        with pytest.raises(ValueError, match="须附着已完赛"):
            validate_direct_row(session, row, match=SimpleNamespace(**stored, status=status))
    engine.dispose()
