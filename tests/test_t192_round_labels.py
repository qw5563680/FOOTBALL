"""Schedule facts from offline API samples, the importer, feeds and training reader."""

import csv
import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest
from sqlalchemy import select

import test_apif_ingest as apif
import test_fdorg_ingest as fdorg
from test_apif_ingest import db as db
from test_fdorg_source import fixture
from test_t157_motivation import ZONE, match, result
from test_t194_season_refresh import _page
from zucai.cloud_feeds import archive_info, export_feeds, restore_feeds
from zucai.db import session_scope
from zucai.match_rounds import RoundTargets, store_rounds
from zucai.models import ApifFixtureIndex, MatchRound
from zucai.predict.goal_pricing.known_schedule import (
    CupResultHistory,
    MotivationSchedule,
    _round_order,
    fdorg_round,
    read_schedule_rounds,
)
from zucai.round_archive import ROUND_FILE
from zucai.round_backfill import SOURCES, backfill_rounds, main
from zucai.sources.api_football import ApiFootball
from zucai.sources.football_data_org import FootballDataOrg

SHA = "a" * 64


def test_parsers_optional_round_and_day():
    doc = _page()
    source = ApiFootball()
    org = FootballDataOrg()
    try:
        for raw, want in ((" Round 3 ", "Round 3"), ([], None), ("  ", None), (None, None)):
            doc["response"][0]["league"]["round"] = raw
            (game,) = source.parse(json.dumps(doc).encode())
            assert (game.round_label, game.matchday) == (want, None)
        season = json.loads(fixture("season"))
        season["matches"][0].update(stage="LAST_16", matchday=8)
        season["matches"][1].update(stage={}, matchday=True)
        games = org.parse(json.dumps(season).encode())
        assert (games[0].round_label, games[0].matchday) == ("LAST_16", 8)
        assert all((g.round_label, g.matchday) == (None, None) for g in games[1:])
    finally:
        source.session.close()
        org.session.close()


@pytest.mark.parametrize(
    ("module", "target"), [(apif, None), (apif, "fd:other"), (fdorg, "jc:other"), (fdorg, None)]
)
def test_ingest_first_seen_and_changed_round_audits(db, module, target):
    key = target or module.KEY
    with session_scope(db) as s:
        if target:
            module.seed(s, target)
        game = module.game(round_label="FINAL")
        module.ingest(s, game)
        row = s.scalars(select(MatchRound)).one()
        assert row.match_id == key and row.provider_match_id == module.KEY
        assert row.via == ("import_target" if target else "own_row")
    with session_scope(db) as s:
        module.ingest(s, game, seen=module.SEEN + timedelta(hours=1))
        first = s.get(MatchRound, (key, game.provider))
        assert datetime.fromisoformat(first.captured_utc) == module.SEEN
    with session_scope(db) as s:
        module.ingest(s, module.game(round_label="LAST_16"), seen=module.SEEN + timedelta(hours=2))
        store_rounds(s, [(game, f"{game.provider}:22", key)], module.SEEN, SHA, None)
        row = s.get(MatchRound, (key, game.provider))
        assert row.round_label == "LAST_16" and row.provider_match_id == module.KEY
    audit = Path(db.url.database).parent / f"state/audit/{game.provider}_round_changes.csv"
    with audit.open(encoding="utf-8", newline="") as stream:
        changes = list(csv.DictReader(stream))
    assert [r["reason"] for r in changes] == ["轮次变更", "同一行两个编号"]
    assert changes[0]["old_round"] == "FINAL" and changes[0]["round_label"] == "LAST_16"


def _raw(root, name, *labels):
    path = root / f"state/catalogue/offline/backfill/api-football/2026-11-01/fixtures_{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = _page()
    doc["response"] = []
    for fid, label in labels:
        row = _page(number=fid)["response"][0]
        row["league"]["round"] = label
        doc["response"].append(row)
    doc["results"] = len(labels)
    path.write_text(json.dumps(doc))
    return path


def _indexed(s):
    s.add(
        ApifFixtureIndex(
            provider_fixture_id="91001",
            match_id=apif.KEY,
            league="日职",
            provider_league_id=98,
            season=2026,
            kickoff_utc=apif.WHEN,
            home_provider_id=551,
            away_provider_id=552,
            home_team_id=1,
            away_team_id=2,
            captured_utc=apif.SEEN,
            raw_sha256=SHA,
            raw_location="sample",
            parser_version="v1",
            evidence={"fixture": {"league": {"round": "Round 2"}}},
        )
    )


