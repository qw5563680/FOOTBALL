"""Exercise signed non-European scopes and exact same-event proofs offline."""

import csv
import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from copy import deepcopy
from datetime import date
from pathlib import Path

import pytest
import responses

from test_stats_rows import FIXTURE, LocalRelease, publish
from zucai import cloud_feeds, identity_trial, nations
from zucai.db import get_engine, init_db, session_scope
from zucai.models import ApifFixtureIndex, MatchStat
from zucai.national_match_links import link_late_national_sales
from zucai.national_match_links import main as witness_command
from zucai.sources import apif_command
from zucai.sources import apif_scoped_reconcile as scoped
from zucai.sources.apif_national_identity import scoped_national_aliases
from zucai.stats_failures import SCOPED_AUDIT
from zucai.stats_rows import restore_rows

SAMPLES = Path(__file__).parents[1] / "data/fixtures/t156/national-approvals.json"
STEADY = "2026-10-10T00:00:00.000000Z"
FUTURE = "2026-10-25T12:00:00.000000Z"
NAMES = ("样本甲国", "样本乙国")
APIF = "apif:156001"
JC = "jc:156001"


@pytest.fixture
def approvals(monkeypatch):
    document = json.loads(SAMPLES.read_bytes())
    monkeypatch.setattr(nations, "senior_approval_document", lambda: document)
    return document["senior_approvals"]


def _add_match(db, mid, league, ids, at, *, score=None):
    db.execute(
        "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,kickoff_utc,status)"
        " VALUES (?,?,?,?,?,?,?)",
        (mid, mid.split(":")[0], league, *ids, at, "finished" if score else "scheduled"),
    )
    if score is not None:
        db.execute(
            "INSERT INTO results(match_id,home_goals,away_goals,available_utc,available_source)"
            " VALUES (?,?,?,'2026-10-11T00:00:00.000000Z','assumed')",
            (mid, *score),
        )


@pytest.fixture
def national_db(tmp_path, approvals, monkeypatch):
    database = tmp_path / "seed/data/zucai.db"
    engine = get_engine(database)
    init_db(engine)
    engine.dispose()
    alias_path = tmp_path / "empty-aliases.json"
    alias_path.write_text("{}")
    monkeypatch.setattr(scoped, "ALIASES", alias_path)
    with closing(sqlite3.connect(database)) as db, db:
        db.executemany(
            "INSERT INTO teams VALUES(?,?,?)",
            [
                (1, NAMES[0], "[]"),
                (2, NAMES[1], "[]"),
                (3, "apif:team:990101", "[]"),
                (4, "apif:team:990102", "[]"),
                (5, "apif:team:990103", "[]"),
                (6, "第三支球队", "[]"),
            ],
        )
        _add_match(db, APIF, "国际友谊赛", (3, 4), STEADY, score=(2, 0))
        _add_match(db, JC, "国际赛", (1, 2), STEADY, score=(2, 0))
        _add_match(db, "apif:156002", "亚洲杯", (3, 5), FUTURE)
        _add_match(db, "apif:156003", "世预赛亚洲区", (3, 5), FUTURE)
    return database


def _match(db, mid):
    return db.execute(
        "SELECT home_team_id,away_team_id,counterpart_id FROM matches WHERE match_id=?", (mid,)
    ).fetchone()


def test_consolidate_exact_fixture_and_leave_other_leagues_and_unknowns(national_db):
    result = scoped.reconcile_scoped(national_db, ["10", "7", "30"], "t156")
    assert result["linked"] == 1 and result["rekeyed_matches"] == 2
    assert result["requests"] == 0
    with closing(sqlite3.connect(national_db)) as db:
        assert _match(db, APIF) == (1, 2, None)
        assert _match(db, JC) == (1, 2, APIF)
        assert _match(db, "apif:156002") == (1, 5, None)
        assert _match(db, "apif:156003") == (3, 5, None)
    assert any("不在已批准国家队适用范围" in row["reason"] for row in result["decisions"])
    with (national_db.parent / SCOPED_AUDIT).open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert {
        (row["team_id"], row["league"], json.loads(row["alias_source"])["canonical_team_row_id"])
        for row in rows
        if row["matches_rekeyed"] != "0"
    } == {("990101", "国际友谊赛", 1), ("990102", "国际友谊赛", 2), ("990101", "亚洲杯", 1)}
    assert all(json.loads(row["alias_source"])["verified_utc"] for row in rows)
    assert scoped.reconcile_scoped(national_db, ["10", "7"], "repeat")["linked"] == 0


