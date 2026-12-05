"""Keep an approved national team's original row when its JC name is new."""

import csv
import json
import sqlite3
import sys
from contextlib import closing
from datetime import date, datetime

import pytest
import responses

from test_stats_rows import FIXTURE, LocalRelease, publish
from test_t156_national_identity import (
    APIF,
    FUTURE,
    JC,
    NAMES,
    STEADY,
    _add_match,
    _match,
    _rows,
    _seed_shard,
)
from test_t156_national_identity import approvals as approvals
from test_t156_national_identity import national_db as national_db
from zucai import cloud_feeds, identity_trial
from zucai.db import get_engine, session_scope
from zucai.models import Match, MatchStat
from zucai.national_match_links import link_late_national_sales
from zucai.national_team_scope import RENAMED_NATIONAL_PREFIX
from zucai.sources import apif_command
from zucai.sources import apif_scoped_reconcile as scoped
from zucai.sources.apif_identity_guard import Exclusion, excluded_database_matches
from zucai.sources.apif_ingest import _Teams
from zucai.sources.sporttery import JcMatch, save_schedule
from zucai.stats_direct import direct_context, direct_parser_version
from zucai.stats_failures import SCOPED_AUDIT
from zucai.stats_rows import restore_rows


@pytest.fixture
def unnamed(national_db):
    with closing(sqlite3.connect(national_db)) as db, db:
        db.execute("DELETE FROM results WHERE match_id=?", (JC,))
        db.execute("DELETE FROM matches WHERE match_id=?", (JC,))
        db.execute("DELETE FROM teams WHERE id IN (1,2)")
    return national_db


def _seed_unselected_direct_shard(database):
    mid = "apif:156009"
    with closing(sqlite3.connect(database)) as db, db:
        _add_match(db, mid, "世预赛亚洲区", (3, 5), "2025-06-10T00:00:00.000000Z", score=(2, 0))
    seed = json.loads(FIXTURE.read_bytes())["stat"]
    engine = get_engine(database)
    with session_scope(engine) as session:
        context = direct_context(session, session.get(Match, mid))
        assert context is not None
        session.add(
            MatchStat(
                **dict(
                    seed,
                    match_id=mid,
                    provider="apif",
                    provider_fixture_id="156009",
                    provider_team_id=990101,
                    team_id=3,
                    side="home",
                    period_basis="unknown",
                    extra_time_included=False,
                    eligible_90=False,
                    parser_version=direct_parser_version(context, "offline-t156"),
                )
            )
        )
    engine.dispose()


def test_first_name_keeps_existing_rows_through_trial_restore_and_later_jc_sale(
    unnamed, tmp_path, monkeypatch
):
    _seed_shard(unnamed)
    _seed_unselected_direct_shard(unnamed)
    kickoff = "2026-10-29T12:00:00.000000Z"
    with closing(sqlite3.connect(unnamed)) as db, db:
        _add_match(db, "apif:156020", "国际友谊赛", (3, 4), kickoff)
    tables = ("matches", "results", "apif_fixture_index", "match_stats")
    before = {table: _rows(unnamed, table) for table in tables}
    release = LocalRelease(tmp_path / "release")
    publish(unnamed, tmp_path / "shards", release)
    archive = tmp_path / "archive"
    cloud_feeds.export_feeds(unnamed, archive, date(2026, 12, 5), "original")
    working = tmp_path / "working"
    working.mkdir()
    monkeypatch.chdir(working)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr(identity_trial, "ReleaseStore", lambda: release)
    monkeypatch.setattr(apif_command, "ALIASES", scoped.ALIASES)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cloud_feeds",
            "scoped-reconcile",
            "--archive",
            str(archive),
            "--run-id",
            "t156-rename-trial",
            "--leagues",
            "10",
        ],
    )
    with responses.RequestsMock() as requests:
        cloud_feeds.main()
    assert len(requests.calls) == 0
    assert "2 个技术分片、3 条技术行" in summary.read_text()
    restored = tmp_path / "restored/zucai.db"
    cloud_feeds.restore_feeds(archive, restored)
    assert restore_rows(restored, archive, release=release)["match_stats"] == 3
    assert {table: _rows(restored, table) for table in tables} == before
    teams = _rows(restored, "teams")
    assert [(pk, name) for pk, name, _ in teams] == list(
        zip((3, 4, 5, 6), (*NAMES, "apif:team:990103", "第三支球队"), strict=True)
    )
    for (pk, _, labels), provider in zip(teams[:2], (990101, 990102), strict=True):
        assert pk in (3, 4)
        assert set(json.loads(labels)) == {
            f"{RENAMED_NATIONAL_PREFIX}{provider}",
            f"apif:国际友谊赛:team:{provider}",
        }

    audit_path = restored.parent / SCOPED_AUDIT
    audit_before = audit_path.read_bytes()
    with audit_path.open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 2
    for expected_id, row in enumerate(rows, start=3):
        assert row["reason"] == "scoped_national_renamed" and row["matches_rekeyed"] == "0"
        evidence = json.loads(row["alias_source"])
        assert (
            int(row["provisional_team_row_id"]) == evidence["canonical_team_row_id"] == expected_id
        )
        assert evidence["previous_name"] == f"apif:team:{row['team_id']}"
        assert evidence["verified_utc"] and evidence["entry"]["approved_utc"]
    repeat = scoped.reconcile_scoped(restored, ["10"], "same-approval")
    assert repeat["status"] == "complete" and repeat["decisions"] == []
    assert audit_path.read_bytes() == audit_before

    engine = get_engine(restored)
    observed = datetime.fromisoformat(STEADY)
    sale = JcMatch(
        "jc:156020",
        date(2026, 10, 29),
        "周四001",
        "国际赛",
        *NAMES,
        datetime.fromisoformat(kickoff),
        [],
    )
    with session_scope(engine) as session:
        assert save_schedule(session, [sale], observed, aliases={}) == (1, 0)
    engine.dispose()
    assert _rows(restored, "teams") == teams
    assert link_late_national_sales(restored, STEADY) == {"linked": 1, "unresolved": []}
    with closing(sqlite3.connect(restored)) as db:
        assert _match(db, sale.match_id) == (3, 4, "apif:156020")
        assert _match(db, APIF) == (3, 4, None)


