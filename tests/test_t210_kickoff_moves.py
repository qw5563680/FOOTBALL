"""T210-3. Only offline observations and synthetic changes to existing fixtures."""

import hashlib
import json
import sqlite3
from dataclasses import replace
from datetime import date, timedelta

import pandas as pd
import pytest
from sqlalchemy import select

import test_apif_ingest as apif
import test_fdorg_ingest as fdorg
from test_fd_stats_links import ingest as ingest_fd
from test_fd_stats_links import setup as fd_setup
from test_injuries_storage import CAPTURE, KICKOFF, ingest, rows
from test_injuries_storage import injury_database as injury_database
from test_injury_features import build
from test_sfc_own_fixtures import KICKOFF as SFC_TIME
from test_sfc_own_fixtures import _collect, _fixture
from test_sfc_own_fixtures import session as sfc_session
from test_t63_result_identity import FIRST
from test_t63_result_identity import seed as identity_db
from test_t98_backup_collection import AT, MID, ROOT, offline_root
from test_t98_backup_collection import seed as backup_db
from test_t110_absence_pages import _seal
from test_t112_injury_features import change
from test_t164_players import _past_players
from test_t189_replay_roster import INCLUSIVE, _freeze
from zucai import cloud_feeds, jc_fixture_backup
from zucai.db import get_engine, init_db, session_scope, upsert_match
from zucai.identity_daily_gate import _relation_graph
from zucai.jc_fixture_backup import collect_backup, reconcile_excluded
from zucai.kickoff_moves import CLAIM_REFUSAL, MOVE_FILE, REFUSAL, export_moves, restore_moves
from zucai.models import ApifFixtureIndex, Match, MatchKickoffMove, Result, Team
from zucai.predict.goal_pricing import history
from zucai.predict.goal_pricing.absence_history import AbsenceHistory
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.result_source_identity import load_result_identities, record_result_identity
from zucai.result_source_links import load_result_links, record_result_link
from zucai.sources.apif_ingest import import_apif_games
from zucai.sources.apif_stats import instant
from zucai.sources.c500 import URL, C500JcRoot
from zucai.sources.fdorg_ingest import import_fdorg_games
from zucai.sources.results import GameResult, apply_result
from zucai.sources.sporttery import JcMatch, save_schedule
from zucai.stats_archive import check_injuries
from zucai.stats_match_identity import has_saved_linked_score, verified_match_groups
from zucai.web_research_targets import _verified_fixture_groups

__all__ = ["fd_setup", "identity_db", "backup_db", "sfc_session"]

OBSERVED = instant(CAPTURE)
START = instant(KICKOFF)
RAW = dict(raw_sha256="a" * 64, raw_location="synthetic.json")
TARGET = "fd:target"


def move(session, key, at, **other):
    return upsert_match(
        session,
        match_id=key,
        kickoff_utc=at,
        writer="jc_schedule",
        captured_utc=OBSERVED,
        **RAW,
        **other,
    )


def moves(session):
    return list(session.scalars(select(MatchKickoffMove).order_by(MatchKickoffMove.seq)))


def only(session, writer, captured):
    (change,) = moves(session)
    assert (change.seq, change.writer, instant(change.captured_utc)) == (1, writer, captured)
    assert (change.raw_sha256, change.raw_location) == tuple(RAW.values())
    assert change.applied == 1 and change.released_claims == []
    return change


@pytest.mark.parametrize("existing", [True, False])
@pytest.mark.parametrize("proof", [{}, dict(writer="jc_schedule"), dict(captured_utc=OBSERVED)])
def test_even_insert_and_same_time_require_evidence(injury_database, existing, proof):
    with session_scope(get_engine(injury_database)) as session:
        with pytest.raises(ValueError, match="writer"):
            upsert_match(
                session, match_id=TARGET if existing else "jc:new", kickoff_utc=START, **proof
            )
        assert not moves(session)


