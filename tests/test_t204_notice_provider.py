"""Offline cross-competition checks for in-place SFC notice renames."""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime

import pytest

from test_injuries_storage import ingest, rows
from test_injuries_storage import injury_database as injury_database
from test_stats_rows import LocalRelease, publish
from test_t175_sfc_approvals import CANONICAL, LEAGUE, PROVIDER_ID, _apply
from test_t175_sfc_approvals import database as database
from test_t175_sfc_approvals import review as review
from test_t181_injuries import _prepare_direct
from zucai import identity_trial
from zucai.aliases_snapshot import observed_games
from zucai.cloud_people_probe import sample_teams
from zucai.db import get_engine, session_scope
from zucai.national_team_scope import RENAMED_NATIONAL_PREFIX
from zucai.sfc_notice_approvals import RENAMED_PREFIX
from zucai.stats_archive import check_stats
from zucai.stats_direct import direct_teams
from zucai.stats_people_queue import people_teams
from zucai.stats_schedule import match_units, plan

NOW = datetime(2026, 11, 25, tzinfo=UTC)
MARK = RENAMED_PREFIX + PROVIDER_ID
OTHER = "英超"
GAME = "apif:900011"


@pytest.fixture
def direct(database):
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("UPDATE teams SET name='apif:team:89003' WHERE id=3")
        db.execute("UPDATE matches SET league=? WHERE match_id=?", (OTHER, GAME))
        db.execute(
            "UPDATE match_stats SET provider_fixture_id='900011', match_id=?, side='home',"
            "parser_version='test+t139-direct:2026' WHERE team_id=1",
            (GAME,),
        )
        assert check_stats(db)
    return database


def _readers(path, league=OTHER, aliases=None):
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        data = dict(
            teams=[dict(r) for r in db.execute("SELECT * FROM teams")],
            matches=[
                dict(r)
                for r in db.execute(
                    "SELECT m.*, h.name home, a.name away "
                    "FROM matches m JOIN teams h ON m.home_team_id=h.id "
                    "JOIN teams a ON m.away_team_id=a.id WHERE m.match_id=?",
                    (GAME,),
                )
            ],
            audits=dict(rejected_rows=[], suspected_duplicates=[], identity_matches=[]),
        )
    (proposal,) = observed_games(data, aliases or {})
    probe = next(r.team_id for r in sample_teams(path, NOW) if r.category == league)
    engine = get_engine(path)
    try:
        with session_scope(engine) as session:
            actual = direct_teams(session).provider_id(1, league)
    finally:
        engine.dispose()
    return actual, int(proposal["home_provider_id"] or 0) or None, probe


def test_real_notice_rename_preserves_cross_league_rows_and_queues(
    direct, review, tmp_path, monkeypatch
):
    key = int(PROVIDER_ID)
    assert _readers(direct) == (key,) * 3
    release = LocalRelease(tmp_path / "assets")
    block = publish(direct, tmp_path / "out", release)
    monkeypatch.setattr(identity_trial, "ReleaseStore", lambda: release)
    assert _apply(direct, review)["status"] == "complete"
    assert _readers(direct) == (key,) * 3
    with closing(sqlite3.connect(direct)) as db, db:
        assert db.execute("SELECT name FROM teams WHERE id=1").fetchone() == (CANONICAL,)
        assert check_stats(db)
        db.execute("DELETE FROM match_stats")
    identity_trial.verify_merge_restore(direct, block)
    assert release.downloads
    engine = get_engine(direct)
    try:
        with session_scope(engine) as session:
            assert direct_teams(session).sides(1, 2, LEAGUE) == (key, 89002)
            assert direct_teams(session).sides(1, 3, OTHER) == (key, 89003)
            # Only the other competition may supply a current people observation.
            session.connection().exec_driver_sql(
                "UPDATE matches SET status='cancelled' WHERE league=?", (LEAGUE,)
            )
            teams, _ = people_teams(session, NOW, aliases={})
            assert key in {team.provider_id for team in teams}
    finally:
        engine.dispose()
    selected = plan("39", "2026", "statistics", NOW)
    ((unit, context),) = match_units(direct, selected, NOW, daily=True)
    assert unit["match_id"] == GAME and context["teams"]["home"]["id"] == key


