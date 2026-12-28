"""T218-1: offline fixture pages, both archive formats and both injury readers."""

import ast
import csv
import hashlib
import json
import logging
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

import test_apif_ingest as apif
from test_apif_ingest import db as db
from test_injuries_storage import KICKOFF, ingest, rows
from test_injuries_storage import injury_database as injury_database
from test_stats_rows import LocalRelease
from test_t110_absence_pages import _seal
from test_t139_missing_player_id import lineup_database as lineup_database
from test_t143_pregame import observe as observe
from test_t148_injury_scope import _build, _retag, _save_page
from test_t192_round_labels import _raw
from test_t194_season_refresh import _page
from test_t210_kickoff_moves import read_both, shift
from test_t211_pregame_routes import GAME, NOW, RAW, direct, no_index, projection, save
from zucai import nations, round_archive, stats_scope
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.db import get_engine, init_db, session_scope
from zucai.injuries_identity import direct_injury_binding
from zucai.injuries_storage import ingest_injuries
from zucai.match_rounds import CHANGE_FIELDS, session_seasons, store_rounds, stored_seasons
from zucai.models import Match, MatchRound
from zucai.predict.goal_pricing.absence_history import AbsenceHistory
from zucai.pregame_import import import_pending
from zucai.pregame_schedule import schedule
from zucai.round_archive import ROUND_FILE
from zucai.round_backfill import backfill_rounds
from zucai.sources.api_football import ApiFootball
from zucai.stats_archive import check_injuries
from zucai.stats_direct import (
    DirectArchiveIdentity,
    direct_context,
    direct_teams,
    validate_pregame_context,
)
from zucai.stats_rows import publish_rows, restore_rows
from zucai.stats_schedule import _detail_fixtures, fixture_season_region

AUDIT = "state/audit/apif_round_changes.csv"
KEY = apif.KEY
STAMP = "2026-09-30T00:00:00.000000Z"
V1 = [
    "match_id",
    "provider",
    "provider_match_id",
    "round_label",
    "matchday",
    "via",
    "captured_utc",
    "origin_sha256",
]


def _round(match=KEY, provider=KEY, season=2025):
    return MatchRound(
        match_id=match,
        provider="apif",
        provider_match_id=provider,
        round_label="R",
        via="own_row" if match == provider else "points_here",
        captured_utc=STAMP,
        season=season,
    )


def test_parser_only_takes_integer_page_season():
    source = ApiFootball()
    try:
        for raw, want in [(2026, 2026), ("2026", None), (None, None), (True, None)]:
            page = _page()
            page["response"][0]["league"]["season"] = raw
            (game,) = source.parse(json.dumps(page).encode())
            assert game.season == want
    finally:
        source.session.close()


def test_capture_first_fill_later_change_and_old_page(db, tmp_path):
    with session_scope(db) as s:
        apif.ingest(s, apif.game(round_label="R"))
        assert session_seasons(s) == {}
        apif.ingest(s, apif.game(round_label="R", season=2025), seen=apif.SEEN + timedelta(hours=1))
        row = s.get(MatchRound, (KEY, "apif"))
        assert row.season == 2025 and datetime.fromisoformat(row.captured_utc) == apif.SEEN
        assert session_seasons(s)[KEY] == 2025
    assert not (tmp_path / AUDIT).exists()
    with session_scope(db) as s:
        for h, year in [(3, 2026), (2, 2024), (4, None)]:
            apif.ingest(
                s, apif.game(round_label="R", season=year), seen=apif.SEEN + timedelta(hours=h)
            )
        assert session_seasons(s)[KEY] == 2026
    with (tmp_path / AUDIT).open() as f:
        audit = csv.DictReader(f)
        assert audit.fieldnames == list(CHANGE_FIELDS)
        assert [r["reason"] for r in audit] == [
            "赛季变更 2025→2026",
            "较早观察，赛季变更 2026→2024",
        ]


def test_wrong_league_and_unlabelled_page_do_not_set_season(db, tmp_path):
    with session_scope(db) as s:
        apif.ingest(s, apif.game(season=2025))
        assert s.get(MatchRound, (KEY, "apif")) is None
        store_rounds(
            s,
            [(apif.game(league="英超", round_label="R", season=2025), KEY, KEY)],
            apif.SEEN,
            None,
            None,
        )
        assert not session_seasons(s)
    assert "赛事不符" in (tmp_path / AUDIT).read_text()


