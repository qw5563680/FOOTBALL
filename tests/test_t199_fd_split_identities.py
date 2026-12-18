"""Offline FD identity reconciliation, including the archived people snapshot."""

import csv
import json
import sqlite3
from pathlib import Path

import pytest

from test_stats_rows import LocalRelease
from test_t141_people_rows import seed as seed_people
from zucai import stats_identity
from zucai.db import get_engine, init_db, session_scope
from zucai.models import Match, MatchHalfStat, Result, SfcIssue, SfcIssueMatch, Team
from zucai.sources.football_data import ALIASES_PATH, read_json
from zucai.stats_identity import AUDIT_NAME, check_fd_aliases, reconcile_fd_aliases
from zucai.stats_people_rows import PEOPLE_MANIFEST, PEOPLE_TABLES, publish_people_rows
from zucai.stats_rows import _identity_redirects

AT = "2026-11-20T19:00:00Z"
FD = "fd:F2:20261120:red-star:pau-fc"
LISTING = "c500:1416966"
STAT = Path(__file__).parents[1] / "data/fixtures/t31/store.json"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbid(*args, **kwargs):
        pytest.fail("FD identity tests must stay offline")

    monkeypatch.setattr("requests.sessions.Session.request", forbid)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)


def _aliases(tmp_path, monkeypatch, aliases):
    path = tmp_path / "aliases.json"
    path.write_text(json.dumps(aliases), encoding="utf-8")
    monkeypatch.setattr(stats_identity, "ALIASES_PATH", path)


@pytest.mark.committed_team_aliases
def test_active_keys_agree_with_normalized_names(tmp_path, monkeypatch):
    check_fd_aliases()
    aliases = read_json(ALIASES_PATH)
    for league, key in (
        ("法乙", "Pau"),
        ("日职", "Yokohama"),
        ("美职", "Austin"),
        ("美职", "San Diego"),
    ):
        aliases[league][key + " FC"] = aliases[league][key].copy()
    _aliases(tmp_path, monkeypatch, aliases)
    check_fd_aliases()
    aliases["法乙"]["Pau FC"].update(status="proposed", canonical="另一家")
    _aliases(tmp_path, monkeypatch, aliases)
    check_fd_aliases()
    aliases["法乙"]["Pau FC"]["status"] = "auto_verified"
    _aliases(tmp_path, monkeypatch, aliases)
    with pytest.raises(ValueError, match="法乙.*Pau FC.*Pau"):
        check_fd_aliases()


def _game(mid, home, away, kickoff=AT):
    return Match(
        match_id=mid,
        source=mid.split(":")[0],
        league="法乙",
        home_team_id=home,
        away_team_id=away,
        kickoff_utc=kickoff,
        status="finished" if mid.startswith("fd:") else "scheduled",
    )


@pytest.fixture
def database(tmp_path, monkeypatch):
    # T208's small replay table has no Pau. Keep this approval local to the fixture.
    pau = dict(
        canonical="波城",
        status="approved",
        approved_by="qw5563680",
        approved_utc="2026-11-18T22:18:54Z",
        approval_pr="https://github.com/qw5563680/FOOTBALL/pull/206",
    )
    _aliases(
        tmp_path,
        monkeypatch,
        {
            "法乙": {"Pau FC": pau},
            "荷甲": {"Den Haag": read_json(ALIASES_PATH)["荷甲"]["Den Haag"]},
        },
    )
    path = tmp_path / "feeds.db"
    engine = get_engine(path)
    init_db(engine)
    with session_scope(engine) as session:
        session.add_all(
            [
                Team(id=1, name="海牙"),
                Team(id=3, name="红星"),
                Team(id=4, name="波城"),
                Team(id=7, name="Pau"),
            ]
        )
        session.flush()
        session.add(_game(FD, 3, 7))
        session.flush()
        session.add(Result(match_id=FD, home_goals=2, away_goals=1, available_utc=AT))
        stat = read_json(STAT)["stat"]
        stat.update(
            provider="apif",
            provider_fixture_id="111",
            endpoint="statistics_half",
            match_id=FD,
            team_id=7,
            side="away",
            record_key="away:shots",
            period_basis="1h",
            eligible_90=False,
        )
        session.add(MatchHalfStat(**stat))
    engine.dispose()
    return path


@pytest.fixture
def two_clubs(database):
    # An independent second approval comes after Pau in the same run.
    path = stats_identity.ALIASES_PATH
    aliases = read_json(path)
    aliases["法乙"]["Toulouse"] = dict(aliases["法乙"]["Pau FC"], canonical="图卢兹")
    path.write_text(json.dumps(aliases), encoding="utf-8")
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.add_all([Team(id=5, name="图卢兹"), Team(id=8, name="Toulouse")])
        session.flush()
        session.add(_game("fd:second", 8, 3, "2025-04-15T19:00:00Z"))
    engine.dispose()
    return database


