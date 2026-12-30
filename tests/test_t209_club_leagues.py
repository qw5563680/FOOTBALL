"""T209-1: one cross-competition decision, using only synthetic fixtures."""

import csv
import json
import sqlite3
from datetime import datetime, timedelta

import pytest

from test_apif_ingest import WHEN, game, ingest
from test_apif_ingest import db as db
from test_apif_reconcile import seed as ordinary_seed  # noqa: F401
from test_fd_ingest import fd_db as fd_db
from test_fd_ingest import ingest as ingest_fd
from test_t119_identity_guard import _pairs, _stock
from test_t199_fd_split_identities import database as database
from zucai.db import session_scope
from zucai.models import Match, Team
from zucai.sources.apif_reconcile import reconcile


def _origins():
    return {"日乙": {"551": dict(status="auto_verified", canonical="北港")}}


def test_daily_links_and_keeps_the_binding_without_rewriting_mapping(db):
    aliases = _origins()
    with session_scope(db) as s:
        result = ingest(s, game(), mapping=aliases)
        assert result["inserted"] == 1
        assert s.get(Match, "apif:91001").home_team_id == 1
        assert "apif:日职:team:551" in s.get(Team, 1).aliases
        assert "日职" not in aliases
    with session_scope(db) as s:
        result = ingest(
            s,
            game(provider_match_id=91002, kickoff_utc=WHEN + timedelta(hours=20)),
            mapping=aliases,
        )
        assert result["inserted"] == 1
        assert s.get(Match, "apif:91002").home_team_id == 1
        from zucai.identity_inventory import inventory

        snapshot = inventory(s.connection().connection.driver_connection, aliases)
        assert snapshot.counts()["review"]["认过以后出现撞车"]["groups"] == 1


def test_stock_same_country_moves_and_audits_once(tmp_path, monkeypatch):
    db, path = _stock(tmp_path, monkeypatch, "荷甲", "荷乙")
    from zucai.identity_inventory import split_counts

    assert split_counts(db, aliases_path=path)["automatic_pending"] == 2
    assert reconcile(db, "first")["rekeyed_matches"] == 2
    assert _pairs(db)[0][1:] == ("合成甲", "合成乙")
    assert split_counts(db, aliases_path=path)["automatic_pending"] == 0
    audit = db.parent / "state/audit/apif_identity_merges.csv"
    rows = list(csv.DictReader(audit.read_text().splitlines()))
    for row in rows:
        source = json.loads(row["alias_source"])
        assert source["basis"] == "程序自己认"
        assert source["pointer"] == "/荷甲/" + row["team_id"]
        assert source["checked_matches"] == 2
        assert source["closest_hours"] == 168
    before = db.read_bytes(), audit.read_bytes()
    assert reconcile(db, "again")["rekeyed_matches"] == 0
    assert before == (db.read_bytes(), audit.read_bytes())


@pytest.mark.parametrize(
    "delta,cancelled,expected", [(2879, False, False), (2880, False, True), (60, True, True)]
)
def test_other_league_on_placeholder_counts(tmp_path, monkeypatch, delta, cancelled, expected):
    db, _ = _stock(tmp_path, monkeypatch, "荷甲", "荷乙")
    with sqlite3.connect(db) as c:
        c.execute("insert into teams values (5,'另一队','[]')")
        c.execute(
            """insert into matches(match_id,source,league,home_team_id,
                                     away_team_id,kickoff_utc,status)
                     select 'apif:other','apif','荷兰杯',3,5,
                            strftime('%Y-%m-%dT%H:%M:%SZ',kickoff_utc,?),?
                     from matches where match_id='apif:91001'""",
            (f"+{delta} minutes", "cancelled" if cancelled else "finished"),
        )
    reconcile(db, "offline")
    assert (_pairs(db)[0][1] == "合成甲") is expected
    assert _pairs(db)[-1][1] == "apif:team:9101"