def test_same_league_mismatch_is_audited_only_when_creating_the_round(db, tmp_path):
    game = apif.game(league="英超", round_label="R", season=2025)
    observations = [(game, KEY, KEY)]
    with session_scope(db) as s:
        apif.ingest(s, apif.game(season=2025))
        store_rounds(s, observations, apif.SEEN, "1" * 64, None)
    path = tmp_path / AUDIT
    original = path.read_bytes()
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == list(CHANGE_FIELDS)
        (change,) = reader
    assert change["reason"] == "赛事不符，不存赛季"
    with session_scope(db) as s:
        store_rounds(s, observations, apif.SEEN + timedelta(days=1), "2" * 64, None)
        row = s.get(MatchRound, (KEY, "apif"))
        assert row.season is None and row.origin_sha256 == "1" * 64
    assert path.read_bytes() == original


def test_both_archive_versions_and_frozen_schema(db, tmp_path, monkeypatch):
    path = Path(db.url.database)
    with session_scope(db) as session:
        apif.ingest(session, apif.game(round_label="R", season=2025))
    with sqlite3.connect(path) as con:
        assert stored_seasons(con) == {KEY: 2025}
        old = list(con.execute("select " + ",".join(V1) + " from match_rounds").fetchone())
    for version in (2, 1):
        monkeypatch.setattr(round_archive, "WRITE_VERSION", version)
        archive = tmp_path / str(version)
        export_feeds(path, archive, apif.SEEN.date(), "season")
        meta = json.loads((archive / "feed_manifest.json").read_bytes())["match_rounds"]
        assert meta == dict(
            columns=V1 + ([] if version == 1 else ["season"]), version=version, count=1
        )
        expected = old + ([] if version == 1 else [2025])
        assert (archive / ROUND_FILE).read_bytes() == (
            json.dumps(expected, ensure_ascii=False, separators=(",", ":")) + "\n"
        ).encode()
        monkeypatch.setattr(round_archive, "WRITE_VERSION", 3 - version)
        out = archive.parent / ("copy" + str(version)) / "base.db"
        restore_feeds(archive, out)
        with sqlite3.connect(out) as con:
            assert stored_seasons(con) == ({KEY: 2025} if version == 2 else {})
    with sqlite3.connect(path) as con:
        con.execute("alter table match_rounds drop column season")
        assert not stored_seasons(con)
    init_db(db)
    with sqlite3.connect(path) as con:
        assert con.execute("select season from match_rounds").fetchone() == (None,)
        con.execute("drop table match_rounds")
        assert not stored_seasons(con)


def test_retained_rounds_latest_capture_relookup_and_no_body_reread(db, tmp_path, monkeypatch):
    with session_scope(db) as s:
        apif.seed(s, KEY)
    for name, day, label in (("a", 12, "1st Round"), ("z", 10, "Final")):
        page = _raw(tmp_path, name, (91001, label))
        meta = dict(
            url="https://v3.football.api-sports.io/fixtures?season=2026&league=98",
            fetched_at_utc=f"2026-10-{day}T00:00:00Z",
            sha256=hashlib.sha256(page.read_bytes()).hexdigest(),
        )
        Path(str(page) + ".meta.json").write_text(json.dumps(meta))
    path = Path(db.url.database)
    assert backfill_rounds(path)["inserted"] == 1
    with session_scope(db) as s:
        row = s.get(MatchRound, (KEY, "apif"))
        assert (row.round_label, row.season) == ("1st Round", 2026)
        row.season = None
        apif.seed(s, "jc:late", counterpart=KEY)
    audit = (tmp_path / AUDIT).read_bytes()
    assert "原件写法不同，取采得晚的一份" in audit.decode()
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", lambda _: pytest.fail("重读了原件"))
        assert backfill_rounds(path)["inserted"] == 1
        assert backfill_rounds(path) == dict(files=0, inserted=0)
    with session_scope(db) as s:
        assert session_seasons(s) == {KEY: 2026, "jc:late": 2026}
    assert (tmp_path / AUDIT).read_bytes().startswith(audit)