def test_renamed_club_injury_attaches_without_a_new_league_binding(injury_database):
    _prepare_direct(injury_database)
    with closing(sqlite3.connect(injury_database)) as db, db:
        db.execute(
            "UPDATE teams SET aliases=? WHERE id=1",
            (json.dumps([RENAMED_PREFIX + "1", "apif:欧罗巴:team:1"]),),
        )
    assert ingest(injury_database)["unlinked"] == 0
    assert {r["match_id"] for r in rows(injury_database)} == {"apif:100"}


@pytest.mark.parametrize(
    "name,tokens,league",
    [
        ("apif:team:89001", [], OTHER),
        (CANONICAL, ["apif:英超:team:89001"], OTHER),
        (CANONICAL, [RENAMED_NATIONAL_PREFIX + PROVIDER_ID], "欧国联"),
        (CANONICAL, [MARK, "apif:英超:team:89001"], OTHER),
    ],
)
def test_three_readers_agree_on_existing_identity(direct, name, tokens, league):
    with closing(sqlite3.connect(direct)) as db, db:
        db.execute("UPDATE teams SET name=?,aliases=? WHERE id=1", (name, json.dumps(tokens)))
        db.execute("UPDATE matches SET league=? WHERE match_id=?", (league, GAME))
    assert _readers(direct, league) == (int(PROVIDER_ID),) * 3


@pytest.mark.parametrize(
    "tokens,duplicate",
    [
        ([MARK], True),
        ([MARK, "apif:英超:team:89009"], False),
        ([MARK, RENAMED_PREFIX + "11"], False),
        *[
            ([RENAMED_PREFIX + bad, "apif:英超:team:89001"], False)
            for bad in ("", "0", "01", "-1", "1.5", "四")
        ],
    ],
)
def test_invalid_notice_cannot_be_rescued_by_other_evidence(direct, tokens, duplicate):
    with closing(sqlite3.connect(direct)) as db, db:
        db.execute("UPDATE teams SET name=?,aliases=? WHERE id=1", (CANONICAL, json.dumps(tokens)))
        if duplicate:
            db.execute("INSERT INTO teams VALUES (77,'无比赛的另一队',?)", (json.dumps([MARK]),))
    reverse = {OTHER: {PROVIDER_ID: dict(status="approved", canonical=CANONICAL)}}
    assert _readers(direct, aliases=reverse) == (None,) * 3
    with closing(sqlite3.connect(direct)) as db, pytest.raises(ValueError, match="直连技术数据"):
        check_stats(db)


def test_same_provider_on_both_sides_is_not_a_match(direct):
    with closing(sqlite3.connect(direct)) as db, db:
        db.execute(
            "UPDATE teams SET name=?,aliases=? WHERE id=1",
            (CANONICAL, json.dumps([RENAMED_PREFIX + "89003"])),
        )
        with pytest.raises(ValueError, match="缺少一致的供应商身份"):
            check_stats(db)


def test_shard_trial_reports_actual_failure_and_both_clubs(direct, tmp_path, monkeypatch, caplog):
    release = LocalRelease(tmp_path / "assets")
    block = publish(direct, tmp_path / "out", release)
    monkeypatch.setattr(identity_trial, "ReleaseStore", lambda: release)
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    with closing(sqlite3.connect(direct)) as db, db:
        db.execute("DELETE FROM match_stats")
        db.execute(
            "UPDATE teams SET name=?,aliases=? WHERE id=1",
            (CANONICAL, json.dumps([MARK, "apif:英超:team:99"])),
        )
    before = direct.read_bytes()
    with pytest.raises(ValueError, match=identity_trial.REJECTED) as caught:
        identity_trial.verify_merge_restore(direct, block)
    assert direct.read_bytes() == before
    for text in (summary.read_text(), caplog.text):
        for token in (
            "ValueError",
            "直连技术数据缺少一致的供应商身份",
            "match_stats",
            GAME,
            OTHER,
            CANONICAL,
            "apif:team:89003",
            "| 1 |",
            "| 3 |",
        ):
            assert token in text
    assert isinstance(caught.value.__cause__, ValueError)