def _audit(database):
    path = database.parent / "state/audit" / AUDIT_NAME
    with path.open(encoding="utf-8", newline="") as stream:
        return {row["team_id"]: row for row in csv.DictReader(stream)}


def _only_second_merged(database, report):
    assert report["status"] == "partial"
    assert report["skipped_conflicts"] == 1
    assert report["merged_teams"] == report["deleted_teams"] == report["rekeyed_matches"] == 1
    for key in (
        "renamed_teams",
        "rekeyed_stats",
        "rekeyed_indices",
        "linked_fixtures",
        "sfc_same_games",
    ):
        assert report[key] == 0
    assert [item["old_team_id"] for item in report["identity_redirects"]] == [8]
    with sqlite3.connect(database) as db:
        query = "SELECT away_team_id FROM matches WHERE match_id=?"
        assert db.execute(query, (FD,)).fetchone() == (7,)
        assert db.execute("SELECT team_id FROM match_half_stats").fetchone() == (7,)
        assert db.execute("SELECT aliases FROM teams WHERE id=4").fetchone() == ("[]",)
        query = "SELECT home_team_id FROM matches WHERE match_id='fd:second'"
        assert db.execute(query).fetchone() == (5,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    rows = _audit(database)
    assert rows["Toulouse"]["reason"] == "merged"
    failed = rows["Pau FC"]
    assert failed["matches_rekeyed"] == "0" and failed["reason"] != "merged"
    assert "sfc_same_games" not in json.loads(failed["alias_source"])
    return failed


@pytest.mark.parametrize("source", ["Pau FC", "Pau"])
def test_original_approved_name_survives_rekey_publish_and_retry(database, source):
    path = stats_identity.ALIASES_PATH
    aliases = read_json(path)
    aliases["法乙"][source] = aliases["法乙"].pop("Pau FC")
    path.write_text(json.dumps(aliases), encoding="utf-8")
    report = reconcile_fd_aliases(database, "first")
    assert report["people_check"] == "存档里没有人员数据"
    assert report["merged_teams"] == report["rekeyed_matches"] == report["rekeyed_stats"] == 1
    assert _audit(database)[source]["reason"] == "merged"
    (redirect,) = report["identity_redirects"]
    assert redirect["source_name"] == source
    legacy = dict(
        old_team_id=10, new_team_id=1, approval_url=aliases["荷甲"]["Den Haag"]["approval_pr"]
    )
    with sqlite3.connect(database) as db:
        saved = db.execute("SELECT aliases FROM teams WHERE id=4").fetchone()[0]
        assert json.loads(saved) == [source]
        assert db.execute("SELECT team_id FROM match_half_stats").fetchone() == (4,)
        assert db.execute("SELECT away_team_id FROM matches").fetchone() == (4,)
        assert db.execute("SELECT 1 FROM teams WHERE id=7").fetchone() is None
        assert _identity_redirects(db, {"identity_redirects": [legacy, redirect]}) == {10: 1, 7: 4}
        if source == "Pau FC":
            bad = dict(redirect, source_name="Pau")
            with pytest.raises(ValueError, match="球队身份 redirect 不在正式 fd 名称批准清单"):
                _identity_redirects(db, {"identity_redirects": [legacy, bad]})
    prior = database.read_bytes(), _audit(database)
    again = reconcile_fd_aliases(database, "retry")
    assert again["identity_redirects"] == [] and again["merged_teams"] == 0
    assert (database.read_bytes(), _audit(database)) == prior


def test_already_canonical_or_absent_needs_neither_audit_nor_archive(database, monkeypatch):
    path = stats_identity.ALIASES_PATH
    aliases = read_json(path)
    aliases["法乙"]["Pau FC"]["canonical"] = "Pau"
    path.write_text(json.dumps(aliases), encoding="utf-8")
    monkeypatch.setattr(stats_identity, "read_people_manifest", lambda _: pytest.fail("unused"))
    report = reconcile_fd_aliases(database, "same")
    assert report["skipped_conflicts"] == report["merged_teams"] == report["renamed_teams"] == 0
    assert not (database.parent / "state/audit" / AUDIT_NAME).exists()


def _listing(database, case="valid"):
    kickoff = "2026-11-20T19:01:00Z" if case == "minute" else AT
    source = case if case in {"jc", "fdorg"} else "c500"
    home, away = (4, 3) if case == "reverse" else (3, 4)
    game = _game(f"{source}:1416966", home, away, kickoff)
    if case == "pointer":
        game.counterpart_id = "jc:official"
    item = dict(
        seq=10,
        match_id=game.match_id,
        fixture_id="1416966",
        mapping="matched",
        league="法乙",
        kickoff_utc=kickoff,
        mapping_evidence={"basis": "other" if case == "basis" else "sfc_own_fixture"},
        matched_identity=dict(
            source=source,
            league="法乙",
            home="波城" if case == "reverse" else "红星",
            away="红星" if case == "reverse" else "波城",
            kickoff_utc=kickoff,
        ),
    )
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.add(game)
        if case == "incoming":
            incoming = _game("jc:official", 3, 1, "2025-11-20T19:00:00Z")
            incoming.counterpart_id = LISTING
            session.add(incoming)
        session.add(SfcIssue(issue_no="26166", snapshot=[] if case == "absent" else [item]))
        session.flush()
        session.add(SfcIssueMatch(issue_no="26166", seq=10, match_id=game.match_id))
        if case == "score":
            session.add(Result(match_id=LISTING, home_goals=2, away_goals=1))
    engine.dispose()


def test_sfc_snapshot_proves_same_fixture_without_a_pointer(database):
    _listing(database)
    with sqlite3.connect(database) as db:
        listing = db.execute("SELECT * FROM matches WHERE source='c500'").fetchall()
        results = db.execute("SELECT * FROM results").fetchall()
    report = reconcile_fd_aliases(database, "list")
    assert report["merged_teams"] == report["sfc_same_games"] == 1
    assert report["linked_fixtures"] == report["skipped_conflicts"] == 0
    row = _audit(database)["Pau FC"]
    assert row["reason"] == "merged"
    assert json.loads(row["alias_source"])["sfc_same_games"] == [[FD, LISTING]]
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT * FROM matches WHERE source='c500'").fetchall() == listing
        assert db.execute("SELECT * FROM results").fetchall() == results
        assert db.execute("SELECT away_team_id, counterpart_id FROM matches").fetchall() == [
            (4, None),
            (4, None),
        ]


@pytest.mark.parametrize(
    "case",
    ["minute", "reverse", "score", "absent", "basis", "pointer", "incoming", "jc", "fdorg"],
)
def test_non_projectable_fixture_only_blocks_its_own_club(two_clubs, case):
    _listing(two_clubs, case)
    failed = _only_second_merged(two_clubs, reconcile_fd_aliases(two_clubs, "conflict"))
    assert failed["reason"] == "同联赛三小时内规范身份已有比赛"


@pytest.mark.parametrize("case", ["match_half_stats", "extra_fk", "constraint"])
def test_unmovable_rows_or_failed_delete_roll_back_one_savepoint(two_clubs, case):
    _listing(two_clubs)
    if case == "match_half_stats":
        engine = get_engine(two_clubs)
        with session_scope(engine) as session:
            session.add(_game("jc:unrelated", 3, 1))
        engine.dispose()
    with sqlite3.connect(two_clubs) as db:
        if case == "match_half_stats":
            db.execute("UPDATE match_half_stats SET match_id='jc:unrelated'")
        elif case == "extra_fk":
            db.execute("CREATE TABLE extra_fk (club INTEGER REFERENCES teams(id))")
            db.execute("INSERT INTO extra_fk VALUES (7), (7)")
        else:
            db.execute(
                "CREATE TRIGGER reject_delete BEFORE DELETE ON teams WHEN OLD.id=7 "
                "BEGIN SELECT RAISE(ABORT, 'fixture'); END"
            )
    failed = _only_second_merged(two_clubs, reconcile_fd_aliases(two_clubs, "failed"))
    if case == "constraint":
        assert "约束冲突" in failed["reason"]
    elif case == "extra_fk":
        assert json.loads(failed["alias_source"])["remaining_references"] == {"extra_fk": 2}
    else:
        assert "match_half_stats" in failed["reason"] and "1" in failed["reason"]
        assert json.loads(failed["alias_source"])["technical_conflicts"] == {"match_half_stats": 1}


def test_late_failure_keeps_the_first_clubs_rows_and_report(two_clubs):
    _listing(two_clubs)
    with sqlite3.connect(two_clubs) as db:
        db.execute("CREATE TABLE extra_fk (club INTEGER REFERENCES teams(id))")
        db.execute("INSERT INTO extra_fk VALUES (8)")
    report = reconcile_fd_aliases(two_clubs, "late")
    assert report["status"] == "partial" and report["skipped_conflicts"] == 1
    assert report["merged_teams"] == report["deleted_teams"] == report["rekeyed_matches"] == 1
    assert report["rekeyed_stats"] == report["sfc_same_games"] == 1
    assert [item["old_team_id"] for item in report["identity_redirects"]] == [7]
    audit = _audit(two_clubs)
    assert audit["Pau FC"]["reason"] == "merged"
    assert json.loads(audit["Toulouse"]["alias_source"])["remaining_references"] == {"extra_fk": 1}
    with sqlite3.connect(two_clubs) as db:
        assert db.execute("SELECT team_id FROM match_half_stats").fetchall() == [(4,)]
        assert db.execute("SELECT aliases FROM teams WHERE id=5").fetchone() == ("[]",)
        query = "SELECT home_team_id FROM matches WHERE match_id='fd:second'"
        assert db.execute(query).fetchone() == (8,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_no_archive_read_when_only_candidate_fails_prechecks(database, monkeypatch):
    _listing(database, "minute")
    monkeypatch.setattr(stats_identity, "read_people_manifest", lambda _: pytest.fail("unused"))
    report = reconcile_fd_aliases(database, "blocked")
    assert report["skipped_conflicts"] == 1 and "people_check" not in report


def _archive(database, table="player_transfers", column="from_team_id"):
    seed_people(database)
    release = LocalRelease(database.parent / "release")
    with sqlite3.connect(database) as db:
        db.execute(f"UPDATE {table} SET {column}=7")
    publish_people_rows(
        database,
        database.parent / "assets",
        release=release,
        tag="stats-raw-202612",
        run_id="local",
    )
    with sqlite3.connect(database) as db:
        for name in PEOPLE_TABLES:
            db.execute(f"DELETE FROM {name}")
    return release


@pytest.mark.parametrize(
    ("table", "column"),
    [
        ("player_transfers", "from_team_id"),
        ("player_transfers", "to_team_id"),
        ("team_squad_snapshots", "team_id"),
        ("coach_tenures", "team_id"),
    ],
)
def test_archive_alone_blocks_orphaned_people_rows(two_clubs, table, column):
    release = _archive(two_clubs, table, column)
    manifest = two_clubs.parent / PEOPLE_MANIFEST
    before = manifest.read_bytes()
    report = reconcile_fd_aliases(two_clubs, "people", release=release)
    failed = _only_second_merged(two_clubs, report)
    assert json.loads(failed["alias_source"])["remaining_references"] == {table: 1}
    assert len(release.downloads) == len(PEOPLE_TABLES)
    assert manifest.read_bytes() == before
    with sqlite3.connect(two_clubs) as db:
        for name in PEOPLE_TABLES:
            assert db.execute(f"SELECT count(*) FROM {name}").fetchone() == (0,)


@pytest.mark.parametrize(
    "case", ["missing", "wrong_count", "manifest", "broken_link", "corrupt", "timeout"]
)
def test_unreadable_archive_stops_all_merges_before_any_deletion(two_clubs, case):
    release = _archive(two_clubs)
    manifest = two_clubs.parent / PEOPLE_MANIFEST
    block = read_json(manifest)
    shard = block["shards"]["team_squad_snapshots"]
    path = release.root / shard["tag"] / shard["name"]
    if case == "missing":
        path.unlink()
    elif case == "corrupt":
        path.write_bytes(bytes(path.stat().st_size))
    elif case == "timeout":

        def timeout(*args):
            raise TimeoutError("signed-url?signature=private")

        release.download = timeout
    elif case == "wrong_count":
        shard["rows"] += 1
    elif case == "manifest":
        shard["columns"] = []
    if case == "broken_link":
        manifest.unlink()
        manifest.symlink_to("missing.json")
    else:
        manifest.write_text(json.dumps(block), encoding="utf-8")
    before = two_clubs.read_bytes()
    report = reconcile_fd_aliases(two_clubs, "incomplete", release=release)
    assert report["status"] == "partial" and "读取失败" in report["people_check"]
    assert report["merged_teams"] == report["deleted_teams"] == report["rekeyed_matches"] == 0
    assert not report["identity_redirects"]
    assert two_clubs.read_bytes() == before
    if case in {"manifest", "broken_link"}:
        assert "清单" in report["people_check"]
    elif case == "timeout":
        assert "TimeoutError" in report["people_check"] and "private" not in str(report)
    else:
        assert "team_squad_snapshots" in report["people_check"]
    assert not (two_clubs.parent / "state/audit" / AUDIT_NAME).exists()