@pytest.mark.parametrize("origin,canonical", [("英冠", True), ("德甲", False), ("未知", False)])
def test_fd_same_name_cross_league(fd_db, origin, canonical):
    aliases = {origin: {"Home FC": dict(status="auto_verified", canonical="主方")}}
    with session_scope(fd_db) as session:
        assert ingest_fd(session, mapping=aliases)["inserted"] == 1
        assert ("Home FC" in session.get(Team, 1).aliases) is canonical


@pytest.mark.parametrize("kind", ["counterpart", "sources", "teams", "different", "third"])
def test_duplicates_are_not_conflicts_but_do_not_hide_a_third_game(kind):
    from zucai.identity_clubs import Fixture, collision_check

    game = Fixture("A", "apif", "甲", 1, 2, WHEN.isoformat(), "finished", "B")
    other = Fixture(
        "B",
        "jc" if kind in {"sources", "third"} else "apif",
        "乙",
        1,
        2 if kind == "teams" else 3,
        (WHEN + timedelta(hours=3)).isoformat(),
        "finished",
        "A" if kind == "counterpart" else None,
    )
    history = [game, other]
    if kind == "third":
        history.append(
            Fixture("C", "apif", "丙", 1, 4, (WHEN + timedelta(hours=45)).isoformat(), "finished")
        )
    result = collision_check([game], history)
    assert result["clash"] is (kind in {"different", "third"})
    if kind == "third":
        assert result["closest_matches"] == ["A", "C"]


@pytest.mark.parametrize("scoped", [False, True])
@pytest.mark.parametrize("clash", [False, True])
def test_identical_decision_and_idempotent(tmp_path, monkeypatch, scoped, clash):
    from zucai.sources.apif_scoped_reconcile import reconcile_scoped

    db, path = _stock(tmp_path, monkeypatch, "荷甲", "荷乙")
    if clash:
        with sqlite3.connect(db) as c:
            c.execute(
                "UPDATE matches SET kickoff_utc='2024-08-22T19:59:00Z' WHERE match_id='apif:91002'"
            )

    def run(name):
        if scoped:
            return reconcile_scoped(db, ["89"], name, aliases_path=path)
        return reconcile(db, name, allow_legacy_reuse=True)

    assert run("first")["rekeyed_matches"] == (0 if clash else 2)
    before = db.read_bytes()
    assert run("second")["rekeyed_matches"] == 0
    assert before == db.read_bytes()


def test_daily_report_first_seen_and_archive_round_trip(tmp_path, monkeypatch):
    from datetime import date

    from zucai.cloud_feeds import export_feeds, restore_feeds
    from zucai.identity_review import FD_REVIEW_FILE, REVIEW_FILE, review_lines, write_review

    db, path = _stock(tmp_path, monkeypatch, "荷甲", "荷兰杯")
    today = date(2026, 12, 19)
    tomorrow = today + timedelta(days=1)
    aliases = json.loads(path.read_bytes())
    first = write_review(db, today, apif_aliases=aliases)
    assert len(first["rows"]) == 2
    assert {row["first_seen"] for row in first["rows"]} == {today.isoformat()}
    archive = tmp_path / "archive"
    feed = export_feeds(db, archive, today, "first")
    assert {REVIEW_FILE, FD_REVIEW_FILE} <= feed["files"].keys()
    assert REVIEW_FILE.startswith("state/audit/apif_") and REVIEW_FILE.endswith(".csv")
    assert FD_REVIEW_FILE.startswith("state/audit/fd_") and FD_REVIEW_FILE.endswith(".csv")
    assert review_lines(archive, feed, today) == ["球队身份要人看 2 支，今天新增 2 支。"]
    assert review_lines(archive, feed, tomorrow) == ["球队身份要人看 2 支。"]
    restored = tmp_path / "copy" / "feeds.db"
    restore_feeds(archive, restored)
    assert write_review(restored, tomorrow, apif_aliases=aliases) == first