def test_inline_trial_stops_after_first_twenty_invalid_rows(direct, tmp_path, monkeypatch, caplog):
    with closing(sqlite3.connect(direct)) as db, db:
        db.row_factory = sqlite3.Row
        sample = dict(db.execute("SELECT * FROM match_stats").fetchone())
        assert sample.pop("id") == 1
        for n in range(2, 24):
            sample.update(record_key=f"sample-{n}")
            db.execute(
                f"INSERT INTO match_stats ({','.join(sample)}) VALUES "
                f"({','.join('?' for _ in sample)})",
                tuple(sample.values()),
            )
        # The first and third rows still pass. The cap counts failures, not visits.
        db.execute("UPDATE match_stats SET raw_sha256=? WHERE id NOT IN (1,3)", ("g" * 64,))
        db.execute("UPDATE teams SET name='北|岸<竞技>' WHERE id=1")
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    with pytest.raises(ValueError, match=identity_trial.REJECTED):
        identity_trial.verify_merge_restore(direct, {"version": 1})
    for text in summary.read_text(), caplog.text:
        assert "技术数据原件哈希无效" in text
        lines = [line for line in text.splitlines() if line.startswith("| match_stats |")]
        assert len(lines) == 20
        assert all("北&#124;岸&lt;竞技&gt;" in line for line in lines)
        assert [int(line.split("|")[2]) for line in lines] == [2, *range(4, 23)]


def test_failure_before_check_stats_preserves_match_context(direct, tmp_path, monkeypatch):
    release = LocalRelease(tmp_path / "assets")
    block = publish(direct, tmp_path / "out", release)
    monkeypatch.setattr(identity_trial, "ReleaseStore", lambda: release)
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    with closing(sqlite3.connect(direct)) as db, db:
        db.execute("DELETE FROM match_stats")
        db.execute("UPDATE matches SET league='意甲' WHERE match_id=?", (GAME,))
    with pytest.raises(ValueError, match=identity_trial.REJECTED):
        identity_trial.verify_merge_restore(direct, block)
    text = summary.read_text()
    assert "技术数据分片联赛、供应商赛季或身份校验失败" in text
    assert GAME in text and "意甲" in text and "match_stats" in text


def test_national_marker_alone_never_identifies_a_club(direct):
    with closing(sqlite3.connect(direct)) as db, db:
        db.execute(
            "UPDATE teams SET name=?,aliases=? WHERE id=1",
            (CANONICAL, json.dumps([RENAMED_NATIONAL_PREFIX + PROVIDER_ID])),
        )
    assert _readers(direct) == (None,) * 3


def test_probe_index_cannot_override_notice_conflict(direct):
    with closing(sqlite3.connect(direct)) as db, db:
        db.execute("UPDATE teams SET name=?,aliases=? WHERE id=1", (CANONICAL, json.dumps([MARK])))
        db.execute(
            "INSERT INTO apif_fixture_index (provider_fixture_id,provider,endpoint,"
            "match_id,league,provider_league_id,season,kickoff_utc,home_provider_id,"
            "away_provider_id,home_team_id,away_team_id,captured_utc,availability_basis,"
            "raw_sha256,raw_location,parser_version,evidence,version) "
            "SELECT '900011','apif','fixtures',match_id,league,39,2026,kickoff_utc,999,"
            "89003,1,3,kickoff_utc,'backfilled',?,'offline','test','{}',1 FROM matches "
            "WHERE match_id=?",
            ("a" * 64, GAME),
        )
    assert _readers(direct) == (int(PROVIDER_ID), int(PROVIDER_ID), None)
