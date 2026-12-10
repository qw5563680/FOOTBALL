"""Offline owner approvals and in-place identity changes for SFC club names."""

import csv
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from zucai import sfc_notice_approvals
from zucai.db import get_engine, init_db, session_scope
from zucai.models import CoachTenure, Match, MatchStat, Result, Team
from zucai.sfc_notice_approvals import evidence_digest, load_approvals
from zucai.sources.api_common import ApiGame
from zucai.sources.apif_ingest import _Teams, import_apif_games
from zucai.sources.apif_scoped_reconcile import reconcile_scoped
from zucai.stats_people_store import migrate_people

LEAGUE = "欧罗巴"
PROVIDER_ID = "89001"
OPPONENT_ID = "89002"
PLACEHOLDER = f"apif:team:{PROVIDER_ID}"
CANONICAL = "北岸竞技"
OPPONENT = "东港联"
MATCH_ID = "apif:900001"
KICKOFF = "2026-12-10T17:45:00.000000Z"
HISTORIC = "2026-11-23T17:45:00.000000Z"
CAPTURED = "2026-11-24T12:00:00.000000Z"
APPROVED = "2026-12-08T10:00:00Z"
REVIEW = "https://github.com/qw5563680/FOOTBALL/pull/999999"
AUDIT = "state/audit/apif_scoped_identity_merges.csv"
POLICY = {"leagues": [LEAGUE], "category": "club/men/senior/first"}


