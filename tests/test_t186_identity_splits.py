"""One APIF club in two competitions; only synthetic approvals are applied."""

import csv
import hashlib
import json
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from test_apif_ingest import game, ingest
from test_apif_reconcile import seed as ordinary_seed  # noqa: F401
from test_t154_trial_restore import _archive, _run_cli
from test_t155_people_identity import _people, _start_ordinary
from zucai import cloud_feeds, identity_people_check, identity_trial
from zucai.db import get_engine, init_db, session_scope
from zucai.identity_splits import main, propose, split_counts
from zucai.injuries_storage import injury_content_sha256
from zucai.models import (
    ApifFixtureIndex,
    Match,
    MatchEvent,
    MatchHalfStat,
    MatchInjury,
    MatchLineup,
    MatchStat,
    Team,
)
from zucai.sources.apif_reconcile import reconcile
from zucai.sources.apif_scoped_reconcile import reconcile_scoped
from zucai.stats_match_identity import verified_match_groups
from zucai.stats_people_identity import PeopleIdentity
from zucai.stats_rows import restore_rows

NOW = datetime(2026, 11, 11, tzinfo=UTC)
TARGET = "亚冠乙"
PID = "95911"
CATEGORY = "club/men/senior/first"
SCOPE = dict(leagues=[TARGET], category=CATEGORY)
APPROVED = dict(
    status="approved",
    approved_by="offline",
    approved_utc=NOW.isoformat(),
    approval_pr="https://github.com/qw5563680/FOOTBALL/pull/99",
)
SOURCE = "沙职"
TABLES = ("match_stats", "match_half_stats", "match_events", "match_lineups", "match_injuries")


def _seed_details(session):
    clock = NOW - timedelta(days=10)
    fixture = "apif:101"
    base = dict(
        provider="apif",
        provider_fixture_id="101",
        match_id=fixture,
        team_id=3,
        provider_team_id=int(PID),
        side="home",
        record_key="sample",
        captured_utc=NOW,
        availability_basis="backfilled",
        raw_sha256="d" * 64,
        raw_location="fixture:t186",
        parser_version="sample",
        version=1,
    )
    score = dict(base, period_basis="90", eligible_90=True, extra_time_included=False)
    half = dict(score, period_basis="1h", eligible_90=False)
    raw = {"player": {"id": 11}}
    session.add_all(
        [
            MatchStat(**score, endpoint="statistics", stat_key="shots", unit="count"),
            MatchHalfStat(**half, endpoint="statistics_half", stat_key="shots", unit="count"),
            MatchEvent(**score, endpoint="events", value={}, raw_value={}),
            MatchLineup(
                **score,
                endpoint="lineups",
                role="team",
                value={},
                raw_value={},
                captured_before_kickoff=False,
            ),
            MatchInjury(
                **base,
                endpoint="injuries",
                raw_value=raw,
                provider_season=2026,
                injury_type="Questionable",
                league=TARGET,
                fixture_kickoff_utc=clock,
                captured_day=NOW.date().isoformat(),
                last_captured_utc=NOW,
                captured_before_kickoff=False,
                content_sha256=injury_content_sha256(
                    raw, dict(match_id=fixture, team_id=3, side="home")
                ),
            ),
            ApifFixtureIndex(
                provider_fixture_id="101",
                match_id=fixture,
                league=TARGET,
                kickoff_utc=clock,
                provider_league_id=18,
                season=2026,
                home_provider_id=int(PID),
                away_provider_id=95912,
                home_team_id=3,
                away_team_id=2,
                captured_utc=NOW,
                evidence={"source": "fixture"},
                raw_location="fixture:t186",
                raw_sha256="f" * 64,
                parser_version="sample",
            ),
        ]
    )


@pytest.fixture
def split(tmp_path, monkeypatch):
    db = tmp_path / "data/feeds.db"
    engine = get_engine(db)
    init_db(engine)
    with session_scope(engine) as session:
        session.add_all(
            [
                Team(id=1, name="甲队", aliases=[f"apif:{SOURCE}:team:{PID}"]),
                Team(id=2, name="乙队", aliases=[f"apif:{TARGET}:team:95912"]),
                Team(id=3, name=f"apif:team:{PID}", aliases=[]),
            ]
        )
        session.flush()
        # Exercise manual review for missing rounds without an earlier 48-hour veto.
        for mid, home, days in [
            ("apif:101", 3, 10),
            ("apif:102", 3, 8),
            ("apif:103", 3, 6),
            ("fd:1", 1, 10),
            ("fd:2", 1, 4),
        ]:
            session.add(
                Match(
                    match_id=mid,
                    source=mid.split(":")[0],
                    league=TARGET,
                    home_team_id=home,
                    away_team_id=2,
                    kickoff_utc=NOW - timedelta(days=days),
                    status="finished",
                )
            )
        session.flush()
        _seed_details(session)
    engine.dispose()
    aliases = tmp_path / "aliases.json"
    aliases.write_text(json.dumps({SOURCE: {PID: dict(canonical="甲队", **APPROVED)}}))
    monkeypatch.setattr("zucai.sources.apif_reconcile.ALIASES", aliases)
    return db, aliases