def test_no_mixed_stock_and_daily(db):
    with session_scope(db) as s:
        assert ingest(s, game(), mapping={})["inserted"] == 1
        result = ingest(
            s,
            game(provider_match_id=91002, kickoff_utc=WHEN - timedelta(days=7)),
            mapping=_origins(),
        )
        assert result["inserted"] == 1 and not result["rejected"]
        old = s.get(Match, "apif:91001").home_team_id
        assert old != 1 and s.get(Match, "apif:91002").home_team_id == old
        assert "apif:日职:team:551" not in s.get(Team, 1).aliases


def test_fdorg_uses_id_not_raw_spelling(db, monkeypatch):
    from zucai.sources.apif_identity_guard import load_geography

    # A synthetic second Dutch league for fdorg. No registry changes in production.
    geography = load_geography()
    geography.leagues["fdorg", "荷乙"] = geography.by_league("apif", "荷乙")
    monkeypatch.setattr("zucai.identity_clubs.load_geography", lambda registry: geography)
    from test_fdorg_ingest import game as fdorg_game
    from test_fdorg_ingest import ingest as fdorg_ingest

    with session_scope(db) as s:
        result = fdorg_ingest(
            s,
            fdorg_game(league="荷乙", home_raw="Unknown"),
            mapping={"荷甲": {"551": dict(status="auto_verified", canonical="北港")}},
        )
        assert result["inserted"] == 1
        assert s.get(Match, "fdorg:91001").home_team_id == 1
        assert "fdorg:荷乙:team:551" in s.get(Team, 1).aliases


@pytest.mark.parametrize("reason", ["ambiguous", "collision", "unapproved"])
def test_fd_refuses_ambiguous_or_colliding_import(fd_db, reason):
    from test_fd_ingest import sample

    aliases = {"英冠": {"Home": dict(status="auto_verified", canonical="主方")}}
    if reason == "ambiguous":
        aliases["英甲"] = {"Home FC": dict(status="auto_verified", canonical="另一方")}
    elif reason == "unapproved":
        aliases["英冠"]["Home"]["status"] = "proposed"
    with session_scope(fd_db) as s:
        if reason == "collision":
            g = sample()
            s.add(
                Match(
                    match_id="apif:1",
                    league="英冠",
                    source="apif",
                    home_team_id=1,
                    away_team_id=3,
                    kickoff_utc=g.kickoff_utc - timedelta(hours=20),
                    status="finished",
                )
            )
            s.flush()
        assert ingest_fd(s, mapping=aliases)["inserted"] == 1
        assert "Home FC" not in s.get(Team, 1).aliases


@pytest.fixture
def exclude_fixture(tmp_path, monkeypatch):
    from test_t119_identity_guard import FIXTURE

    path = tmp_path / "exclusions.json"
    path.write_text(json.dumps({"version": 1, "exclusions": []}))
    monkeypatch.setattr("zucai.sources.apif_identity_guard.EXCLUSIONS_PATH", path)

    def approve(league, match_id):
        rule = dict(
            FIXTURE["approval"],
            league=league,
            team_id="9101",
            reason="合成错场",
            match_ids=[match_id],
            evidence=[dict(kind="synthetic_fixture")],
        )
        path.write_text(json.dumps({"version": 1, "exclusions": [rule]}))

    return approve


def test_excluded_fixture_removed_before_collision_check(tmp_path, monkeypatch, exclude_fixture):
    db, _ = _stock(tmp_path, monkeypatch, "荷甲", "荷乙")
    with sqlite3.connect(db) as c:
        c.execute(
            "UPDATE matches SET kickoff_utc='2024-08-22T19:59:00Z' WHERE match_id='apif:91002'"
        )
    assert reconcile(db, "collision")["rekeyed_matches"] == 0
    exclude_fixture("荷乙", "apif:91002")
    assert reconcile(db, "excluded")["rekeyed_matches"] == 1
    assert _pairs(db)[1][1:] == ("apif:team:9101", "apif:team:9102")