@pytest.mark.parametrize("steps", [(4,), (2, 4), (3, 4)])
def test_jc_index_compares_net_drift_each_time(injury_database, steps):
    with session_scope(get_engine(injury_database)) as session:
        match = session.get(Match, TARGET)
        item = JcMatch(
            "jc:10",
            START.date(),
            "周二001",
            "英超",
            session.get(Team, match.home_team_id).name,
            session.get(Team, match.away_team_id).name,
            START,
            [],
        )
        save_schedule(session, [item], OBSERVED, aliases={}, **RAW)
        index = session.get(ApifFixtureIndex, "100")
        index.match_id = item.match_id
        save_schedule(session, [item], OBSERVED, aliases={}, **RAW)
        assert not moves(session)
        for seq, hours in enumerate(steps, 1):
            new = START + timedelta(hours=hours)
            save_schedule(session, [replace(item, kickoff_utc=new)], OBSERVED, aliases={}, **RAW)
            changes = moves(session)
            assert len(changes) == seq
            change = changes[-1]
            assert change.writer == "jc_schedule" and change.raw_sha256 == RAW["raw_sha256"]
            assert change.raw_location == RAW["raw_location"]
            assert instant(change.captured_utc) == OBSERVED
            assert change.moved_index_fixtures == (["100"] if hours > 3 else [])
            assert instant(index.kickoff_utc) == (new if hours > 3 else START)
        (stamp,) = index.evidence["kickoff_history"]
        assert stamp == dict(
            previous_kickoff_utc="2024-09-10T12:00:00.000000Z",
            raw_sha256=RAW["raw_sha256"],
            captured_utc=change.captured_utc,
            basis="follow_match",
            match_id=item.match_id,
            seq=len(steps),
        )


def test_backup_only_inserts_then_reconcile_tracks_official_correction(backup_db, monkeypatch):
    offline_root(monkeypatch)
    inserted = []

    def observe(session, **fields):
        inserted.append(fields)
        return upsert_match(session, **fields)

    monkeypatch.setattr(jc_fixture_backup, "upsert_match", observe)
    collect_backup(backup_db, {"schedule_status": "failed"}, C500JcRoot(), at=AT)
    assert inserted and all(
        (r["writer"], r["captured_utc"], r["raw_sha256"], r["raw_location"])
        == ("jc_backup", AT, hashlib.sha256(ROOT).hexdigest(), URL)
        for r in inserted
    )
    inserted.clear()
    collect_backup(backup_db, {"schedule_status": "failed"}, C500JcRoot(), at=AT)
    assert not inserted
    with session_scope(get_engine(backup_db)) as session:
        stored = session.get(Match, MID)
        assert stored and not moves(session)
        proof = {
            k: getattr(stored, k)
            for k in ("league", "jc_num", "home_team_id", "away_team_id", "kickoff_utc")
        }
        proof.update(observed_utc=AT.isoformat(), raw_sha256="b" * 64)
        row = dict(
            match_id=MID,
            retained="0",
            home="萨索洛",
            away="佛罗伦萨",
            business_date=AT.date().isoformat(),
            matchStatus="Closed",
            sellStatus="0",
            **proof,
        )
        for hours in (0, 1):
            row["kickoff_utc"] = (
                instant(proof["kickoff_utc"]) + timedelta(hours=hours)
            ).isoformat()
            reconcile_excluded(session, [row], {MID: proof}, AT, **RAW)
            assert len(moves(session)) == hours
        only(session, "jc_backup_reconcile", AT)


def test_own_sfc_only_a_changed_list_writes(sfc_session):
    session = sfc_session
    _collect(session)
    _collect(session)
    assert not moves(session)
    _collect(session, _fixture(kickoff_utc=SFC_TIME + timedelta(hours=1)))
    (change,) = moves(session)
    assert (change.writer, change.raw_location, change.raw_sha256) == (
        "sfc_schedule",
        "fixture",
        "a" * 64,
    )
    assert instant(change.old_kickoff_utc) == SFC_TIME


@pytest.mark.parametrize(
    ("sample", "write", "status", "provider"),
    [(apif, import_apif_games, "NS", "apif"), (fdorg, import_fdorg_games, "TIMED", "fdorg")],
)
def test_provider_schedule_and_result_have_distinct_page_evidence(
    tmp_path, sample, write, status, provider
):
    engine = get_engine(tmp_path / "source.db")
    init_db(engine)
    with session_scope(engine) as session:
        session.add_all(Team(name=n) for n in ("北港", "东岸", "南川", "西山"))
        game = sample.game(status=status, full=None, half=None)

        def save(game, seen):
            result = write(
                session,
                [game],
                seen=seen,
                assume=None,
                aliases=sample.SAMPLE["aliases"],
                origin_sha256=RAW["raw_sha256"],
                origin_location=RAW["raw_location"],
            )
            assert result["rejected_rows"] == result["suspected_duplicates"] == 0

        when = sample.WHEN - timedelta(hours=2)
        save(game, when)
        save(game, when + timedelta(minutes=15))
        assert not moves(session)
        save(
            replace(game, kickoff_utc=sample.WHEN + timedelta(minutes=15)),
            when + timedelta(hours=1),
        )
        only(session, provider + "_schedule", when + timedelta(hours=1))
        save(sample.game(), sample.SEEN)
        _, result = moves(session)
        assert (result.writer, result.raw_sha256, result.raw_location) == (
            provider + "_result",
            *RAW.values(),
        )
        assert instant(result.captured_utc) == sample.SEEN