def test_archived_nations_editions_once(tmp_path):
    old = (2018, 2020, 2022, 2024)
    receipts = {str(y): dict(day="2026-10-01", conflicts=0) for y in old}
    receipts["2026"] = dict(day="2026-10-12", conflicts=0)
    (tmp_path / "nations_league.json").write_text(json.dumps(receipts))
    seen = []

    def fetch(**kwargs):
        seen.extend(kwargs["seasons"])
        return dict(
            files=[dict(raw_sha256="b" * 64, outcomes=["ok"])],
            rejected_rows=0,
            suspected_duplicates=0,
        )

    for dt in (apif.SEEN, apif.SEEN, apif.SEEN + timedelta(days=1)):
        list(nations.collect_editions(dt, tmp_path, {}, fetch=fetch))
    assert seen == [2024, 2022, 2020, 2018, 2026]


def test_direct_season_from_counterpart_in_session_and_raw_sqlite(lineup_database):
    no_index(lineup_database, "finished")
    key = GAME["match_id"]
    with session_scope(get_engine(lineup_database)) as s:
        m = s.get(Match, key)
        s.add(
            Match(
                match_id="jc:late",
                source="jc",
                league=m.league,
                home_team_id=m.home_team_id,
                away_team_id=m.away_team_id,
                kickoff_utc=m.kickoff_utc,
                status="finished",
                counterpart_id=key,
            )
        )
        s.flush()
        s.add(_round("jc:late", key))
        assert direct_context(s, m)["league"]["season"] == 2025
        assert (
            direct_injury_binding(vars(m), direct_teams(s), session_seasons(s)[key])["season"]
            == 2025
        )
        selection = dict(leagues=[103], seasons=[2025])
        (f,) = _detail_fixtures(s, {key: m}, selection, set())
        assert f.season == f.context["league"]["season"] == 2025
        receipt = dict(
            match_id=key,
            league=m.league,
            kickoff_utc=m.kickoff_utc,
            direct=dict(
                league_id=103,
                season=2025,
                home_id=GAME["fixture"]["teams"]["home"]["id"],
                away_id=GAME["fixture"]["teams"]["away"]["id"],
            ),
        )
        assert (
            validate_pregame_context(s, GAME["fixture_id"], receipt, NOW)[1]["league"]["season"]
            == 2025
        )
        receipt["direct"]["season"] = 2026
        with pytest.raises(ValueError, match="接口赛季不符"):
            validate_pregame_context(s, GAME["fixture_id"], receipt, NOW)
    with sqlite3.connect(lineup_database) as db:
        assert DirectArchiveIdentity(db).context(GAME["fixture_id"])["league"]["season"] == 2025


def test_pregame_projection_only_has_jc_round(tmp_path):
    feed = projection(tmp_path, link="forward")
    for version in (1, 2):
        cols = V1 + ([] if version == 1 else ["season"])
        feed["match_rounds"] = dict(columns=cols, version=version, count=1)
        record = ["jc:1", "apif", GAME["match_id"], "R", None, "points_here", STAMP, None]
        save(tmp_path, feed, ROUND_FILE, [record + ([] if version == 1 else [2025])])
        (item,) = schedule(tmp_path, feed, NOW)
        assert (
            item["season"]
            == item["fixture"]["league"]["season"]
            == (2025 if version == 2 else 2026)
        )
    (tmp_path / ROUND_FILE).write_text("corrupt")
    with pytest.raises(ValueError, match="归档校验失败"):
        schedule(tmp_path, feed, NOW)
    (tmp_path / ROUND_FILE).unlink()
    assert schedule(tmp_path, feed, NOW)[0]["season"] == 2026