def _write(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def review(tmp_path, monkeypatch):
    class ApprovalClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 9, 12, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(sfc_notice_approvals, "datetime", ApprovalClock)
    evidence = {
        "issue_no": "26999",
        "seq": 2,
        "side": "home",
        "listed_name": "北岸",
        "provider_listed_team_id": "99001",
        "match_id": MATCH_ID,
        "kickoff_utc": KICKOFF,
        "home_team_id": 1,
        "away_team_id": 2,
        "opponent": OPPONENT,
        "opponent_provider_team_id": OPPONENT_ID,
        "data_commit": "1" * 40,
        "files": {
            "state/sfc/26999.json": "2" * 64,
            "state/matches.jsonl": "3" * 64,
            "state/teams.jsonl": "4" * 64,
        },
        "notice_url": "https://www.sporttery.cn/ctzc/zcgg/20261201/10057069.html",
        "notice_sha256": "5" * 64,
        "notice_name": CANONICAL,
        "provider_team_id": PROVIDER_ID,
        "league": LEAGUE,
        "observed_utc": "2026-12-07T10:00:00Z",
    }
    metadata = {
        "status": "approved",
        "approved_by": "qw5563680",
        "approved_utc": APPROVED,
        "approval_pr": REVIEW,
    }
    decision = {
        **metadata,
        "provider_team_id": PROVIDER_ID,
        "league": LEAGUE,
        "canonical": CANONICAL,
        "evidence": evidence,
        "evidence_sha256": evidence_digest(evidence),
    }
    aliases = {
        LEAGUE: {
            PROVIDER_ID: {
                **metadata,
                "canonical": CANONICAL,
                "binding_scope": POLICY,
                "t175_evidence_sha256": decision["evidence_sha256"],
            },
            OPPONENT_ID: {**metadata, "canonical": OPPONENT, "binding_scope": POLICY},
        }
    }
    alias_file, approval_file = tmp_path / "aliases.json", tmp_path / "approvals.json"
    _write(alias_file, aliases)
    _write(approval_file, {"version": 1, "decisions": [decision]})
    return aliases, alias_file, decision, approval_file


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "data" / "feeds.db"
    engine = get_engine(path)
    init_db(engine)
    migrate_people(engine)
    try:
        with session_scope(engine) as session:
            session.add_all(
                [
                    Team(id=1, name=PLACEHOLDER, aliases=[]),
                    Team(id=2, name=OPPONENT, aliases=[f"apif:{LEAGUE}:team:{OPPONENT_ID}"]),
                    Team(id=3, name="西湾体育", aliases=[]),
                ]
            )
            session.flush()
            session.add_all(
                [
                    Match(
                        match_id=MATCH_ID,
                        source="apif",
                        league=LEAGUE,
                        home_team_id=1,
                        away_team_id=2,
                        kickoff_utc=KICKOFF,
                        status="scheduled",
                    ),
                    Match(
                        match_id="apif:900010",
                        source="apif",
                        league=LEAGUE,
                        home_team_id=2,
                        away_team_id=1,
                        kickoff_utc=HISTORIC,
                        status="finished",
                    ),
                    Match(
                        match_id="apif:900011",
                        source="apif",
                        league="欧协联",
                        home_team_id=1,
                        away_team_id=3,
                        kickoff_utc=HISTORIC,
                        status="finished",
                    ),
                ]
            )
            session.flush()
            session.add(
                Result(match_id="apif:900010", home_goals=1, away_goals=2, available_utc=CAPTURED)
            )
            session.add(
                MatchStat(
                    provider="apif",
                    provider_fixture_id="900010",
                    endpoint="statistics",
                    record_key="away:shots_on_goal",
                    match_id="apif:900010",
                    team_id=1,
                    provider_team_id=int(PROVIDER_ID),
                    side="away",
                    period_basis="90",
                    extra_time_included=False,
                    eligible_90=True,
                    captured_utc=CAPTURED,
                    available_utc=None,
                    availability_basis="backfilled",
                    raw_sha256="6" * 64,
                    raw_location="offline/technical-fixture.json",
                    parser_version="test-fixture",
                    version=1,
                    stat_key="shots_on_goal",
                    raw_value=4,
                    value=4,
                    unit="count",
                )
            )
            session.add(
                CoachTenure(
                    provider="apif",
                    record_key="offline-coach-tenure",
                    captured_utc=CAPTURED,
                    available_utc=CAPTURED,
                    availability_basis="captured",
                    raw_sha256="7" * 64,
                    raw_location="offline/coach-fixture.json",
                    provider_team_id=int(PROVIDER_ID),
                    provider_team_name="Constructed North Coast",
                    team_id=1,
                    coach_id=9001,
                    coach_name="Constructed Coach",
                    start_date="2026-07-01",
                    last_captured_utc=CAPTURED,
                )
            )
    finally:
        engine.dispose()
    return path


def _snapshot(database):
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        return {
            table: db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
            for table in ("teams", "matches", "results", "match_stats", "coach_tenures")
        }


def _apply(database, review, run="offline-first"):
    _, aliases, _, approvals = review
    return reconcile_scoped(
        database, ["3"], run, aliases_path=aliases, notice_approvals_path=approvals
    )


def _import_witness(database, aliases):
    kickoff = datetime.fromisoformat(KICKOFF)
    result = ApiGame(
        provider="apif",
        provider_match_id=900001,
        competition_code="3",
        league=LEAGUE,
        kickoff_utc=kickoff,
        status="FT",
        home_raw="Constructed North Coast",
        away_raw="Constructed East Port",
        home_provider_id=int(PROVIDER_ID),
        away_provider_id=int(OPPONENT_ID),
        full=(2, 1),
        half=(1, 0),
        regular_time_basis="regular",
    )
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            return import_apif_games(
                session, [result], seen=kickoff + timedelta(hours=3), assume=None, aliases=aliases
            )
    finally:
        engine.dispose()


@pytest.mark.parametrize("missing", ["approved_by", "approved_utc", "approval_pr"])
def test_owner_approval_requires_all_three_receipt_fields(database, review, missing):
    _, _, decision, approval_file = review
    del decision[missing]
    _write(approval_file, {"version": 1, "decisions": [decision]})
    before = _snapshot(database)
    with pytest.raises(ValueError, match="批准记录"):
        _apply(database, review)
    assert _snapshot(database) == before


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("approved_by", "not-the-owner", "所有者批准"),
        ("approved_utc", "2026-12-08T10:00:00", "UTC"),
        ("approved_utc", "2026-12-06T10:00:00Z", "早于证据观察"),
        ("approved_utc", "9999-01-01T00:00:00Z", "晚于当前时间"),
        ("approval_pr", "https://github.com/wrong/FOOTBALL/pull/42", "approval_pr"),
        ("evidence_sha256", "8" * 64, "提案指纹"),
    ],
)
def test_owner_approval_validates_author_time_link_and_evidence_hash(review, field, value, reason):
    _, _, decision, approval_file = review
    decision[field] = value
    _write(approval_file, {"version": 1, "decisions": [decision]})
    with pytest.raises(ValueError, match=reason):
        load_approvals(approval_file)