def test_result_rejects_large_finished_move_but_updates_other_fields(backup_db):
    with session_scope(get_engine(backup_db)) as session:
        game = GameResult(
            "jc:test",
            "意甲",
            "周二001",
            "萨索洛",
            "佛罗伦萨",
            START.date(),
            "finished",
            (2, 1),
            (0, 0),
            kickoff_utc=START,
            **RAW,
        )

        def save(hours):
            seen = START + timedelta(days=hours + 1)
            apply_result(session, replace(game, kickoff_utc=START + timedelta(hours=hours)), seen)
            return seen

        save(0)
        assert not moves(session)
        seen = save(1)
        only(session, "jc_result", seen)
        save(4)  # exactly three hours more
        checked = save(8)
        match = session.get(Match, game.match_id)
        assert instant(match.kickoff_utc) == START + timedelta(hours=4)
        assert instant(match.result_checked_utc) == checked
        assert [(m.seq, m.applied, m.reason) for m in moves(session)] == [
            (1, 1, ""),
            (2, 1, ""),
            (3, 0, REFUSAL),
        ]


def shift(database, hours):
    with session_scope(get_engine(database)) as session:
        move(session, TARGET, START + timedelta(hours=hours))


def read_both(database, cutoff=START):
    formal = build(database, as_of=cutoff)["home"]["missing_n"]
    with session_scope(get_engine(database)) as session:
        history_view = AbsenceHistory.read(session)
        game = session.get(Match, TARGET)
        row = dict(
            match_id=TARGET,
            league=game.league,
            home_id=game.home_team_id,
            away_id=game.away_team_id,
            kickoff_utc=pd.Timestamp(game.kickoff_utc),
        )
        history = history_view.cells(row, pd.Timestamp(cutoff), mode="cutoff")
    return formal, history["home_absence"]


@pytest.mark.parametrize("before", [True, False])
def test_retain_or_newly_link_old_page_unchanged(injury_database, before):
    database = injury_database
    if before:
        ingest(database)
        original = rows(database)
    shift(database, 4)
    if not before:
        ingest(database)
    else:
        assert rows(database) == original
    assert all(
        r["match_id"] == TARGET and instant(r["fixture_kickoff_utc"]) == START
        for r in rows(database)
    )
    with sqlite3.connect(database) as db:
        check_injuries(db)
    _seal(database)
    formal, history = read_both(database)
    assert formal["value"] == history["missing_n"] == 2
    assert instant(history["available_utc"]) == OBSERVED


@pytest.mark.parametrize("bad", ["side", "team", "missing", "unrelated"])
def test_old_time_is_not_blanket_permission(injury_database, bad):
    ingest(injury_database)
    _seal(injury_database)
    shift(injury_database, 4)
    with sqlite3.connect(injury_database) as db:
        if bad == "side":
            db.execute("UPDATE match_injuries SET side='away' WHERE side='home'")
        elif bad == "team":
            db.execute("UPDATE match_injuries SET team_id=3 WHERE side='home'")
        elif bad == "missing":
            db.execute("DELETE FROM match_kickoff_moves")
        else:
            db.execute(
                "UPDATE match_kickoff_moves SET old_kickoff_utc='2024-09-10T04:00:00.000000Z'"
            )
        with pytest.raises(ValueError, match="伤停"):
            check_injuries(db)
    formal, history = read_both(injury_database)
    assert formal["value"] is history["missing_n"] is None
    if bad in {"missing", "unrelated"}:
        assert formal["missing_reason"] == "read_time_kickoff_mismatch"
    assert history["reason"] == "unusable"