def _approve(path, entry):
    aliases = json.loads(path.read_bytes())
    aliases[TARGET] = {PID: dict(entry, **APPROVED)}
    path.write_text(json.dumps(aliases))


@pytest.mark.parametrize("scoped", [False, True])
def test_t186_owner_report_to_manual_merge_moves_every_table(split, tmp_path, scoped):
    db, aliases = split
    frozen = [db.parent / p for p in ("runs/one/predictions.json", "scoreboard.csv", "paper.json")]
    for path in frozen:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"frozen")
    out = tmp_path / "review"
    original = [p.read_bytes() for p in (db, aliases)]
    main(
        [
            "--database",
            str(db),
            "--aliases",
            str(aliases),
            "--as-of",
            NOW.isoformat(),
            "--out",
            str(out),
        ]
    )
    assert original == [p.read_bytes() for p in (db, aliases)]
    assert split_counts(db, aliases_path=aliases) == dict(
        identities=1,
        matches=3,
        approved_pending=0,
        automatic_pending=0,
        review={"轮次不知道": dict(groups=1, identities=1)},
    )
    report = json.loads((out / "proposals.json").read_bytes())
    (row,) = report["proposed"]
    assert not report["rejected"]
    assert row["count"] == 3 and row["technical"] == 1 and row["any_detail"] == 1
    assert row["sources"][0]["team_category"] == row["target_category"] == CATEGORY
    assert row["sources"][0]["pointer"] == f"/{SOURCE}/{PID}"
    assert (out / "owners.md").read_text().count("甲队") == 1
    entry = json.loads((out / "approvals.proposed.json").read_bytes())[TARGET][PID]
    assert entry["status"] == "proposed" and entry["binding_scope"] == SCOPE
    assert entry["approved_by"] is entry["approved_utc"] is entry["approval_pr"] is None
    assert reconcile(db, "before")["merged_teams"] == 0 and original[0] == db.read_bytes()
    _approve(aliases, entry)

    def run(name):
        return (
            reconcile_scoped(db, ["18"], name, aliases_path=aliases)
            if scoped
            else reconcile(db, name)
        )

    result = run("first")
    assert result["rekeyed_matches"] == 3, result
    assert split_counts(db, aliases_path=aliases) == dict(
        identities=0, matches=0, approved_pending=0, automatic_pending=0, review={}
    )
    with sqlite3.connect(db) as conn:
        assert conn.execute("select id from teams where id=3").fetchone() is None
        assert conn.execute("select count(*) from matches where home_team_id=1").fetchone() == (5,)
        for table in TABLES:
            assert conn.execute(f"select team_id from {table}").fetchall() == [(1,)]
        assert conn.execute("select home_team_id from apif_fixture_index").fetchall() == [(1,)]
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        assert conn.execute("select content_sha256 from match_injuries").fetchone()[
            0
        ] == injury_content_sha256(
            {"player": {"id": 11}}, dict(match_id="apif:101", side="home", team_id=1)
        )
    engine = get_engine(db)
    with session_scope(engine) as session:
        groups = verified_match_groups(session)
        assert groups["apif:101"] == {"apif:101", "fd:1"}
        ids = {m for (m,) in session.execute(select(Match.match_id))}
        assert len({groups.get(key, frozenset({key})) for key in ids}) == 4
    engine.dispose()
    path = "apif_scoped_identity_merges.csv" if scoped else "apif_identity_merges.csv"
    rows = list(csv.DictReader((db.parent / "state/audit" / path).read_text().splitlines()))
    (audit,) = [r for r in rows if r["run_id"] == "first"]
    evidence = json.loads(audit["alias_source"])
    assert evidence["technical_rows"] == dict.fromkeys([*TABLES, "apif_fixture_index"], 1)
    assert evidence["verified_groups"] == [["apif:101", "fd:1"]]
    before = hashlib.sha256(db.read_bytes()).digest()
    assert run("again")["rekeyed_matches"] == 0
    assert hashlib.sha256(db.read_bytes()).digest() == before
    assert all(p.read_bytes() == b"frozen" for p in frozen)


