"""A match played again on another day must not reuse what was captured the first time."""

import json
import sqlite3
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest
import responses

from test_stats_batch import NOW as FIRST
from test_stats_batch import batch as batch
from test_stats_direct_period import direct_batch as direct_batch
from test_t139_missing_player_id import FIXTURE_ID
from test_t139_missing_player_id import lineup_database as lineup_database
from test_t143_pregame import KICK, RAW
from test_t143_pregame import observe as observe
from test_t211_pregame_routes import NOW, direct, no_index
from test_t246_stored_direct_rows import _daily, _restore
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.db import get_engine, session_scope
from zucai.predict.goal_pricing.history import HistoryCorpus
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.pregame_import import complete_lineups, import_pending
from zucai.sources.api_football import API
from zucai.sources.apif_stats import instant
from zucai.stats_batch import collect_batch
from zucai.stats_cursor import empty_cursor
from zucai.stats_schedule import due, plan, record, requeue_moved_fixtures, unit
from zucai.stats_scope import DETAILS

PLAYED = datetime(2026, 11, 1, 19, tzinfo=UTC)
AGAIN = PLAYED + timedelta(days=10)


def _top_up(box, path, now, *, second=False):
    archive, release, client, sample = box
    asked = []

    def reply(request):
        ids = request.params["ids"].split("-")
        asked.extend(ids)
        data = deepcopy(sample)
        data["response"] = [r for r in data["response"] if str(r["fixture"]["id"]) in ids]
        for row in data["response"]:
            if row["fixture"]["id"] == 201:
                row["league"]["season"] = 2026
                row["fixture"]["date"] = (AGAIN if second else PLAYED).isoformat()
            if second:  # One new value and one blank; the others equal the first edition's.
                home, away = (side["statistics"][0] for side in row["statistics"])
                home["value"], away["value"] = 11, None
        data.update(parameters={"ids": "-".join(ids)}, results=len(data["response"]))
        return 200, {}, json.dumps(data)

    client.clock[0] = now
    restore_feeds(archive, path)
    with responses.RequestsMock(assert_all_requests_are_fired=False) as http:
        http.add_callback(responses.GET, API + "/fixtures", callback=reply)
        report = collect_batch(
            path,
            archive,
            plan("2", "2025,2026", ",".join(DETAILS), now),
            release=release,
            run_id=now.strftime("run-%d-%H"),
            now=now,
            daily=True,
            client_factory=client,
            fixture_batch_charge=1,
        )
    assert not report.get("archive_failed"), report
    assert report.get("moved_fixture_units", 0) == (len(DETAILS) if second else 0)
    return asked


@pytest.fixture
def played_again(direct_batch, tmp_path):
    """Stored after the first kickoff, then abandoned, re-arranged and finished anew."""
    (database, archive, release, client), sample = direct_batch
    with sqlite3.connect(database) as db:
        stamp = PLAYED.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        db.execute("UPDATE matches SET kickoff_utc=? WHERE match_id='apif:201'", (stamp,))
    export_feeds(database, archive, FIRST.date(), "temporary")
    box = archive, release, client, sample
    assert "201" in _top_up(box, tmp_path / "first/feeds.db", FIRST)
    with sqlite3.connect(database) as db:
        names = [
            db.execute("SELECT name FROM teams WHERE id=?", (n,)).fetchone()[0] for n in (1, 2)
        ]
    for step, (status, kickoff, score, seen) in enumerate(
        (
            ("ABD", None, None, FIRST + timedelta(hours=6)),
            ("NS", AGAIN, None, FIRST + timedelta(days=1)),
            ("FT", None, (3, 0), AGAIN + timedelta(hours=4)),
        )
    ):
        page = archive, tmp_path / f"day{step}/feeds.db", "欧冠", 201, names, (1, 2), status, seen
        _daily(*page, score, kickoff=kickoff)
    return box


def _version(path, version):
    with sqlite3.connect(path) as db:
        return {
            (table, side, key): (raw, value, captured)
            for table in ("match_stats", "match_events", "match_lineups")
            for side, key, raw, value, captured in db.execute(
                f"SELECT side,record_key,raw_value,value,captured_utc FROM {table} "
                "WHERE match_id='apif:201' AND version=?",
                (version,),
            )
        }