@pytest.mark.parametrize(
    "origin,league,cup,cup_offset,league_gap",
    [
        ("日职", "日乙", "日天皇杯", -6, 67),
        ("荷甲", "荷乙", "荷兰杯", 25.25, 66.5),
    ],
)
def test_excluded_cup_game_no_longer_blocks_league_group(
    tmp_path, monkeypatch, exclude_fixture, origin, league, cup, cup_offset, league_gap
):
    from test_t119_identity_guard import FIXTURE
    from zucai.identity_inventory import inventory

    db, path = _stock(tmp_path, monkeypatch, origin, league)
    aliases = json.loads(path.read_bytes())
    kickoff = datetime.fromisoformat(FIXTURE["kickoff_utc"])
    with sqlite3.connect(db) as c:
        c.execute("INSERT INTO teams VALUES (5, '杯赛对手', '[]')")
        c.execute(
            """INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,
                                   kickoff_utc,status)
               VALUES ('apif:91003','apif',?,3,5,?,'finished')""",
            (cup, (kickoff + timedelta(hours=cup_offset)).isoformat()),
        )
        c.execute(
            "UPDATE matches SET kickoff_utc=? WHERE match_id='apif:91002'",
            ((kickoff + timedelta(hours=league_gap)).isoformat(),),
        )
        before = inventory(c, aliases).clubs.decisions[league, "9101"]
        assert before["section"] == "collision"
        assert set(before["closest_matches"]) == {"apif:91001", "apif:91003"}
        assert before["closest_hours"] == abs(cup_offset)
        exclude_fixture(cup, "apif:91003")
        after = inventory(c, aliases).clubs.decisions[league, "9101"]
        assert after["section"] == "automatic"
        assert after["checked_matches"] == 2
        assert after["closest_matches"] == ["apif:91001", "apif:91002"]
        assert after["closest_hours"] == league_gap

    assert reconcile(db, "excluded-cup")["rekeyed_matches"] == 2
    assert _pairs(db) == [
        ("apif:91001", "合成甲", "合成乙"),
        ("apif:91002", "合成甲", "合成乙"),
        ("apif:91003", "apif:team:9101", "杯赛对手"),
    ]


def test_proposal_and_health_use_inventory(tmp_path, monkeypatch):
    from zucai.identity_inventory import split_counts
    from zucai.identity_splits import owner_report, propose
    from zucai.predict.goal_pricing.health_archive import _identity

    db, path = _stock(tmp_path, monkeypatch, "荷甲", "荷乙")
    monkeypatch.setattr("zucai.identity_inventory.ALIASES", path)
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE matches SET status='cancelled' WHERE match_id='apif:91002'")
    stats = split_counts(db, aliases_path=path)
    with sqlite3.connect(db) as c:
        health = _identity(c, WHEN, set(), set())
    report = propose(db, WHEN, aliases_path=path)
    assert not report["entries"] and len(report["automatic"]) == 2
    assert "程序自己认" in owner_report(report)
    assert health["split_matches"] == report["matches"] == stats["matches"] == 2
    assert health["matches"] == 0  # One scheduled, one cancelled.
    assert not report["trial"]["differences"] and len(report["trial"]["applied"]) == 2
    for key in ("approved_pending", "automatic_pending", "review"):
        assert health[key] == report[key] == stats[key]


def test_scope_must_cover_the_entire_target_group(tmp_path, monkeypatch):
    from test_t119_identity_guard import FIXTURE
    from zucai.identity_inventory import split_counts

    db, path = _stock(tmp_path, monkeypatch, "荷甲", "荷乙")
    aliases = json.loads(path.read_bytes())
    for entry in aliases["荷甲"].values():
        entry.update(
            FIXTURE["approval"],
            binding_scope=dict(
                leagues=["荷甲"],
                category="club/men/senior/first",
                start_utc="2024-08-20T00:00:00Z",
                end_utc="2024-08-21T00:00:00Z",
            ),
        )
    path.write_text(json.dumps(aliases))
    assert split_counts(db, aliases_path=path)["automatic_pending"] == 0
    assert reconcile(db, "short", allow_legacy_reuse=True)["rekeyed_matches"] == 0
    for entry in aliases["荷甲"].values():
        entry["binding_scope"]["end_utc"] = "2024-08-27T20:00:00Z"
    path.write_text(json.dumps(aliases))
    assert reconcile(db, "inclusive")["rekeyed_matches"] == 2