@pytest.mark.parametrize(
    ("problem", "reason"),
    [
        ("double", "多支正式球队"),
        ("wrong", "类别不同"),
        ("absent", "未唯一登记"),
        ("collision", "另一接口编号"),
        ("youth", "队名标记"),
    ],
)
def test_t186_refuses_ambiguous_out_of_scope_or_wrong_category(split, problem, reason):
    db, path = split
    mapping = json.loads(path.read_bytes())
    with sqlite3.connect(db) as conn:
        if problem == "double":
            conn.execute(
                "INSERT INTO teams VALUES(4,'丙',?)", (json.dumps([f"apif:日职:team:{PID}"]),)
            )
        if problem in {"wrong", "absent"}:
            conn.execute(
                "UPDATE matches SET league=?", ("国际友谊赛" if problem == "wrong" else "未登记",)
            )
        if problem == "collision":
            conn.execute(
                "UPDATE teams SET aliases=? WHERE id=1",
                (json.dumps([f"apif:{SOURCE}:team:{PID}", f"apif:{TARGET}:team:8"]),),
            )
        if problem == "youth":
            mapping[SOURCE][PID]["name"] = "Test U21"
    path.write_text(json.dumps(mapping))
    before = db.read_bytes(), path.read_bytes()
    report = propose(db, NOW, aliases_path=path)
    assert not report["proposed"] and not report["entries"]
    assert reason in report["rejected"][0]["reason"]
    assert before == (db.read_bytes(), path.read_bytes())


@pytest.mark.parametrize("block", ["reference", "ambiguous", "bad_side"])
def test_t186_failure_or_retained_reference_does_not_block_another_team(split, block):
    db, path = split
    _approve(path, dict(canonical="甲队", binding_scope=SCOPE))
    mapping = json.loads(path.read_bytes())
    mapping[TARGET]["95913"] = dict(canonical="丙队", binding_scope=SCOPE, **APPROVED)
    path.write_text(json.dumps(mapping))
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO teams VALUES(4,'丙队','[]'),(5,'apif:team:95913','[]')")
        conn.execute(
            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) VALUES('apif:999','apif',?,5,2,'2026-05-01T17:00:00Z','finished')",
            (TARGET,),
        )
        if block == "reference":
            conn.execute("CREATE TABLE frozen_team(team_id INTEGER REFERENCES teams(id))")
            conn.execute("INSERT INTO frozen_team VALUES(3)")
        elif block == "ambiguous":
            conn.execute(
                "UPDATE matches SET kickoff_utc=(SELECT kickoff_utc FROM matches "
                "WHERE match_id='fd:1') WHERE match_id='fd:2'"
            )
        else:
            conn.execute("UPDATE match_lineups SET side='away'")
    result = reconcile(db, "one-team")
    with sqlite3.connect(db) as conn:
        assert conn.execute("select id from teams where id=3").fetchone() == (3,)
        assert conn.execute(
            "select home_team_id from matches where match_id='apif:999'"
        ).fetchone() == (4,)
        assert conn.execute("select team_id from match_stats").fetchone() == (
            (1,) if block == "reference" else (3,)
        )
    row = next(
        r
        for r in csv.DictReader(
            (db.parent / "state/audit/apif_identity_merges.csv").read_text().splitlines()
        )
        if r["team_id"] == PID
    )
    if block == "reference":
        assert json.loads(row["alias_source"])["remaining_references"] == {"frozen_team": 1}
    else:
        assert result["skipped_conflicts"] == 1 and row["matches_rekeyed"] == "0"


@pytest.mark.parametrize("delay", [None, timedelta(hours=3)])
def test_t186_approved_competition_ingest_uses_existing_club(tmp_path, delay):
    engine = get_engine(tmp_path / "feeds.db")
    init_db(engine)
    with session_scope(engine) as s:
        s.add_all(
            [
                Team(id=1, name="甲队", aliases=[f"apif:{SOURCE}:team:{PID}"]),
                Team(id=2, name="乙队", aliases=[]),
            ]
        )
    with session_scope(engine) as s:
        mapping = {
            TARGET: {
                PID: dict(canonical="甲队", binding_scope=SCOPE, **APPROVED),
                "552": dict(canonical="乙队", **APPROVED),
            }
        }
        result = ingest(
            s,
            game(league=TARGET, competition_code="18", home_provider_id=int(PID)),
            mapping=mapping,
            assume=delay,
        )
        assert result["inserted"] == 1, result
        assert s.get(Match, "apif:91001").home_team_id == 1
        assert not s.scalar(select(Team).where(Team.name == f"apif:team:{PID}"))
    engine.dispose()