def test_second_edition_is_asked_and_read_on_its_own(played_again, tmp_path):
    archive, release, *_ = played_again
    _restore(archive, tmp_path / "a/feeds.db", release, "apif:201")
    first = _version(tmp_path / "a/feeds.db", 1)
    now = AGAIN + timedelta(hours=6)
    assert _top_up(played_again, tmp_path / "b/feeds.db", now, second=True) == ["201"]
    path = tmp_path / "c/feeds.db"
    _restore(archive, path, release, "apif:201")
    assert _version(path, 1) == first
    second = _version(path, 2)
    assert second.keys() == first.keys()
    assert all(instant(seen) == now for _, _, seen in second.values())
    new_blanks = [
        value
        for k, (raw, value, _) in second.items()
        if k[0] == "match_stats" and raw in (None, "null") and first[k][1] is not None
    ]
    assert new_blanks and all(value is None for value in new_blanks)

    engine = get_engine(path)
    with session_scope(engine) as session:
        corpus = HistoryCorpus(session)
        for used in (corpus._statistics, corpus._coaches):
            assert used["apif:201"]
            assert {item.captured for item in used["apif:201"]} == {now}
    engine.dispose()
    players = PlayerHistory.read(path, with_absences=False, full_metrics=True)
    for side in ("home", "away"):
        assert {row.captured for row in players._records["apif:201", side]} == {now}

    assert not _top_up(played_again, tmp_path / "d/feeds.db", now + timedelta(hours=8))


def test_old_rows_are_not_read_before_the_new_answer(played_again, tmp_path):
    archive, release, *_ = played_again
    path = tmp_path / "a/feeds.db"
    _restore(archive, path, release, "apif:201")
    players = PlayerHistory.read(path, with_absences=False, full_metrics=True)
    assert not [
        row for key, rows in players._records.items() if key[0] == "apif:201" for row in rows
    ]
    engine = get_engine(path)
    with session_scope(engine) as session:
        assert not HistoryCorpus(session)._coaches["apif:201"]
    engine.dispose()


@pytest.mark.parametrize(
    ("moved", "kept"),
    [
        (timedelta(hours=2), True),
        (timedelta(hours=2, minutes=15), True),
        (timedelta(days=2), False),
    ],
)
def test_pregame_lineup_counts_only_near_its_kickoff(lineup_database, observe, moved, kept):
    no_index(lineup_database, "scheduled")
    observe(45, RAW, games=[direct()])
    import_pending(lineup_database, observe.release, {}, NOW)
    with sqlite3.connect(lineup_database) as db:
        assert FIXTURE_ID in complete_lineups(db, lineup_database)
        stamp = (KICK + moved).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        db.execute("UPDATE matches SET kickoff_utc=?", (stamp,))
        db.commit()
        assert (FIXTURE_ID in complete_lineups(db, lineup_database)) is kept


def test_only_team_history_excludes_the_exact_three_hour_boundary(played_again, tmp_path):
    archive, release, *_ = played_again
    path = tmp_path / "boundary/feeds.db"
    _restore(archive, path, release, "apif:201")
    with sqlite3.connect(path) as db:
        captured = db.execute(
            "SELECT captured_utc FROM match_lineups WHERE match_id='apif:201' LIMIT 1"
        ).fetchone()[0]
        kickoff = instant(captured) + timedelta(hours=3)
        db.execute(
            "UPDATE matches SET kickoff_utc=? WHERE match_id='apif:201'",
            (kickoff.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),),
        )
    engine = get_engine(path)
    with session_scope(engine) as session:
        assert not HistoryCorpus(session)._coaches["apif:201"]
    engine.dispose()
    players = PlayerHistory.read(path, with_absences=False, full_metrics=True)
    assert players._records["apif:201", "home"]


def test_requeue_only_old_detail_attempts_and_clear_all_retry_state():
    cursor = empty_cursor()
    cutoff = AGAIN - timedelta(hours=3)

    def attempt(endpoint, when, *, phase="history", outcome="ok", match="apif:201"):
        row = unit(endpoint, 2, 2026, "201", league="欧冠", phase=phase, match_id=match)
        record(cursor, row, outcome, when, requested=True, received=True, batched=True)
        return row

    attempt("statistics", cutoff)
    attempt("lineups", cutoff + timedelta(seconds=1))
    attempt("players", PLAYED, match="apif:202")
    attempt("injuries", PLAYED)
    attempt("lineups", PLAYED, phase="pregame", outcome="missed")
    unchanged = deepcopy(cursor["records"])
    old = attempt("events", cutoff - timedelta(microseconds=1), outcome="empty")
    assert not due(old, cursor, AGAIN)
    assert requeue_moved_fixtures(cursor, {"apif:201": AGAIN}) == 1
    assert cursor["records"] == {
        **unchanged,
        old["key"]: dict(
            unit=old,
            outcome="pending",
            reason="KICKOFF_MOVED",
            attempts=0,
            received=False,
            rejected_rows=0,
        ),
    }
    assert due(old, cursor, AGAIN)
    assert requeue_moved_fixtures(cursor, {"apif:201": AGAIN}) == 0