def test_moved_earlier_excludes_page_even_for_historical_usage(injury_database):
    ingest(injury_database, captured="2024-09-10T09:00:00Z")
    _seal(injury_database)
    shift(injury_database, -4)
    formal, history = read_both(injury_database)
    assert formal["value"] is history["missing_n"] is None
    assert build(injury_database, mode="backfill_replay")["home"]["missing_n"]["value"] is None


@pytest.mark.parametrize("minutes", [-240, -180, -15, -5, 0, 5, 180, 240])
def test_season_backfill_keeps_its_own_availability(injury_database, minutes):
    ingest(injury_database, daily=False, captured="2024-09-12T12:00:00Z")
    _seal(injury_database)
    kickoff = START + timedelta(minutes=minutes)
    with session_scope(get_engine(injury_database)) as session:
        move(session, TARGET, kickoff)
    formal = build(injury_database, mode="backfill_replay", as_of=kickoff)
    assert formal["home"]["missing_n"]["value"] == 2
    corpus = history.load_corpus(injury_database, with_absences=True)
    target = corpus.fixture(TARGET)
    monday = pd.Timestamp("2024-09-16T12:00:00Z")
    for view in (corpus._absences, corpus._absences.full):
        assert not view.cells(target, monday, mode="training")["home_absence"]["listed"]
        home = view.cells(target, monday + INCLUSIVE, mode="training")["home_absence"]
        assert (home["missing_n"], home["source"], home["available_utc"]) == (
            2,
            "backfilled",
            monday,
        )


@pytest.mark.parametrize("indexed", [False, True])
@pytest.mark.parametrize("hours", [-4, -2, 0, 2, 4])
def test_moved_fixture_freeze_and_replay_agree(injury_database, indexed, hours):
    _past_players(injury_database)
    if not indexed:
        change(injury_database, ApifFixtureIndex, "100")
    ingest(injury_database)
    _seal(injury_database)
    shift(injury_database, hours)
    at = pd.Timestamp(CAPTURE)
    daily = _freeze(injury_database, at)[TARGET]
    assert daily["identity_path"] == ("index" if indexed else "read_time")
    corpus = history.load_corpus(injury_database, with_absences=True)
    target = corpus.fixture(TARGET)
    archive = PlayerHistory.read(injury_database, full_metrics=True)._absences
    for view in (archive, archive.truncated(at + INCLUSIVE)):
        ids, replay = view.players(target, at + INCLUSIVE)
        assert ids == ((10, 12), (20,))
        assert replay == corpus._absences.full.cells(target, at + INCLUSIVE, mode="cutoff")
        for side, expected in (("home", 2), ("away", 1)):
            assert daily[side]["missing_n"] == replay[f"{side}_absence"]["missing_n"] == expected
    assert archive.truncated(at).players(target, at + INCLUSIVE)[0] == (None, None)


def test_unindexed_daily_capture_after_earlier_kickoff_is_not_replayed(injury_database):
    change(injury_database, ApifFixtureIndex, "100")
    captured = "2024-09-10T09:00:00Z"
    ingest(injury_database, captured=captured)
    _seal(injury_database)
    shift(injury_database, -4)
    at = pd.Timestamp(captured)
    assert _freeze(injury_database, at)[TARGET]["home"]["missing_n"] is None
    corpus = history.load_corpus(injury_database, with_absences=True)
    target = corpus.fixture(TARGET)
    view = corpus._absences.full
    for replay in (view, view.truncated(at + INCLUSIVE)):
        assert (
            replay.cells(target, at + INCLUSIVE, mode="cutoff")["home_absence"]["missing_n"] is None
        )


def test_frozen_db_has_no_change_table_and_stays_unchanged(injury_database):
    ingest(injury_database)
    _seal(injury_database)
    with sqlite3.connect(injury_database) as db:
        db.execute("DROP TABLE match_kickoff_moves")
        check_injuries(db)
        assert export_moves(db, injury_database.parent) is None
    original = injury_database.read_bytes()
    formal, history = read_both(injury_database)
    assert formal["value"] == history["missing_n"] == 2
    assert original == injury_database.read_bytes()