def test_batch_clash_seen_before_first_assignment(db):
    with session_scope(db) as session:
        earlier = game(provider_match_id=91003, kickoff_utc=WHEN - timedelta(hours=30))
        result = ingest(session, game(), earlier, mapping=_origins())
        assert result["inserted"] == 2
        first = session.get(Match, "apif:91001")
        assert first.home_team_id == session.get(Match, "apif:91003").home_team_id
        assert session.get(Team, first.home_team_id).name == "apif:team:551"


@pytest.mark.parametrize("notice_renamed", [False, True])
@pytest.mark.parametrize("origin_active", [False, True])
def test_withdrawn_local_approval_needs_an_active_origin(db, notice_renamed, origin_active):
    mapping = _origins()
    with session_scope(db) as session:
        assert (
            ingest(session, game(), mapping={**mapping, "日职": mapping["日乙"]})["inserted"] == 1
        )
        if notice_renamed:
            from zucai.sfc_notice_approvals import RENAMED_PREFIX

            home = session.get(Team, 1)
            home.aliases.append(f"{RENAMED_PREFIX}551")
            session.flush()
        result = ingest(
            session,
            game(provider_match_id=91002, kickoff_utc=WHEN - timedelta(days=7)),
            mapping=mapping if origin_active else {},
        )
        if origin_active:
            assert result["inserted"] == 1
            assert session.get(Match, "apif:91002").home_team_id == 1
            assert "t209:apif:日职:team:551" in session.get(Team, 1).aliases
        else:
            assert result["inserted"] == 0
            assert "新别名未获核准" in str(result["rejected"])


def test_late_clash_records_pair_without_splitting(db):
    from pathlib import Path

    from zucai.identity_review import write_review
    from zucai.identity_splits import owner_report, propose

    aliases = _origins()
    with session_scope(db) as session:
        for idx, delta in enumerate((0, 20)):
            result = ingest(
                session,
                game(provider_match_id=91001 + idx, kickoff_utc=WHEN + timedelta(hours=delta)),
                mapping=aliases,
            )
            assert result["inserted"] == 1
    path = Path("mapping.json")
    path.write_text(json.dumps(aliases))
    (row,) = write_review(db.url.database, WHEN.date(), apif_aliases=aliases)["rows"]
    assert row["closest_matches"] == ["apif:91001", "apif:91002"]
    assert row["reason"] == "认过以后出现撞车" and row["closest_hours"] == 20
    report = propose(db.url.database, WHEN, aliases_path=path)
    assert report["split"] == 0 and report["totals"]["all"]["matches"] == 0
    assert "apif:91001、apif:91002" in owner_report(report)
    with session_scope(db) as session:
        assert session.get(Match, "apif:91001").home_team_id == 1
        assert session.get(Match, "apif:91002").home_team_id == 1


def test_fd_late_clash_report_keeps_original_club(fd_db):
    from test_fd_ingest import sample
    from zucai.identity_fd import fd_decisions

    aliases = {"英冠": {"Home": dict(status="auto_verified", canonical="主方")}}
    with session_scope(fd_db) as s:
        for hours in (0, 24):
            match = sample(kickoff_utc=sample().kickoff_utc + timedelta(hours=hours))
            assert ingest_fd(s, [match], mapping=aliases)["inserted"] == 1
        connection = s.connection().connection.driver_connection
        assert connection.execute("SELECT DISTINCT home_team_id FROM matches").fetchall() == [(1,)]
        decision = fd_decisions(connection, aliases)["英超", "home"]
        assert decision["section"] == "late_clash" and decision["closest_hours"] == 24
        assert "英超" not in aliases