@pytest.mark.parametrize("league", ["英超", "U20亚洲杯"])
def test_existing_same_name_in_the_wrong_category_still_blocks(unnamed, league):
    with closing(sqlite3.connect(unnamed)) as db, db:
        db.execute("INSERT INTO teams VALUES(1,?,'[]')", (NAMES[0],))
        _add_match(db, "jc:156030", league, (1, 5), FUTURE)
    decisions = scoped.reconcile_scoped(unnamed, ["10"], "name-conflict")["decisions"]
    assert any(
        row["team_id"] == "990101" and "非成年男子国家队赛事" in row["reason"] for row in decisions
    )
    with closing(sqlite3.connect(unnamed)) as db:
        assert _match(db, APIF) == (3, 4, None)
        assert db.execute("SELECT name,aliases FROM teams WHERE id=3").fetchone() == (
            "apif:team:990101",
            "[]",
        )


def test_named_provider_row_does_not_authorize_a_new_league_or_category(unnamed):
    result = scoped.reconcile_scoped(unnamed, ["10"], "approved-friendlies")
    assert result["status"] == "complete" and result["linked"] == result["rekeyed_matches"] == 0
    engine = get_engine(unnamed)
    with session_scope(engine) as session:
        teams = _Teams(session, {})
        side = teams.resolve(session, "世预赛亚洲区", 990101, kickoff_utc=FUTURE)
        assert side.team.id == 3 and side.binding is None
        exclusion = Exclusion("世预赛亚洲区", "990101", "样本排除", None)
        assert excluded_database_matches(
            session, {(exclusion.league, exclusion.team_id): exclusion}
        ) == {
            "apif:156003": (exclusion,),
        }
        with pytest.raises(ValueError, match="赛事类别冲突"):
            teams.resolve(session, "英超", 990101, kickoff_utc=FUTURE)
        for league, name in [
            ("英超", NAMES[0]),
            ("国际赛", NAMES[0] + "队"),
            ("国际赛", f"{RENAMED_NATIONAL_PREFIX}990101"),
        ]:
            sale = JcMatch(
                "jc:156040",
                date(2026, 10, 25),
                "周日001",
                league,
                name,
                NAMES[1],
                datetime.fromisoformat(FUTURE),
                [],
            )
            with pytest.raises(ValueError, match="已定名的成年男子国家队不符"):
                save_schedule(session, [sale], datetime.fromisoformat(STEADY), aliases={})
    engine.dispose()
    denied = scoped.reconcile_scoped(unnamed, ["30"], "unapproved-league")
    assert denied["status"] == "partial" and denied["rekeyed_matches"] == 0
    assert "不在已批准国家队适用范围" in denied["decisions"][0]["reason"]
    later = scoped.reconcile_scoped(unnamed, ["7"], "approved-afc-cup")
    assert later["status"] == "complete" and later["rekeyed_matches"] == 0
    assert [row["reason"] for row in later["decisions"]] == ["scoped_national_binding_added"]
    assert scoped.reconcile_scoped(unnamed, ["7"], "same-afc-approval")["decisions"] == []