def test_old_pregame_rows_survive_season_correction(lineup_database, observe, tmp_path):
    no_index(lineup_database, "scheduled")
    observe(45, RAW, games=[direct()])
    assert import_pending(lineup_database, observe.release, {}, NOW)["inserted"] == 39
    releases = LocalRelease(tmp_path / "parts")
    publish_rows(
        lineup_database,
        tmp_path / "assets",
        release=releases,
        tag="stats-raw-202611",
        run_id="season",
    )
    with session_scope(get_engine(lineup_database)) as s:
        s.add(_round(GAME["match_id"], GAME["match_id"]))
    archive = tmp_path / "archive"
    export_feeds(lineup_database, archive, NOW.date(), "season")
    restored = tmp_path / "restored" / "feed.db"
    restore_feeds(archive, restored)
    restore_rows(restored, archive, release=releases)
    with sqlite3.connect(restored) as db:
        assert db.execute("select count(*) from match_lineups").fetchone() == (39,)


def test_unresolved_logs_competition_and_skips(db, caplog):
    with session_scope(db) as s, caplog.at_level(logging.INFO):
        apif.seed(s, KEY, league="俄超", when=datetime(2098, 2, 1, tzinfo=UTC))
        game = s.get(Match, KEY)

        def items():
            return list(
                _detail_fixtures(s, {KEY: game}, dict(leagues=[235], seasons=[2025]), set())
            )

        assert items() == []
        assert "1 场" in caplog.text and "俄超" in caplog.text
        store_rounds(
            s,
            [(apif.game(league="俄超", round_label="R", season=2025), KEY, KEY)],
            apif.SEEN,
            None,
            None,
        )
        assert items()[0].season == 2025


def test_daily_and_historical_replay_see_round_outside_window(injury_database, monkeypatch):
    from test_t112_injury_features import change
    from zucai.models import ApifFixtureIndex

    _retag(injury_database, 2, "欧冠")
    change(injury_database, ApifFixtureIndex, "100")
    page = _save_page(injury_database, 2)
    ingest_injuries(injury_database, page, league_id=2, season=2024, daily=True)
    _seal(injury_database)
    monkeypatch.setattr(stats_scope, "catalogue_season", lambda *args: None)
    assert _build(injury_database, catalogue_scope=True)["home"]["missing_n"]["value"] is None
    with session_scope(get_engine(injury_database)) as s:
        s.add(_round("fd:target", "apif:100", 2024))
    assert _build(injury_database, catalogue_scope=True)["home"]["missing_n"]["value"] == 2
    with session_scope(get_engine(injury_database)) as s:
        hist = AbsenceHistory.read(s).full
        game = s.get(Match, "fd:target")
        at = pd.Timestamp(KICKOFF)
        target = dict(
            match_id=game.match_id,
            league=game.league,
            home_id=game.home_team_id,
            away_id=game.away_team_id,
            kickoff_utc=at,
        )
        for view in (hist, hist.truncated(at)):
            assert view.cells(target, at, mode="cutoff")["home_absence"]["missing_n"] == 2


@pytest.mark.parametrize("saved", [False, True])
def test_previous_kickoff_in_catalogue_gap(injury_database, monkeypatch, saved):
    from zucai import stats_direct
    from zucai.stats_link import provider_season

    def old_rule(kickoff, code):
        if kickoff == pd.Timestamp(KICKOFF):
            raise ValueError("旧开球日期没有赛季")
        return provider_season(kickoff, code)

    monkeypatch.setattr(stats_direct, "provider_season", old_rule)
    monkeypatch.setattr(stats_scope, "catalogue_season", lambda *args: None)
    if saved:
        # A proven season bypasses even the old-date lookup for a moved game.
        def forbidden(*args):
            pytest.fail("不应再按旧开球时刻猜赛季")

        monkeypatch.setattr("zucai.injuries_identity.technical_season", forbidden)
        with session_scope(get_engine(injury_database)) as s:
            s.add(_round("fd:target", "apif:100", 2024))
    shift(injury_database, 4)
    ingest(injury_database)
    assert {r["match_id"] for r in rows(injury_database)} == ({"fd:target"} if saved else {None})
    if saved:
        with sqlite3.connect(injury_database) as conn:
            check_injuries(conn)
        _seal(injury_database)
        formal, training = read_both(injury_database)
        assert formal["value"] == training["missing_n"] == 2