def test_fd_borrowed_name_cannot_clear_suspected_official_duplicate(fd_db):
    from test_fd_ingest import add_official

    aliases = {
        "英冠": {"Home": dict(status="auto_verified", canonical="另一方")},
        "英超": {"Away": dict(status="auto_verified", canonical="客方")},
    }
    with session_scope(fd_db) as s:
        add_official(s)
        s.flush()
        result = ingest_fd(s, mapping=aliases)
        assert result["suspected_duplicates"] == 1 and result["inserted"] == 0
        assert not s.get(Team, 3).aliases


def test_fd_borrowed_name_cannot_split_existing_history(fd_db):
    from test_fd_ingest import sample

    with session_scope(fd_db) as s:
        assert ingest_fd(s, mapping={})["inserted"] == 1
        another = sample(kickoff_utc=sample().kickoff_utc + timedelta(days=7))
        result = ingest_fd(
            s, [another], mapping={"英冠": {"Home": dict(status="auto_verified", canonical="主方")}}
        )
        assert result["inserted"] == 0 and "已有独立球队身份" in str(result["rejected"])


def test_automatic_identity_round_trips_with_old_technical_shard(tmp_path, monkeypatch, request):
    from test_t154_trial_restore import _archive, _run_cli
    from zucai import cloud_feeds, identity_trial
    from zucai.stats_rows import restore_rows

    db, aliases = request.getfixturevalue("ordinary_seed")
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE matches SET league='英甲' WHERE match_id='apif:90001'")
        conn.execute(
            "UPDATE matches SET kickoff_utc='2024-09-01T18:00:00Z' WHERE match_id='apif:90002'"
        )
    archive, release, _, _ = _archive(request, "reconcile", tmp_path, monkeypatch, affected=True)
    mapping = json.loads(aliases.read_bytes())
    mapping["欧协联"] = mapping["欧罗巴"] = {}
    mapping["英超"]["9101"]["evidence"] = [dict(kind="fixture")]
    aliases.write_text(json.dumps(mapping))
    monkeypatch.setattr("zucai.stats_scoped_identity.ALIASES", aliases)
    monkeypatch.setattr(identity_trial, "ReleaseStore", lambda: release)
    monkeypatch.setenv("ZUCAI_DB", str(tmp_path / "work/data/zucai.db"))
    _run_cli(monkeypatch, tmp_path / "work", archive, "reconcile")
    restored = tmp_path / "copy/data/feeds.db"
    cloud_feeds.restore_feeds(archive, restored)
    assert restore_rows(restored, archive, release=release)["match_stats"] == 1
    with sqlite3.connect(restored) as conn:
        assert conn.execute("SELECT team_id FROM match_stats").fetchall() == [(1,)]


@pytest.mark.parametrize("damage", ["source", "hours", "marker", "withdrawn"])
def test_old_shard_cannot_use_incomplete_automatic_evidence(tmp_path, monkeypatch, damage):
    from zucai.sources.apif_scoped_reconcile import reconcile_scoped
    from zucai.stats_scoped_identity import ScopedIdentityRedirectError, ScopedRedirects

    db, path = _stock(tmp_path, monkeypatch, "荷甲", "荷乙")
    aliases = json.loads(path.read_bytes())
    aliases["荷甲"]["9101"]["evidence"] = [dict(kind="fixture")]
    path.write_text(json.dumps(aliases))
    monkeypatch.setattr("zucai.stats_scoped_identity.ALIASES", path)
    reconcile_scoped(db, ["89"], "scoped", aliases_path=path)
    technical = dict(
        provider="apif", team_id=3, provider_team_id=9101, id=1, match_id="apif:91001", side="home"
    )
    with sqlite3.connect(db) as conn:
        assert ScopedRedirects(conn, db).team_for("match_stats", technical) == 1
        reader = ScopedRedirects(conn, db)
        audit = reader.audit["荷乙", 3, "9101"]
        evidence = json.loads(audit["alias_source"])
        if damage == "source":
            evidence["source_entry"]["canonical"] = "另一支"
        elif damage == "hours":
            evidence["closest_hours"] = 47.99
        elif damage == "marker":
            conn.execute(
                "UPDATE teams SET aliases=? WHERE id=1", (json.dumps(["apif:荷乙:team:9101"]),)
            )
        else:
            del aliases["荷甲"]["9101"]
            path.write_text(json.dumps(aliases))
        audit["alias_source"] = json.dumps(evidence)
        with pytest.raises(ScopedIdentityRedirectError):
            reader.team_for("match_stats", technical)