@pytest.mark.parametrize(
    ("change", "parameters", "reason"),
    [
        ("UPDATE teams SET name=? WHERE id=1", ("改动后的临时名字",), "临时身份名称"),
        ("UPDATE teams SET aliases=? WHERE id=1", ('["曾用简称"]',), "临时身份名称"),
        ("DELETE FROM matches WHERE match_id=?", (MATCH_ID,), "证据比赛"),
        ("UPDATE matches SET kickoff_utc=? WHERE match_id=?", (HISTORIC, MATCH_ID), "证据比赛"),
        ("UPDATE matches SET league=? WHERE match_id=?", ("欧协联", MATCH_ID), "证据比赛"),
        ("UPDATE matches SET status='cancelled' WHERE match_id=?", (MATCH_ID,), "证据比赛"),
        (
            "UPDATE matches SET home_team_id=2,away_team_id=1 WHERE match_id=?",
            (MATCH_ID,),
            "证据比赛",
        ),
        ("UPDATE teams SET aliases='[]' WHERE id=2", (), "对手不再是本赛事已绑定"),
        (
            "UPDATE teams SET aliases=? WHERE id=2",
            (json.dumps([f"apif:{LEAGUE}:team:{OPPONENT_ID}", f"apif:{LEAGUE}:team:1"]),),
            "对手不再是本赛事已绑定",
        ),
        ("UPDATE teams SET name=? WHERE id=3", (CANONICAL,), "通知名或接口编号已由其他球队占用"),
        (
            "UPDATE teams SET aliases=? WHERE id=3",
            (json.dumps([CANONICAL + "队"], ensure_ascii=False),),
            "通知名或接口编号已由其他球队占用",
        ),
        (
            "UPDATE teams SET aliases=? WHERE id=3",
            (json.dumps([f"apif:欧协联:team:{PROVIDER_ID}"]),),
            "通知名或接口编号已由其他球队占用",
        ),
    ],
    ids=[
        "placeholder-name",
        "placeholder-alias",
        "match-removed",
        "kickoff-changed",
        "league-changed",
        "match-cancelled",
        "orientation-reversed",
        "opponent-unbound",
        "opponent-binding-ambiguous",
        "canonical-owned",
        "normalized-alias-owned",
        "other-league-provider-id-owned",
    ],
)
def test_apply_rechecks_current_identity_and_audits_refusal(
    database, review, change, parameters, reason
):
    with closing(sqlite3.connect(database)) as db, db:
        db.execute(change, parameters)
    before = _snapshot(database)
    report = _apply(database, review)
    assert report["status"] == "partial"
    (refusal,) = [row for row in report["decisions"] if row["team_id"] == PROVIDER_ID]
    assert reason in refusal["reason"]
    with (database.parent / AUDIT).open(encoding="utf-8", newline="") as stream:
        (record,) = [row for row in csv.DictReader(stream) if row["team_id"] == PROVIDER_ID]
    assert record["reason"] == refusal["reason"]
    assert _snapshot(database) == before


@pytest.mark.parametrize("marker", [False, True])
def test_alias_file_alone_cannot_create_or_bind_an_unnamed_club(
    database, review, monkeypatch, marker
):
    aliases, alias_file, _, approval_file = review
    _write(approval_file, {"version": 1, "decisions": []})
    monkeypatch.setattr(sfc_notice_approvals, "PATH", approval_file)
    if not marker:
        del aliases[LEAGUE][PROVIDER_ID]["t175_evidence_sha256"]
        _write(alias_file, aliases)
    before = _snapshot(database)
    report = _apply(database, review)
    assert report["status"] == "partial"
    (refusal,) = [row for row in report["decisions"] if row["team_id"] == PROVIDER_ID]
    assert ("所有者批准" if marker else "规范身份缺失") in refusal["reason"]
    imported = _import_witness(database, aliases)
    assert imported["rejected_rows"] == 1 and imported["inserted"] == 0
    assert _snapshot(database) == before