def test_backfill_four_paths_no_guessing_conflicting_and_bad_files(db, monkeypatch, capsys):
    path = Path(db.url.database)
    with session_scope(db) as s:
        for key, other in [
            (apif.KEY, "fd:there"),
            ("jc:here", apif.KEY),
            ("fd:there", None),
            ("fd:copy", None),
            ("fd:similar", None),
            ("apif:42", None),
        ]:
            apif.seed(s, key, counterpart=other)
        _indexed(s)
        con = s.connection().connection.driver_connection
        con.execute(
            "INSERT INTO result_source_links VALUES (?,?,?,'日职',1,2,?,?)",
            (
                apif.KEY,
                "fd:copy",
                apif.SEEN.isoformat(),
                apif.WHEN.isoformat(),
                apif.WHEN.isoformat(),
            ),
        )
        assert RoundTargets(con).resolve("fd:copy") == {
            apif.KEY: "result_link",
            "fd:copy": "own_row",
        }
    raw = _raw(path.parent, "one", (91001, "Round 3"), (42, "Final"))
    _raw(path.parent, "two", (42, "Semi-finals"))
    _raw(path.parent, "bad").write_bytes(b"not-json")
    monkeypatch.setattr("sys.argv", ["round_backfill", "--database", str(path)])
    main()
    result = json.loads(capsys.readouterr().out)
    assert result["inserted"] == 4 and result["unreadable"] == 1
    audit = (path.parent / SOURCES).read_text()
    assert "原件写法冲突 apif:42" in audit and "读不开" in audit
    with session_scope(db) as s:
        actual = {r.match_id: r.via for r in s.scalars(select(MatchRound))}
        assert actual == {
            apif.KEY: "own_row",
            "fd:there": "counterpart",
            "jc:here": "points_here",
            "fd:copy": "result_link",
        }
        assert read_schedule_rounds(s)[apif.KEY] == "Round 2"
    before = path.read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", Mock(side_effect=AssertionError))
        assert backfill_rounds(path) == dict(files=0, inserted=0)
    assert path.read_bytes() == before and (path.parent / SOURCES).read_text() == audit
    raw.write_text(raw.read_text().replace("Round 3", "Round 4"))
    assert backfill_rounds(path)["inserted"] == 0
    with session_scope(db) as s:
        assert s.get(MatchRound, (apif.KEY, "apif")).round_label == "Round 3"


def test_precedence_archive_restore_and_cleanup(db, tmp_path, caplog):
    path = Path(db.url.database)
    with session_scope(db) as s:
        apif.seed(s, apif.KEY)
    old = tmp_path / "legacy"
    export_feeds(path, old, apif.SEEN.date(), "old")
    with session_scope(db) as s:
        game = fdorg.game(round_label="GROUP_STAGE", matchday=2)
        store_rounds(s, [(game, fdorg.KEY, apif.KEY)], apif.SEEN, SHA, None)
        assert read_schedule_rounds(s)[apif.KEY] == "Group Stage - 2"
        store_rounds(
            s, [(apif.game(round_label="Round 1"), apif.KEY, apif.KEY)], apif.SEEN, SHA, None
        )
        assert read_schedule_rounds(s)[apif.KEY] == "Round 1"
        _indexed(s)
        s.flush()
        assert read_schedule_rounds(s)[apif.KEY] == "Round 2"
        assert "轮次不一致" in caplog.text
        s.delete(s.scalars(select(ApifFixtureIndex)).one())
    audits = (SOURCES, "state/audit/apif_round_changes.csv", "state/audit/fdorg_round_changes.csv")
    for name in audits:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"sample\n")
    archive = tmp_path / "new"
    new = tmp_path / "restored/data.db"
    export_feeds(path, archive, apif.SEEN.date(), "new")
    assert archive_info(archive)["match_rounds"]["count"] == 2
    restore_feeds(archive, new)

    def table(db):
        with sqlite3.connect(db) as con:
            return con.execute("SELECT * FROM match_rounds ORDER BY provider").fetchall()

    assert table(new) == table(path)
    for name in audits:
        assert (new.parent / name).read_bytes() == b"sample\n"
    manifest = archive / "feed_manifest.json"
    meta = json.loads(manifest.read_bytes())
    meta["match_rounds"]["count"] += 1
    manifest.write_text(json.dumps(meta))
    with pytest.raises(ValueError, match="行数"):
        restore_feeds(archive, new)
    assert table(new) == table(path)
    (archive / ROUND_FILE).write_bytes(b"changed")
    with pytest.raises(ValueError, match="校验"):
        archive_info(archive)
    restore_feeds(old, new)
    assert not table(new) and not any((new.parent / name).exists() for name in audits)


@pytest.mark.parametrize(
    ("stage", "day", "expected"),
    [
        ("REGULAR_SEASON", 7, "Regular Season - 7"),
        ("REGULAR_SEASON", None, "REGULAR_SEASON"),
        ("LEAGUE_STAGE", 8, "League Stage - 8"),
        ("LEAGUE_STAGE", None, "League Stage"),
        ("GROUP_STAGE", 1, "Group Stage - 1"),
        ("GROUP_STAGE", None, "Group Stage"),
        ("PLAYOFFS", None, "Knockout Round Play-offs"),
        ("LAST_64", 1, "Round of 64"),
        ("LAST_32", None, "Round of 32"),
        ("LAST_16", None, "Round of 16"),
        ("QUARTER_FINALS", None, "Quarter-finals"),
        ("SEMI_FINALS", None, "Semi-finals"),
        ("THIRD_PLACE", None, "3rd Place Final"),
        ("FINAL", None, "Final"),
        ("QUALIFICATION_ROUND_1", 1, "QUALIFICATION_ROUND_1"),
    ],
)
def test_stages(stage, day, expected):
    assert fdorg_round(stage, day) == expected