@pytest.mark.parametrize(
    ("block", "expected"),
    [
        ("unapproved", "尚未得到所有者批准"),
        ("club", "非成年男子国家队赛事"),
        ("youth", "不是已核实的成年男子国家队类别"),
        ("duplicate", "无法唯一核实规范队名"),
    ],
)
def test_new_approval_conflicts_never_merge_that_side(national_db, approvals, block, expected):
    if block == "unapproved":
        approvals[0]["status"] = "proposed"
    elif block == "club":
        with closing(sqlite3.connect(national_db)) as db, db:
            _add_match(db, "apif:156004", "英超", (3, 5), FUTURE)
    elif block == "youth":
        approvals[0]["binding_scope"]["category"] = "national/men/U21/standard"
    else:
        approvals.append(dict(approvals[0], canonical="另一个样本队"))
    result = scoped.reconcile_scoped(national_db, ["10"], "t156-invalid")
    assert any(
        row["team_id"] == "990101" and expected in row["reason"] for row in result["decisions"]
    )
    with closing(sqlite3.connect(national_db)) as db:
        assert _match(db, APIF) == (3, 2, None)
        assert _match(db, JC) == (1, 2, None)


@pytest.mark.committed_team_aliases
def test_new_section_preserves_existing_european_projection(approvals):
    original = scoped.ALIASES.read_bytes()
    aliases = json.loads(original)
    child = hashlib.sha256(original).hexdigest()
    approved = deepcopy(approvals)
    approvals.clear()
    legacy, bindings = scoped_national_aliases(aliases, child)
    approvals.extend(approved)
    combined, updated = scoped_national_aliases(aliases, child)
    assert len(nations.identities()["teams"]) == 54
    assert updated - bindings == {
        (league, row["provider_team_id"])
        for row in approvals
        for league in row["binding_scope"]["leagues"]
    }
    for league, key in updated - bindings:
        del combined[league][key]
        if not combined[league] and league not in legacy:
            del combined[league]
    assert (
        json.dumps(combined, ensure_ascii=False).encode()
        == json.dumps(legacy, ensure_ascii=False).encode()
    )


def test_same_time_same_score_witness_is_read_only_and_ambiguity_bars_link(national_db, capsys):
    before = national_db.read_bytes()
    assert witness_command(["--db", str(national_db)]) == 0
    document = json.loads(capsys.readouterr().out)
    assert document["ambiguous"] == []
    assert len(document["witnesses"]) == 1
    witness = document["witnesses"][0]
    assert witness["jc_match_id"] == JC and witness["apif_match_id"] == APIF
    assert witness["home"]["provider_team_id"] == "990101"
    assert witness["away"]["provider_team_id"] == "990102"
    assert national_db.read_bytes() == before

    with closing(sqlite3.connect(national_db)) as db, db:
        _add_match(db, "apif:156005", "亚洲杯", (3, 4), STEADY, score=(2, 0))
    before = national_db.read_bytes()
    assert witness_command(["--db", str(national_db)]) == 0
    document = json.loads(capsys.readouterr().out)
    assert document["witnesses"] == []
    assert document["ambiguous"][0]["apif_match_ids"] == [APIF, "apif:156005"]
    assert national_db.read_bytes() == before
    result = scoped.reconcile_scoped(national_db, ["10", "7"], "t156-ambiguous")
    assert result["linked"] == 0
    assert len(result["pending_links"]) == 2
    with closing(sqlite3.connect(national_db)) as db:
        assert _match(db, JC) == (1, 2, None)


def test_witness_ignores_jc_already_linked_and_claimed_api_rows(national_db, capsys):
    same_time = "2026-10-21T12:00:00.000000Z"
    claimed_time = "2026-10-23T12:00:00.000000Z"
    with closing(sqlite3.connect(national_db)) as db, db:
        # This JC row's true counterpart has already been absorbed. The only
        # standalone API match at its time and score belongs to different teams.
        _add_match(db, "jc:2041694", "欧国联", (1, 2), same_time, score=(0, 1))
        _add_match(db, "apif:1528884", "欧国联", (4, 3), same_time, score=(0, 1))
        db.execute(
            "UPDATE matches SET counterpart_id=? WHERE match_id=?",
            ("apif:1528882", "jc:2041694"),
        )

        _add_match(db, "jc:156010", "国际赛", (1, 2), claimed_time, score=(2, 1))
        _add_match(db, "apif:156010", "国际友谊赛", (3, 4), claimed_time, score=(2, 1))
        # A claim still reserves the API match when the claiming JC row has
        # no result or belongs to a competition outside this witness search.
        _add_match(db, "jc:156011", "英超", (1, 2), claimed_time)
        db.execute(
            "UPDATE matches SET counterpart_id=? WHERE match_id=?",
            ("apif:156010", "jc:156011"),
        )

    before = national_db.read_bytes()
    assert witness_command(["--db", str(national_db)]) == 0
    document = json.loads(capsys.readouterr().out)
    assert [(row["jc_match_id"], row["apif_match_id"]) for row in document["witnesses"]] == [
        (JC, APIF)
    ]
    assert document["skipped_linked"] == {"jc": 1, "apif": 1}
    assert document["ambiguous"] == []
    assert national_db.read_bytes() == before