@pytest.mark.parametrize("approved", [True, False])
def test_t186_ordinary_t154_trial_restores_old_shard(request, tmp_path, monkeypatch, approved):
    _, aliases = request.getfixturevalue("ordinary_seed")
    mapping = json.loads(aliases.read_bytes())
    if approved:
        mapping["英超"]["9101"].update(APPROVED)
    else:
        mapping["英超"]["9101"]["evidence"] = [{"kind": "fixture"}]
    aliases.write_text(json.dumps(mapping))
    monkeypatch.setattr("zucai.stats_scoped_identity.ALIASES", aliases)
    archive, release, _, _ = _archive(request, "reconcile", tmp_path, monkeypatch, affected=True)
    monkeypatch.setattr(identity_trial, "ReleaseStore", lambda: release)
    monkeypatch.setenv("ZUCAI_DB", str(tmp_path / "work/data/zucai.db"))
    _run_cli(monkeypatch, tmp_path / "work", archive, "reconcile")
    rows = csv.DictReader(
        (archive / "state/audit/apif_identity_merges.csv").read_text().splitlines()
    )
    merged = next(row for row in rows if row["league"] == "欧罗巴" and row["team_id"] == "9101")
    assert json.loads(merged["alias_source"])["technical_rows"]["match_stats"] == 1
    restored = tmp_path / "again/data/feeds.db"
    cloud_feeds.restore_feeds(archive, restored)
    assert restore_rows(restored, archive, release=release)["match_stats"] == 1
    with sqlite3.connect(restored) as db:
        assert db.execute("select team_id from match_stats").fetchall() == [(1,)]

    def projection(file):
        engine = get_engine(file)
        try:
            with session_scope(engine) as session:
                resolver = PeopleIdentity(session, aliases_path=aliases)
                clock = NOW.isoformat()
                return resolver.project("apif", 9101, 10, low=clock, high=clock)
        finally:
            engine.dispose()

    fields = ("league", "team_id", "provisional_team_row_id", "canonical")
    redirect_path = "state/audit/apif_scoped_identity_merges.csv"
    redirects = list(csv.DictReader((archive / redirect_path).read_text().splitlines()))
    link = next(r for r in redirects if r["league"] == "欧罗巴" and r["team_id"] == "9101")
    assert link["reason"] == "ordinary_identity_merged"
    assert all(link[k] == merged[k] for k in fields)
    if approved:
        assert projection(restored) == (1, None)

    # T154 receipts use a different file. Changing only this disposable sidecar
    # must not change technical restore. Never edit the published manifest.
    legacy = tmp_path / "legacy/data/feeds.db"
    cloud_feeds.restore_feeds(archive, legacy)
    ordinary = legacy.parent / "state/audit/apif_identity_merges.csv"
    records = list(csv.DictReader(ordinary.read_text().splitlines()))
    with ordinary.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        for row in records:
            if row["reason"] in {"merged", "merged_and_linked"}:
                row["alias_source"] = "{}"
            writer.writerow(row)
    before = ordinary.read_bytes()
    assert restore_rows(legacy, archive, release=release)["match_stats"] == 1
    assert legacy.read_bytes() == restored.read_bytes()
    assert ordinary.read_bytes() == before
    if approved:
        assert projection(legacy) == (None, "missing_merge_evidence")


def test_t186_personnel_evidence_counts_records_and_both_transfer_sides(request, tmp_path):
    case = _start_ordinary(request.getfixturevalue("ordinary_seed"))
    db, aliases, run, pid, old, new, second, other, target, league = case
    _people(db, provider=pid, old=old, second=second, second_local=other, league=league)
    before = tmp_path / "before/feeds.db"
    before.parent.mkdir()
    before.write_bytes(db.read_bytes())
    plan = dict(
        trial=dict(
            applied=[
                dict(provider_team_id=str(pid), canonical_team_row_id=new),
                dict(provider_team_id=str(second), canonical_team_row_id=target),
            ],
            differences=[],
            approved_pending_after=0,
        )
    )
    run(db, "personnel")
    kwargs = dict(before_aliases=aliases, after_aliases=aliases)
    report = identity_people_check.compare(before, db, plan, **kwargs)
    assert set(report["before"]) == {"player_transfers", "coach_tenures", "team_squad_snapshots"}
    for table, row in report["after"].items():
        prior = report["before"][table]
        assert prior["missing_merge_evidence"] == row["missing_merge_evidence"] == 0
        assert prior["projected"] == 0
        assert row["records"] == 1
        assert row["affected"] == row["projected"] == (2 if table == "player_transfers" else 1)
        assert not row["unresolved_sides"]
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM player_transfers")
    with pytest.raises(ValueError, match="人员原始记录不同"):
        identity_people_check.compare(before, db, plan, **kwargs)