def test_latest_started_season_only_and_strict_365_days(monkeypatch):
    windows = {
        "2025": ["2025-11-01", "2026-04-30"],
        "2026": ["2026-07-15", "2026-12-18"],
        "2027": ["2027-09-01", "2027-12-20"],
    }
    monkeypatch.setattr(stats_scope, "_catalogue", lambda _: dict(season_windows={"500": windows}))
    january = datetime(2027, 1, 8, tzinfo=UTC)
    kickoff = datetime(2026, 7, 15, tzinfo=UTC)
    assert fixture_season_region(kickoff, january, 500, 2026) == "current"
    assert fixture_season_region(kickoff - timedelta(days=1), january, 500, 2026) == "history"
    assert fixture_season_region(kickoff, january, 500, 2025) == "current"  # legacy July rule
    assert not stats_scope.in_newest_started_season(500, 2025, kickoff, january)
    assert fixture_season_region(kickoff, kickoff + timedelta(days=364), 500, 2026) == "current"
    assert fixture_season_region(kickoff, kickoff + timedelta(days=365), 500, 2026) == "history"
    windows["2027"][0] = "2027-01-03"
    assert fixture_season_region(kickoff, january, 500, 2026) == "history"


def test_all_technical_season_calls_use_page_evidence():
    root = Path(__file__).resolve().parents[1] / "src/zucai"
    callers = []
    for path in root.rglob("*.py"):
        source = path.read_text()
        if "technical_season" not in source and "catalogue_season" not in source:
            continue
        tree = ast.parse(source)
        aliases = {
            a.asname or a.name: a.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            for a in node.names
        }
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef):
                continue
            for call in ast.walk(fn):
                if not isinstance(call, ast.Call):
                    continue
                name = (
                    call.func.attr
                    if isinstance(call.func, ast.Attribute)
                    else getattr(call.func, "id", "")
                )
                name = aliases.get(name, name)
                if name == "catalogue_season":
                    assert (path.name, fn.name) == ("stats_direct.py", "technical_season")
                if name == "technical_season":
                    if (path.name, fn.name) == ("stats_schedule.py", "injury_units"):
                        continue
                    assert len(call.args) >= 3 and ast.unparse(call.args[2]) != "None", (
                        path,
                        fn.name,
                    )
                    callers.append((path.name, fn.name))
    assert len(set(callers)) == 10


def test_page_season_for_people_proof_and_stored_progress(db, monkeypatch):
    from zucai import stats_direct, stats_link, stats_people_queue, stats_progress

    now = apif.WHEN + timedelta(days=1)
    with session_scope(db) as s:
        apif.seed(s, KEY)
        s.add(_round(season=2023))

    # The date rule for J1 gives 2027 here. Keep all three readers on the page.
    used = []
    original = stats_direct.technical_season

    def observe(kickoff, league, saved=None):
        result = original(kickoff, league, saved)
        used.append(result)
        return result

    for module in (stats_people_queue, stats_progress, stats_direct):
        monkeypatch.setattr(module, "technical_season", observe)
    with session_scope(db) as s:
        stats_people_queue.people_teams(s, now)
        assert used == [2023]
        stats_link.reconcile_technical_match_links(s, now)
        assert used == [2023, 2023]
    monkeypatch.setattr(stats_progress, "match_units", lambda *a, **kw: [])
    observation = (KEY, "apif", KEY[5:], "events", "日职", apif.WHEN)
    monkeypatch.setattr(stats_progress, "_stored_observations", lambda *a: [observation])
    stats_progress.progress(db.url.database, dict(leagues=[98], fd_codes=[]), {}, now)
    assert used == [2023, 2023, 2023]


def test_non_apif_injury_season_requires_one_consistent_peer():
    from zucai.features.injuries import InjuryPages

    pages = InjuryPages([], {})
    pages.seasons = {"apif:1": 2025, "apif:2": 2026}
    game = dict(match_id="jc:1", league="俄超", kickoff_utc="2098-02-01T00:00:00Z")
    assert pages._strict_scope(dict(game, counterpart_id="apif:1"), catalogue_scope=True) == (
        235,
        2025,
    )
    assert pages._strict_scope(dict(game, member_ids=["apif:2"]), catalogue_scope=True) == (
        235,
        2026,
    )
    assert (
        pages._strict_scope(dict(game, member_ids=list(pages.seasons)), catalogue_scope=True)
        is None
    )