def test_late_jc_sale_uses_the_already_approved_teams_without_rekeying(national_db, monkeypatch):
    monkeypatch.setattr(apif_command, "ALIASES", scoped.ALIASES)
    kickoff = "2026-10-29T12:00:00.000000Z"
    with closing(sqlite3.connect(national_db)) as db, db:
        _add_match(db, "apif:156020", "国际友谊赛", (3, 4), kickoff)
    assert scoped.reconcile_scoped(national_db, ["10"], "approved")["linked"] == 1
    with closing(sqlite3.connect(national_db)) as db, db:
        _add_match(db, "jc:156020", "国际赛", (1, 2), kickoff)
    teams_before = _rows(national_db, "teams")
    with responses.RequestsMock() as requests:
        assert link_late_national_sales(national_db, STEADY) == {"linked": 1, "unresolved": []}
        assert link_late_national_sales(national_db, STEADY) == {"linked": 0, "unresolved": []}
    assert len(requests.calls) == 0
    assert _rows(national_db, "teams") == teams_before
    with closing(sqlite3.connect(national_db)) as db:
        assert _match(db, "apif:156020") == (1, 2, None)
        assert _match(db, "jc:156020") == (1, 2, "apif:156020")


def _seed_shard(database):
    seed = json.loads(FIXTURE.read_bytes())["stat"]
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.add(
            ApifFixtureIndex(
                provider_fixture_id="156001",
                match_id=APIF,
                league="国际友谊赛",
                season=2026,
                provider_league_id=10,
                home_provider_id=990101,
                away_provider_id=990102,
                home_team_id=3,
                away_team_id=4,
                kickoff_utc=STEADY,
                raw_sha256="2" * 64,
                raw_location="offline:t156-index",
                captured_utc=STEADY,
                parser_version="offline-t156",
                evidence={},
            )
        )
        for number, team_id, side in [(990101, 3, "home"), (990102, 4, "away")]:
            session.add(
                MatchStat(
                    **dict(
                        seed,
                        team_id=team_id,
                        side=side,
                        provider="apif",
                        provider_team_id=number,
                        match_id=APIF,
                        provider_fixture_id="156001",
                        endpoint="statistics",
                        record_key=f"{side}:shots",
                    )
                )
            )
    engine.dispose()


def _rows(database, table):
    with closing(sqlite3.connect(database)) as db:
        return list(map(list, db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()))


@pytest.mark.parametrize("remove_audit", [False, True])
def test_verified_national_shards_follow_the_merge_or_block_publication(
    national_db, tmp_path, monkeypatch, remove_audit
):
    _seed_shard(national_db)
    original_rows = _rows(national_db, "match_stats")
    original_index = _rows(national_db, "apif_fixture_index")
    release = LocalRelease(tmp_path / "release")
    publish(national_db, tmp_path / "shards", release)
    archive = tmp_path / "archive"
    cloud_feeds.export_feeds(national_db, archive, date(2026, 12, 5), "original")
    before = {p.relative_to(archive): p.read_bytes() for p in archive.rglob("*") if p.is_file()}
    working = tmp_path / "working"
    working.mkdir()
    monkeypatch.chdir(working)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    monkeypatch.setattr(identity_trial, "ReleaseStore", lambda: release)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cloud_feeds",
            "scoped-reconcile",
            "--archive",
            str(archive),
            "--run-id",
            "t156-technical-trial",
            "--leagues",
            "10",
        ],
    )
    if remove_audit:
        original = scoped.reconcile_scoped

        def without_audit(database, *args):
            result = original(database, *args)
            (database.parent / SCOPED_AUDIT).unlink()
            return result

        monkeypatch.setattr(scoped, "reconcile_scoped", without_audit)
        with responses.RequestsMock() as requests, pytest.raises(ValueError, match="本次没有生效"):
            cloud_feeds.main()
        assert len(requests.calls) == 0
        assert {
            p.relative_to(archive): p.read_bytes() for p in archive.rglob("*") if p.is_file()
        } == before
        summary = (tmp_path / "summary.md").read_text()
        assert "| 3 | 1 | 1 |" in summary and "| 4 | 2 | 1 |" in summary
    else:
        with responses.RequestsMock() as requests:
            cloud_feeds.main()
        assert len(requests.calls) == 0
        restored = tmp_path / "restored/zucai.db"
        cloud_feeds.restore_feeds(archive, restored)
        assert restore_rows(restored, archive, release=release)["match_stats"] == 2
        with closing(sqlite3.connect(restored)) as db:
            assert _match(db, JC) == (1, 2, APIF)
            stats_team = next(
                row[0]
                for row in db.execute("PRAGMA table_info(match_stats)")
                if row[1] == "team_id"
            )
            index_teams = [
                row[0]
                for row in db.execute("PRAGMA table_info(apif_fixture_index)")
                if row[1] in ("home_team_id", "away_team_id")
            ]
        for row in original_rows:
            row[stats_team] -= 2
        assert _rows(restored, "match_stats") == original_rows
        for position in index_teams:
            original_index[0][position] -= 2
        assert _rows(restored, "apif_fixture_index") == original_index