@pytest.mark.parametrize("category", [None, "national/men/senior/standard"])
def test_unscoped_or_miscategorized_alias_cannot_get_around_club_approval(
    database, review, category
):
    aliases, _, _, _ = review
    entry = aliases[LEAGUE][PROVIDER_ID]
    del entry["t175_evidence_sha256"]
    scope = entry.pop("binding_scope")
    provider = PROVIDER_ID
    reason = "已有独立球队身份"
    if category:
        del aliases[LEAGUE][PROVIDER_ID]
        provider = "99010"
        aliases[LEAGUE][provider] = dict(entry, binding_scope=dict(scope, category=category))
        reason = "俱乐部规范身份缺失"
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            with pytest.raises(ValueError, match=reason):
                _Teams(session, aliases).resolve(
                    session, LEAGUE, int(provider), kickoff_utc=KICKOFF
                )
    finally:
        engine.dispose()


def test_apply_refuses_a_stored_opponent_binding_that_is_no_longer_approved(database, review):
    aliases, alias_file, _, _ = review
    aliases[LEAGUE][OPPONENT_ID] = {
        "status": "proposed",
        "canonical": OPPONENT,
        "binding_scope": {"leagues": ["欧协联"], "category": "club/men/senior/first"},
    }
    _write(alias_file, aliases)
    before = _snapshot(database)
    result = _apply(database, review)
    assert result["status"] == "partial" and _snapshot(database) == before
    assert "对手的本赛事批准与当前绑定冲突" in result["decisions"][0]["reason"]


def test_approved_notice_reuses_team_row_and_apif_can_import_result(database, review, monkeypatch):
    aliases, _, decision, approval_file = review
    monkeypatch.setattr(sfc_notice_approvals, "PATH", approval_file)
    before = _snapshot(database)
    # An approval can only take effect after explicit scoped reconciliation.
    assert _import_witness(database, aliases)["rejected_rows"] == 1
    assert _snapshot(database) == before

    result = _apply(database, review)
    assert result["status"] == "complete" and result["rekeyed_matches"] == result["linked"] == 0
    audit = database.parent / AUDIT
    with audit.open(encoding="utf-8", newline="") as stream:
        (row,) = list(csv.DictReader(stream))
    assert row["reason"] == "scoped_sfc_notice_renamed"
    assert row["team_id"] == PROVIDER_ID and row["canonical"] == CANONICAL
    source = json.loads(row["alias_source"])
    assert source["previous_name"] == PLACEHOLDER and source["canonical_team_row_id"] == 1
    assert source["affected_matches"] == 3  # Includes all references, even in another league.
    assert source["t175_approval"] == decision

    renamed = _snapshot(database)
    (team_id, name, alias_json), *other_teams = renamed["teams"]
    assert team_id == 1 and name == CANONICAL and other_teams == before["teams"][1:]
    assert set(json.loads(alias_json)) == {
        f"apif:{LEAGUE}:team:{PROVIDER_ID}",
        f"apif:sfc-notice-renamed:team:{PROVIDER_ID}",
    }
    assert {key: value for key, value in renamed.items() if key != "teams"} == {
        key: value for key, value in before.items() if key != "teams"
    }
    assert renamed["matches"][0][3:5] == (1, 2)

    audit_bytes = audit.read_bytes()
    again = _apply(database, review, "offline-repeat")
    assert again["status"] == "complete" and again["decisions"] == []
    assert _snapshot(database) == renamed and audit.read_bytes() == audit_bytes

    imported = _import_witness(database, aliases)
    assert imported["rejected_rows"] == 0 and imported["unmatched_names"] == []
    with closing(sqlite3.connect(database)) as db:
        assert db.execute(
            "SELECT home_team_id,away_team_id,status FROM matches WHERE match_id=?", (MATCH_ID,)
        ).fetchone() == (1, 2, "finished")
        assert db.execute(
            "SELECT home_goals,away_goals FROM results WHERE match_id=?", (MATCH_ID,)
        ).fetchone() == (2, 1)
        assert db.execute("SELECT count(*) FROM teams").fetchone() == (3,)