def test_later_owner_confirmation_preserves_technical_restore(tmp_path, monkeypatch):
    from test_t119_identity_guard import FIXTURE
    from zucai.sources.apif_scoped_reconcile import reconcile_scoped
    from zucai.stats_scoped_identity import ScopedRedirects

    db, path = _stock(tmp_path, monkeypatch, "荷甲", "荷乙")
    aliases = json.loads(path.read_bytes())
    aliases["荷甲"]["9101"]["evidence"] = [dict(kind="fixture")]
    path.write_text(json.dumps(aliases))
    monkeypatch.setattr("zucai.stats_scoped_identity.ALIASES", path)
    reconcile_scoped(db, ["89"], "auto", aliases_path=path)
    aliases["荷乙"]["9101"] = dict(FIXTURE["approval"], canonical="合成甲")
    path.write_text(json.dumps(aliases))
    technical = dict(
        provider="apif", team_id=3, provider_team_id=9101, id=1, match_id="apif:91001", side="home"
    )
    with sqlite3.connect(db) as conn:
        # A newly observed, explicitly approved binding no longer needs the automatic marker.
        conn.execute(
            "UPDATE teams SET aliases=? WHERE id=1", (json.dumps(["apif:荷乙:team:9101"]),)
        )
        assert ScopedRedirects(conn, db).team_for("match_stats", technical) == 1


def test_fd_stock_uses_same_rule_and_preserves_technical_authority(database, monkeypatch, tmp_path):
    from test_t199_fd_split_identities import _aliases
    from zucai import stats_identity
    from zucai.stats_rows import _identity_redirects

    aliases = {"法甲": {"Pau FC": dict(canonical="波城", status="auto_verified")}}
    _aliases(tmp_path, monkeypatch, aliases)
    assert stats_identity.fd_coverage(database)["fd_club_identities"]["automatic_pending"] == 1
    result = stats_identity.reconcile_fd_aliases(database, "auto")
    assert result["merged_teams"] == result["rekeyed_stats"] == result["rekeyed_matches"] == 1
    audit = database.parent / "state/audit/fd_identity_merges.csv"
    before = audit.read_bytes()
    with audit.open(encoding="utf-8") as stream:
        (row,) = csv.DictReader(stream)
    assert row["alias_status"] == "automatic" and row["team_id"] == "Pau FC"
    proof = json.loads(row["alias_source"])
    assert proof["basis"] == "程序自己认" and proof["origin_league"] == "法甲"
    (redirect,) = result["identity_redirects"]
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT team_id FROM match_half_stats").fetchone() == (4,)
        assert db.execute("SELECT away_team_id FROM matches").fetchone() == (4,)
        assert db.execute("SELECT id FROM teams WHERE id=7").fetchone() is None
        assert _identity_redirects(db, result) == {7: 4}
        for damage in (dict(origin_league="英超"), dict(league="英冠"), dict(source_name="Other")):
            with pytest.raises(ValueError):
                _identity_redirects(db, {"identity_redirects": [redirect | damage]})
    assert stats_identity.fd_coverage(database)["fd_club_identities"]["automatic_pending"] == 0
    assert stats_identity.reconcile_fd_aliases(database, "again")["merged_teams"] == 0
    assert audit.read_bytes() == before
    _aliases(tmp_path, monkeypatch, {})
    with sqlite3.connect(database) as db, pytest.raises(ValueError):
        _identity_redirects(db, result)