@pytest.mark.parametrize(
    "minutes,proven,active",
    [(15, True, True), (180, True, True), (240, True, False), (60, False, False), (0, False, True)],
)
def test_all_proof_readers_use_exact_old_instant_and_net_window(
    identity_db, minutes, proven, active, tmp_path
):
    database, engine = identity_db
    with session_scope(engine) as session:
        provider = session.get(Match, "apif:1")
        other = session.get(Match, "jc:1")
        original = instant(provider.kickoff_utc)
        other.status = "finished"
        session.add(Result(match_id=other.match_id, home_goals=2, away_goals=1))
        assert record_result_link(session, provider, other, instant(FIRST))
        assert record_result_identity(session, provider, instant(FIRST))
        new = original + timedelta(minutes=minutes)
        if proven:
            move(session, provider.match_id, new)
        else:
            provider.kickoff_utc = new
    if not proven:
        with sqlite3.connect(database) as db:
            db.execute("DROP TABLE match_kickoff_moves")
    with session_scope(engine) as session:
        assert bool(load_result_links(session)) == active
        assert bool(load_result_identities(session)) == active
    with sqlite3.connect(database) as db:
        assert has_saved_linked_score(db, "apif:1") == active
        matches = {r["match_id"]: r for r in records(db, "matches")}
        (link,) = records(db, "result_source_links")
    folder = tmp_path / "archive"
    meta = cloud_feeds.export_feeds(database, folder, date(2026, 11, 10), "123-1")
    link["provenance"] = {}
    eligible, _ = _relation_graph(dict(archive_root=str(folder), result_links=[link]), matches)
    assert bool(eligible) == active
    assert bool(_verified_fixture_groups(folder, meta, matches, instant(FIRST))) == active
    restored = tmp_path / "restored" / "feeds.db"
    cloud_feeds.restore_feeds(folder, restored)
    with session_scope(get_engine(restored)) as session:
        assert bool(load_result_links(session)) == active
        assert bool(load_result_identities(session)) == active
    if not proven:
        assert MOVE_FILE not in meta["files"] and not (folder / MOVE_FILE).exists()
        assert "match_kickoff_moves" not in meta


def records(db, name):
    cursor = db.execute(f"SELECT * FROM {name}")
    columns = [item[0] for item in cursor.description]
    return [dict(zip(columns, row, strict=True)) for row in cursor]


@pytest.mark.parametrize("minutes,active", [(60, True), (165, False)])
def test_proof_endpoints_must_still_be_within_three_hours(identity_db, tmp_path, minutes, active):
    from zucai.fd_stats_links import _attach_result_groups

    database, engine = identity_db
    with session_scope(engine) as session:
        provider = session.get(Match, "apif:1")
        jc = session.get(Match, "jc:1")
        original = instant(provider.kickoff_utc)
        jc.kickoff_utc = original - timedelta(hours=2)
        jc.status = "finished"
        session.add(Result(match_id=jc.match_id, home_goals=1, away_goals=0))
        session.flush()
        session.refresh(jc)
        assert record_result_link(session, provider, jc, instant(FIRST))
        assert record_result_identity(session, provider, instant(FIRST))
        move(session, provider.match_id, original + timedelta(minutes=minutes))
        assert bool(load_result_links(session)) == active
        assert bool(verified_match_groups(session)) == active
        assert provider.match_id in load_result_identities(session)
    with sqlite3.connect(database) as db:
        assert has_saved_linked_score(db, "apif:1") == active
        matches = {r["match_id"]: r for r in records(db, "matches")}
        (link,) = records(db, "result_source_links")
        _attach_result_groups(db, list(matches.values()))
        assert ("jc:1" in matches["apif:1"]["result_group"]) == active
    folder = tmp_path / "archive"
    meta = cloud_feeds.export_feeds(database, folder, date(2026, 11, 10), "123-1")
    link["provenance"] = {}
    eligible, _ = _relation_graph(dict(archive_root=str(folder), result_links=[link]), matches)
    assert bool(eligible) == active
    assert bool(_verified_fixture_groups(folder, meta, matches, instant(FIRST))) == active