@pytest.mark.parametrize(
    ("label", "rank"),
    [
        ("Extra Preliminary Round", -7),
        ("Preliminary Round", -6),
        ("1st Preliminary Round", -6),
        ("2nd Preliminary Round", -5),
        ("1st Round Qualifying", -4),
        ("2nd Round Qualifying", -3),
        ("3rd Round Qualifying", -2),
        ("4th Round Qualifying", -1),
        ("1st Qualifying Round", 11),
        ("2nd Qualifying Round", 12),
        ("3rd Qualifying Round", 13),
        ("Playoff Round", 100),
        ("Knockout Round Play-offs", 99),
        ("1/256-finals", 198),
        ("1/128-finals", 199),
        ("32nd Finals", 201),
        ("32th Finals", 201),
        ("16th Finals", 202),
        ("8th Finals", 203),
        ("Round of 16 Replay", 203),
        ("1st Qualifying Round Replays", 11),
        ("Group North - 1", 51),
        ("Southern - 4", 54),
        ("Group A - 3", 53),
        ("League Stage - 8", 58),
        ("Round 3", 3),
        ("3rd Round", 3),
        ("Play-offs", 100),
        ("Round of 32", 202),
        ("Last 32", 202),
        ("Round of 16", 203),
        ("Quarter-finals", 204),
        ("Semi-finals", 205),
        ("Final", 206),
        ("PLAYOFF_ROUND_1", None),
        (None, None),
    ],
)
def test_order(label, rank):
    assert _round_order(label) == rank


@pytest.mark.parametrize(
    ("league", "last", "playoff_label"),
    [
        ("欧冠", "League Stage - 8", "Knockout Round Play-offs"),
        ("欧冠", "League Stage - 8", "Round of 32"),
        ("欧罗巴", "League Phase - 8", "Round of 32"),
        ("欧协联", "League Stage - 6", "Round of 32"),
        ("欧冠", "LEAGUE PHASE - 8", "Last 32"),
    ],
)
def test_league_stage_not_eliminated_on_others_playoff(league, last, playoff_label):
    group = result(match("g", 1, league, 1, 2, last), 1, 0)
    playoff = result(match("p", 2, league, 3, 4, playoff_label), 2, 0)
    later = result(match("r", 5, league, 3, 5, "Round of 16"), 0, 0)
    row = match("goal", 9, "测试联赛", 1, 6)
    games = [group, playoff, later]
    cups = CupResultHistory(games, MotivationSchedule([*games, row], ZONE))
    assert cups.context(row, "home", "2026-09-04T00:00Z")["europe"] is None
    assert cups.context(row, "home", row["kickoff_utc"])["europe"] == 0


@pytest.mark.parametrize(
    ("league", "last", "later", "kind"),
    [
        ("欧罗巴", "Group A - 6", "Round of 32", "europe"),
        ("欧罗巴", "Group Stage - 6", "Last 32", "europe"),
        ("欧冠", "Round of 32", "Round of 16", "europe"),
        ("德国杯", "Round of 64", "Round of 32", "domestic_cup"),
        ("德国杯", "League Stage - 8", "Round of 32", "domestic_cup"),
    ],
)
def test_knockout_progress_still_proves_elimination(league, last, later, kind):
    loss = result(match("loss", 1, league, 1, 2, last), 0, 1)
    other = result(match("other", 3, league, 3, 4, later), 1, 0)
    row = match("goal", 9, "测试联赛", 1, 6)
    cups = CupResultHistory([loss, other], MotivationSchedule([loss, other, row], ZONE))
    assert cups.context(row, "home", row["kickoff_utc"])[kind] == 0


def test_daily_command_includes_new_round_proof_in_same_export(tmp_path, monkeypatch):
    import responses

    from test_cloud_feeds import mock_calendar, mock_result_day, run_cloud_sync, seed_cloud_archive
    from zucai import cloud_feeds

    archive = seed_cloud_archive(tmp_path)
    original = cloud_feeds.collect_jc

    def collect(database, *args, **kwargs):
        _raw(database.parent, "new", (91001, "Round 3"))
        return original(database, *args, **kwargs)

    monkeypatch.setattr(cloud_feeds, "collect_jc", collect)
    with responses.RequestsMock() as api:
        mock_calendar(api)
        for day, fid in (("2026-10-30", 4), ("2026-10-31", 5), ("2026-11-01", 7)):
            mock_result_day(api, day, [{"matchId": fid}])
        run_cloud_sync(monkeypatch, tmp_path / "run", archive, "2026-11-01")
    meta = archive_info(archive)
    assert SOURCES in meta["files"]
    assert "无已记录关联" in (archive / SOURCES).read_text()