@pytest.mark.parametrize("case", ["country", "two", "collision", "reference", "proposed"])
def test_fd_stock_rejects_unsafe_borrowing(database, monkeypatch, tmp_path, case):
    from test_t199_fd_split_identities import _aliases
    from zucai import stats_identity

    source = "英超" if case == "country" else "法甲"
    aliases = {source: {"Pau": dict(canonical="波城", status="auto_verified")}}
    if case == "two":
        aliases["英超"] = {"Pau FC": dict(canonical="红星", status="auto_verified")}
    if case == "proposed":
        aliases["法乙"] = {"Pau": dict(canonical="波城", status="proposed")}
    _aliases(tmp_path, monkeypatch, aliases)
    with sqlite3.connect(database) as db:
        if case == "reference":
            db.execute("CREATE TABLE held(team INTEGER REFERENCES teams(id))")
            db.execute("INSERT INTO held VALUES (7)")
        if case == "collision":
            db.execute("""INSERT INTO matches(
                match_id,source,league,home_team_id,away_team_id,kickoff_utc,status)
            VALUES('apif:1','apif','法甲',4,1,'2026-11-20T12:00:00Z','finished')""")
    report = stats_identity.reconcile_fd_aliases(database, "denied")
    assert not report["merged_teams"] and not report["identity_redirects"]
    if case == "reference":
        assert report["skipped_conflicts"] == 1
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT away_team_id FROM matches WHERE source='fd'").fetchone() == (7,)
        assert db.execute("SELECT team_id FROM match_half_stats").fetchone() == (7,)


def test_fd_review_in_coverage_retains_first_seen(database, monkeypatch, tmp_path):
    from datetime import date

    from test_t199_fd_split_identities import _aliases
    from zucai.identity_review import FD_REVIEW_FILE
    from zucai.stats_identity import fd_coverage

    _aliases(
        tmp_path, monkeypatch, {"英超": {"Pau": dict(canonical="波城", status="auto_verified")}}
    )
    day = date(2026, 12, 19)
    review = tmp_path / FD_REVIEW_FILE
    assert not review.exists()
    before = fd_coverage(database)
    assert not review.exists()
    assert before["fd_club_identities"] == dict(
        automatic_pending=0, review={"国别不符": dict(groups=1, identities=1)}
    )
    for when in (day, day + timedelta(days=1)):
        assert fd_coverage(database, review_day=when) == before
        with review.open(encoding="utf-8") as stream:
            (row,) = csv.DictReader(stream)
        assert row["provider_team_id"] == "Pau" and row["first_seen"] == day.isoformat()
    _aliases(
        tmp_path, monkeypatch, {"法甲": {"Pau": dict(canonical="波城", status="auto_verified")}}
    )
    assert not fd_coverage(database, review_day=day)["fd_club_identities"]["review"]
    with review.open(encoding="utf-8") as stream:
        assert not list(csv.DictReader(stream))


def test_fd_stock_uses_unique_teams_found_by_normalized_name(database, monkeypatch, tmp_path):
    from test_t199_fd_split_identities import _aliases
    from zucai import stats_identity
    from zucai.stats_rows import _identity_redirects

    _aliases(
        tmp_path, monkeypatch, {"法甲": {"PAU FC": dict(canonical="波城", status="auto_verified")}}
    )
    with sqlite3.connect(database) as db:
        db.execute("UPDATE teams SET name='波城队', aliases=? WHERE id=4", (json.dumps(["波城"]),))
    assert stats_identity.fd_coverage(database)["fd_club_identities"]["automatic_pending"] == 1
    result = stats_identity.reconcile_fd_aliases(database, "stock")
    assert result["merged_teams"] == 1
    with sqlite3.connect(database) as db:
        assert _identity_redirects(db, result) == {7: 4}
        (redirect,) = result["identity_redirects"]
        assert redirect["source_name"] == "PAU FC"
        for damage in [dict(old_team_id=55), dict(new_team_id=3), dict(source_name="Pau")]:
            with pytest.raises(ValueError):
                _identity_redirects(db, {"identity_redirects": [redirect | damage]})