def test_alternating_refused_times_are_recorded_once_each(fd_setup):
    database, _, _ = fd_setup
    with session_scope(get_engine(database)) as session:
        original = instant(session.get(Match, "jc:1").kickoff_utc)
        for hours, count in [(4, 1), (4, 1), (5, 2), (4, 2), (5, 2)]:
            seen = OBSERVED + timedelta(hours=hours)
            move(session, "jc:1", original + timedelta(hours=hours), result_checked_utc=seen)
            assert len(moves(session)) == count
            assert instant(session.get(Match, "jc:1").result_checked_utc) == seen
        move(session, "jc:1", original + timedelta(hours=1))
        assert [
            (m.seq, m.applied, instant(m.new_kickoff_utc) - original) for m in moves(session)
        ] == [
            (1, 0, timedelta(hours=4)),
            (2, 0, timedelta(hours=5)),
            (3, 1, timedelta(hours=1)),
        ]


@pytest.mark.parametrize("source,away", [("jc", 3), ("fdorg", 2)])
def test_fd_does_not_count_departed_neighbours(fd_setup, source, away):
    path, _, _ = fd_setup
    assert ingest_fd(fd_setup)["inserted"] == 16
    with session_scope(get_engine(path)) as session:
        jc = session.get(Match, "jc:1")
        session.add(Result(match_id=jc.match_id, home_goals=1, away_goals=1))
        kickoff = instant(jc.kickoff_utc)
        other = Match(
            match_id=source + ":10",
            source=source,
            league=jc.league,
            home_team_id=1,
            away_team_id=away,
            kickoff_utc=kickoff,
        )
        session.add(other)
        session.flush()
        if source == "fdorg":
            assert record_result_link(session, other, jc, instant(FIRST))
        move(session, other.match_id, kickoff - timedelta(hours=4))
    with sqlite3.connect(path) as db:
        cloud_feeds.check_db(db)


@pytest.mark.parametrize("minutes", [15, 180, -180])
def test_fd_target_may_move_within_window(fd_setup, minutes):
    path, _, _ = fd_setup
    assert ingest_fd(fd_setup)["inserted"] == 16
    with session_scope(get_engine(path)) as session:
        jc = session.get(Match, "jc:1")
        session.add(Result(match_id=jc.match_id, home_goals=1, away_goals=1))
        move(session, jc.match_id, instant(jc.kickoff_utc) + timedelta(minutes=minutes))
    with sqlite3.connect(path) as db:
        cloud_feeds.check_db(db)


@pytest.mark.parametrize("key", ["jc:1", "fdorg:10"])
def test_fd_twins_keep_technical_link_when_either_side_moves(fd_setup, key):
    path, _, _ = fd_setup
    assert ingest_fd(fd_setup)["inserted"] == 16
    with session_scope(get_engine(path)) as session:
        jc = session.get(Match, "jc:1")
        session.add(Result(match_id=jc.match_id, home_goals=1, away_goals=1))
        kickoff = instant(jc.kickoff_utc)
        twin = Match(
            match_id="fdorg:10",
            source="fdorg",
            league=jc.league,
            home_team_id=1,
            away_team_id=2,
            kickoff_utc=kickoff,
        )
        session.add(twin)
        session.flush()
        record_result_link(session, twin, jc, instant(FIRST))
        move(session, key, kickoff + timedelta(minutes=15))
    with sqlite3.connect(path) as db:
        cloud_feeds.check_db(db)


def test_fd_window_also_includes_applied_old_kickoffs(fd_setup):
    path, _, _ = fd_setup
    assert ingest_fd(fd_setup)["inserted"] == 16
    with session_scope(get_engine(path)) as session:
        jc = session.get(Match, "jc:1")
        session.add(Result(match_id=jc.match_id, home_goals=1, away_goals=1))
        original = instant(jc.kickoff_utc)
        move(session, "jc:1", original + timedelta(hours=2))
        move(session, "jc:1", original + timedelta(hours=5))
    with sqlite3.connect(path) as db:
        cloud_feeds.check_db(db)
        db.execute("DELETE FROM match_kickoff_moves")
        with pytest.raises(ValueError, match="FD"):
            cloud_feeds.check_db(db)


def test_archive_retains_deleted_id_and_recovers_bytes(identity_db, tmp_path):
    database, engine = identity_db
    with session_scope(engine) as session:
        for key in ("fdorg:1", "jc:1"):
            move(session, key, START)
            move(session, key, START + timedelta(minutes=1))
        session.delete(session.get(Match, "fdorg:1"))
    archive = tmp_path / "archive"
    meta = cloud_feeds.export_feeds(database, archive, date(2026, 11, 10), "123-1")
    assert meta["match_kickoff_moves"]["count"] == 4
    output = tmp_path / "new" / "feeds.db"
    cloud_feeds.restore_feeds(archive, output)
    with sqlite3.connect(output) as db:
        assert export_moves(db, tmp_path / "copy") == meta["match_kickoff_moves"]
        assert (tmp_path / "copy" / MOVE_FILE).read_bytes() == (archive / MOVE_FILE).read_bytes()
    with (archive / MOVE_FILE).open("ab") as stream:
        stream.write(b" ")
    with pytest.raises(ValueError, match="校验失败"):
        cloud_feeds.restore_feeds(archive, tmp_path / "invalid.db")


@pytest.mark.parametrize(
    "field,bad",
    [
        ("seq", 3),
        ("old_kickoff_utc", "2020-01-01T00:00:00.000000Z"),
        ("new_kickoff_utc", "2020-01-01T00:00:00.000000Z"),
        ("applied", 2),
        ("raw_sha256", "bad"),
        ("writer", ""),
    ],
)
def test_export_and_restore_validate_even_with_matching_digest(identity_db, tmp_path, field, bad):
    database, engine = identity_db
    with session_scope(engine) as session:
        move(session, "jc:1", START)
        move(session, "jc:1", START + timedelta(minutes=1))
    with sqlite3.connect(database) as db:
        block = export_moves(db, tmp_path)
        target = tmp_path / MOVE_FILE
        db.execute("PRAGMA ignore_check_constraints=ON")
        db.execute(f"UPDATE match_kickoff_moves SET {field}=? WHERE seq=2", (bad,))
        with pytest.raises(ValueError, match="改期"):
            export_moves(db, tmp_path / "bad")
        db.execute("DELETE FROM match_kickoff_moves")
        lines = [json.loads(line) for line in target.read_bytes().splitlines()]
        lines[-1][block["columns"].index(field)] = bad
        target.write_text("".join(json.dumps(line) + "\n" for line in lines))
        meta = {
            "match_kickoff_moves": block,
            "files": {MOVE_FILE: hashlib.sha256(target.read_bytes()).hexdigest()},
        }
        with pytest.raises(ValueError, match="改期"):
            restore_moves(db, tmp_path, meta)
        assert records(db, "match_kickoff_moves") == []


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("released_claims", '["fd:2"]'),
        ("released_claims", '["jc:2","jc:2"]'),
        ("applied", 0),
        ("reason", "未经核对的拒绝原因"),
        ("old_kickoff_utc", "same"),
    ],
)
def test_invalid_release_status_only_or_reason(identity_db, tmp_path, field, value):
    database, engine = identity_db
    with session_scope(engine) as s:
        move(s, "jc:1", START)
    with sqlite3.connect(database) as db:
        if value == "same":
            db.execute(
                "UPDATE match_kickoff_moves SET old_kickoff_utc=new_kickoff_utc,"
                "old_status=new_status"
            )
        elif field == "reason":
            db.execute("UPDATE match_kickoff_moves SET applied=0,reason=?", (value,))
        elif field == "applied":
            db.execute(
                """UPDATE match_kickoff_moves SET applied=0,reason=?,released_claims='["jc:2"]'""",
                (CLAIM_REFUSAL,),
            )
        else:
            db.execute("UPDATE match_kickoff_moves SET released_claims=?", (value,))
        with pytest.raises(ValueError, match="改期"):
            export_moves(db, tmp_path)


def test_direct_injury_survives_rescheduled_apif_row(injury_database):
    from test_t181_injuries import _prepare_direct

    _prepare_direct(injury_database)
    ingest(injury_database)
    original = rows(injury_database)
    assert {r["match_id"] for r in original} == {"apif:100"}
    with session_scope(get_engine(injury_database)) as s:
        new = instant(KICKOFF) + timedelta(days=2)
        game = apif.game(
            provider_match_id=100,
            league="英超",
            home_provider_id=1,
            away_provider_id=2,
            kickoff_utc=new,
            status="NS",
        )
        aliases = {
            "英超": {str(k): dict(canonical=s.get(Team, k).name, status="approved") for k in (1, 2)}
        }
        result = apif.ingest(s, game, mapping=aliases, seen=instant(KICKOFF))
        assert result["updated"] == 1, result
        assert instant(s.get(Match, "apif:100").kickoff_utc) == new
    assert rows(injury_database) == original
    with sqlite3.connect(injury_database) as db:
        check_injuries(db)
