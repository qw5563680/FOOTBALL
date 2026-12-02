"""T105 synthetic offline tests for approved FDORG placeholder merges."""

import csv
import json
import socket
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import event
from sqlalchemy.exc import OperationalError

from zucai.db import get_engine, init_db, session_scope
from zucai.models import Match, Odds, Result, Team
from zucai.predict.backtest import read_history
from zucai.sources import apif_reconcile, fd_counterpart

SAMPLE = json.loads(
    (
        Path(__file__).parents[1] / "data/fixtures/t105/reconcile_fdorg_fd.synthetic.json"
    ).read_bytes()
)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def denied(*_args, **_kwargs):
        raise AssertionError("T105 tests may not contact a provider")

    monkeypatch.setattr(socket.socket, "connect", denied)
    monkeypatch.setattr(socket, "create_connection", denied)


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    database = tmp_path / "data/input.db"
    engine = get_engine(database)
    init_db(engine)
    with session_scope(engine) as session:
        session.add_all(Team(id=key, name=name, aliases=[]) for key, name in SAMPLE["teams"])
        session.add(
            Team(
                id=SAMPLE["temporary_id"],
                name=f"fdorg:team:{SAMPLE['provider_team_id']}",
                aliases=[],
            )
        )
        session.flush()
        for source, key, away in (
            ("fdorg", SAMPLE["fdorg_id"], SAMPLE["temporary_id"]),
            ("fd", SAMPLE["fd_id"], 2),
        ):
            session.add(
                Match(
                    match_id=key,
                    source=source,
                    league=SAMPLE["league"],
                    home_team_id=1,
                    away_team_id=away,
                    kickoff_utc=SAMPLE["kickoff_utc"],
                    status="finished",
                    result_provider=source,
                    result_checked_utc=SAMPLE["available_utc"],
                )
            )
            session.flush()
            session.add(
                Result(
                    match_id=key,
                    home_goals=SAMPLE["full"][0],
                    away_goals=SAMPLE["full"][1],
                    ht_home_goals=SAMPLE["half"][0],
                    ht_away_goals=SAMPLE["half"][1],
                    available_utc=SAMPLE["available_utc"],
                    available_source="captured",
                )
            )
            session.add(
                Odds(
                    match_id=key,
                    pool="had",
                    line=0,
                    selection="h",
                    price=2.5,
                    snapshot_utc=SAMPLE["approved_utc"],
                )
            )
    engine.dispose()
    aliases = {
        SAMPLE["league"]: {
            SAMPLE["provider_team_id"]: {
                "canonical": SAMPLE["canonical"],
                "status": "approved",
                "approved_by": "synthetic-fixture-owner",
                "approved_utc": SAMPLE["approved_utc"],
                "approval_pr": "https://github.com/qw5563680/FOOTBALL/pull/105",
            }
        }
    }
    path = tmp_path / "fdorg-aliases.json"
    path.write_text(json.dumps(aliases, ensure_ascii=False), encoding="utf-8")
    empty = tmp_path / "apif-aliases.json"
    empty.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(apif_reconcile, "FDORG_ALIASES", path)
    monkeypatch.setattr(apif_reconcile, "ALIASES", empty)
    return database, path


def audit(database, name):
    with (database.parent / f"state/audit/{name}.csv").open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def inventory(database):
    return {
        path.relative_to(database.parent).as_posix(): path.read_bytes()
        for path in database.parent.rglob("*")
        if path.is_file()
    }


def preserved_evidence(database):
    with sqlite3.connect(database) as db:
        tables = [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        result = {
            table: db.execute(f'SELECT * FROM "{table}" ORDER BY 1').fetchall()
            for table in tables
            if table not in {"teams", "matches"}
        }
        result["matches"] = db.execute(
            "SELECT match_id,source,league,kickoff_utc,jc_num,status,"
            "result_checked_utc,result_provider FROM matches ORDER BY match_id"
        ).fetchall()
    return result


def mutate(database, sql, parameters=()):
    with sqlite3.connect(database) as db:
        db.execute(sql, parameters)


def add_copy(database, original, key, **changes):
    with sqlite3.connect(database) as db:
        db.row_factory = sqlite3.Row
        row = dict(db.execute("SELECT * FROM matches WHERE match_id=?", (original,)).fetchone())
        row.update(match_id=key, source=key.split(":")[0], status="scheduled", counterpart_id=None)
        row.update(changes)
        db.execute(
            f"INSERT INTO matches ({','.join(row)}) VALUES ({','.join('?' for _ in row)})",
            tuple(row.values()),
        )


def second_league(database, aliases_path, *, bad_binding=False):
    """葡超 sorts before 西甲: the first valid league must not be partially merged."""
    aliases = json.loads(aliases_path.read_bytes())
    aliases["西甲"] = aliases[SAMPLE["league"]]
    aliases_path.write_text(json.dumps(aliases, ensure_ascii=False), encoding="utf-8")
    add_copy(
        database,
        SAMPLE["fdorg_id"],
        "fdorg:9001059",
        league="西甲",
        kickoff_utc=SAMPLE["second_kickoff_utc"],
    )
    if bad_binding:
        mutate(
            database,
            "UPDATE teams SET aliases=? WHERE id=2",
            (json.dumps(["fdorg:西甲:team:999999"]),),
        )
    else:
        add_copy(
            database,
            SAMPLE["fd_id"],
            "fd:SP1:20261120:synthetic-hill:synthetic-harbor",
            league="西甲",
            kickoff_utc=SAMPLE["second_kickoff_utc"],
            home_team_id=2,
            away_team_id=1,
        )


@pytest.mark.parametrize("status", ["approved", "auto_verified"])
def test_approved_fdorg_placeholder_merges_and_links_once(seeded, status):
    database, path = seeded
    aliases = json.loads(path.read_bytes())
    aliases[SAMPLE["league"]][SAMPLE["provider_team_id"]]["status"] = status
    path.write_text(json.dumps(aliases, ensure_ascii=False), encoding="utf-8")
    before, formal = preserved_evidence(database), path.read_bytes()
    report = apif_reconcile.reconcile(database, "synthetic-first")
    assert report["merged_teams"] == report["rekeyed_matches"] == report["deleted_teams"] == 1
    assert report["skipped_conflicts"] == 0
    assert preserved_evidence(database) == before
    assert path.read_bytes() == formal
    with sqlite3.connect(database) as db:
        assert db.execute(
            "SELECT home_team_id,away_team_id,counterpart_id FROM matches WHERE match_id=?",
            (SAMPLE["fdorg_id"],),
        ).fetchone() == (1, 2, SAMPLE["fd_id"])
        assert db.execute(
            "SELECT counterpart_id FROM matches WHERE match_id=?", (SAMPLE["fd_id"],)
        ).fetchone() == (None,)
        assert not db.execute(
            "SELECT 1 FROM teams WHERE id=?", (SAMPLE["temporary_id"],)
        ).fetchall()
    assert len(audit(database, "fdorg_identity_merges")) == 1
    links = audit(database, "fdorg_relink")
    assert len(links) == 1
    assert (links[0]["fdorg_id"], links[0]["fd_id"], links[0]["outcome"]) == (
        SAMPLE["fdorg_id"],
        SAMPLE["fd_id"],
        "linked",
    )
    frozen = inventory(database)
    again = apif_reconcile.reconcile(database, "synthetic-second")
    assert again["merged_teams"] == again["rekeyed_matches"] == again["deleted_teams"] == 0
    assert inventory(database) == frozen


@pytest.mark.parametrize(
    "problem",
    [
        "unlisted_id",
        "proposed",
        "reverse",
        "one_second",
        "three_hours",
        "two_fd",
        "reverse_two_fdorg",
        "fd_linked_elsewhere",
        "fdorg_linked_elsewhere",
        "global_claim_fd",
        "global_claim_fdorg",
        "second_game_fails",
        "cross_league_bad_binding",
        "cross_league_bad_match",
    ],
)
def test_every_conflict_keeps_the_entire_team_and_database_unchanged(seeded, problem):
    database, aliases_path = seeded
    if problem in {"unlisted_id", "proposed"}:
        aliases = json.loads(aliases_path.read_bytes())
        if problem == "unlisted_id":
            del aliases[SAMPLE["league"]][SAMPLE["provider_team_id"]]
        else:
            aliases[SAMPLE["league"]][SAMPLE["provider_team_id"]]["status"] = "proposed"
        aliases_path.write_text(json.dumps(aliases, ensure_ascii=False), encoding="utf-8")
    elif problem == "reverse":
        mutate(database, "UPDATE matches SET home_team_id=2,away_team_id=1 WHERE source='fd'")
    elif problem in {"one_second", "three_hours"}:
        delta = timedelta(seconds=1) if problem == "one_second" else timedelta(hours=3)
        when = datetime.fromisoformat(SAMPLE["kickoff_utc"]) + delta
        mutate(database, "UPDATE matches SET kickoff_utc=? WHERE source='fd'", (when.isoformat(),))
    elif problem == "two_fd":
        add_copy(database, SAMPLE["fd_id"], "fd:synthetic-second")
    elif problem == "reverse_two_fdorg":
        add_copy(database, SAMPLE["fdorg_id"], "fdorg:9001052")
    elif problem in {"fd_linked_elsewhere", "fdorg_linked_elsewhere"}:
        source = "fd" if problem == "fd_linked_elsewhere" else "fdorg"
        mutate(
            database, "UPDATE matches SET counterpart_id='jc:elsewhere' WHERE source=?", (source,)
        )
    elif problem in {"global_claim_fd", "global_claim_fdorg"}:
        claimed = SAMPLE["fd_id"] if problem == "global_claim_fd" else SAMPLE["fdorg_id"]
        add_copy(
            database,
            SAMPLE["fd_id"],
            "c500:global-claim",
            league="无关合成联赛",
            kickoff_utc=SAMPLE["second_kickoff_utc"],
            counterpart_id=claimed,
        )
    elif problem == "second_game_fails":
        add_copy(
            database,
            SAMPLE["fdorg_id"],
            "fdorg:9001059",
            kickoff_utc=SAMPLE["second_kickoff_utc"],
        )
        add_copy(
            database,
            SAMPLE["fd_id"],
            "fd:synthetic-reverse-history",
            kickoff_utc=SAMPLE["second_kickoff_utc"],
            home_team_id=2,
            away_team_id=1,
        )
    else:
        second_league(database, aliases_path, bad_binding=problem == "cross_league_bad_binding")
    before = database.read_bytes()
    report = apif_reconcile.reconcile(database, "synthetic-rejection")
    assert report["merged_teams"] == report["rekeyed_matches"] == report["deleted_teams"] == 0
    assert database.read_bytes() == before
    assert report["skipped_conflicts"] or report["unresolved_pairs"]
    link_path = database.parent / "state/audit/fdorg_relink.csv"
    assert not link_path.exists() or not audit(database, "fdorg_relink")
    if problem not in {"unlisted_id", "proposed"}:
        assert all(row["reason"] for row in audit(database, "fdorg_identity_merges"))


def test_training_guard_rejects_before_merge_and_uses_only_fd_after_merge(seeded):
    from zucai.predict.base import reject_cross_source_overlaps
    from zucai.predict.pooled import select_training_history

    database, _ = seeded
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            history = read_history(session, source="fd,fdorg", training_leagues=[SAMPLE["league"]])
        assert set(history.match_id) == {SAMPLE["fd_id"], SAMPLE["fdorg_id"]}
        with pytest.raises(ValueError, match="同联赛三小时内存在跨来源重复或待核对的身份重叠"):
            reject_cross_source_overlaps(history)
        selected = select_training_history(history, "2026-12-01T00:00:00Z")
        assert selected.match_id.tolist() == [SAMPLE["fd_id"]]
        (exclusion,) = selected.attrs["placeholder_overlap_exclusions"]
        assert exclusion["match_id"] == SAMPLE["fdorg_id"]
        assert [row["match_id"] for row in exclusion["overlaps"]] == [SAMPLE["fd_id"]]
        report = apif_reconcile.reconcile(database, "synthetic-training")
        assert report["merged_teams"] == 1
        with session_scope(engine) as session:
            history = read_history(session, source="fd,fdorg", training_leagues=[SAMPLE["league"]])
        assert history.match_id.tolist() == [SAMPLE["fd_id"]]
        assert history.source.tolist() == ["fd"]
        assert history.iloc[0].home_goals == SAMPLE["full"][0]
        assert history.iloc[0].away_goals == SAMPLE["full"][1]
        assert (
            "placeholder_overlap_exclusions"
            not in select_training_history(history, "2026-12-01T00:00:00Z").attrs
        )
    finally:
        engine.dispose()


@pytest.mark.parametrize("failure", ["audit", "commit"])
@pytest.mark.parametrize("existing_audits", [False, True])
@pytest.mark.parametrize("operation", ["reconcile", "relink"])
def test_identity_and_fd_link_audits_roll_back_with_database(
    seeded, monkeypatch, failure, existing_audits, operation
):
    database, _ = seeded
    if operation == "relink":
        assert apif_reconcile.reconcile(database, "synthetic-seed-rollback")["merged_teams"] == 1
        mutate(database, "UPDATE matches SET counterpart_id=NULL WHERE source='fdorg'")
        for name in ("fdorg_identity_merges", "fdorg_relink"):
            (database.parent / f"state/audit/{name}.csv").unlink()
    if existing_audits:
        for name, fields in (
            ("fdorg_identity_merges", apif_reconcile.FIELDS),
            ("fdorg_relink", fd_counterpart.FIELDS),
        ):
            path = database.parent / f"state/audit/{name}.csv"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((",".join(fields) + "\r\n").encode())

    def run():
        if operation == "reconcile":
            return apif_reconcile.reconcile(database, "synthetic-failed-transaction")
        return fd_counterpart.relink_fdorg(database)

    before = inventory(database)
    if failure == "audit":
        original = fd_counterpart._write_audit

        def fail_after_write(path, rows):
            original(path, rows)
            raise OSError("synthetic FD audit write failure")

        monkeypatch.setattr(fd_counterpart, "_write_audit", fail_after_write)
        with pytest.raises(OSError, match="synthetic FD audit"):
            run()
    else:

        def short_timeout(path):
            engine = get_engine(path)

            @event.listens_for(engine, "connect")
            def timeout(connection, _record):
                connection.execute("PRAGMA busy_timeout=1")

            return engine

        module = apif_reconcile if operation == "reconcile" else fd_counterpart
        monkeypatch.setattr(module, "get_engine", short_timeout)
        with sqlite3.connect(database) as reader:
            reader.execute("BEGIN")
            reader.execute("SELECT * FROM teams").fetchall()
            with pytest.raises(OperationalError, match="database is locked"):
                run()
            reader.rollback()
    assert inventory(database) == before


def test_fd_link_audit_survives_feed_archive_roundtrip(seeded, tmp_path):
    from zucai.cloud_feeds import export_feeds, restore_feeds

    database, _ = seeded
    old_archive = tmp_path / "old-archive"
    export_feeds(database, old_archive, date(2026, 11, 27), "synthetic-before-t105")
    assert apif_reconcile.reconcile(database, "synthetic-roundtrip")["merged_teams"] == 1
    link_path = "state/audit/fdorg_relink.csv"
    original = (database.parent / link_path).read_bytes()
    archive = tmp_path / "archive"
    manifest = export_feeds(database, archive, date(2026, 11, 28), "synthetic-t105")
    assert link_path in manifest["files"]
    assert (archive / link_path).read_bytes() == original
    restored = tmp_path / "restored/input.db"
    restore_feeds(archive, restored)
    assert (restored.parent / link_path).read_bytes() == original
    assert preserved_evidence(restored) == preserved_evidence(database)
    with sqlite3.connect(restored) as db:
        assert db.execute(
            "SELECT counterpart_id FROM matches WHERE match_id=?", (SAMPLE["fdorg_id"],)
        ).fetchone() == (SAMPLE["fd_id"],)
    # Reusing a working directory must not keep a future audit absent from the old snapshot.
    restore_feeds(old_archive, restored)
    assert not (restored.parent / link_path).exists()
    with sqlite3.connect(restored) as db:
        assert db.execute(
            "SELECT away_team_id,counterpart_id FROM matches WHERE match_id=?",
            (SAMPLE["fdorg_id"],),
        ).fetchone() == (SAMPLE["temporary_id"], None)


def test_relink_keeps_report_shape_and_does_not_append_repeat_audit(seeded):
    database, _ = seeded
    assert apif_reconcile.reconcile(database, "synthetic-seed-links")["merged_teams"] == 1
    mutate(database, "UPDATE matches SET counterpart_id=NULL WHERE source='fdorg'")
    first = fd_counterpart.relink_fdorg(database)
    assert set(first) == {
        "status",
        "operation",
        "requests",
        "linked",
        "skipped",
        "reasons",
        "pairs",
    }
    assert first["linked"] == 1 and first["requests"] == 0
    links = audit(database, "fdorg_relink")
    assert links[-1]["fd_id"] == SAMPLE["fd_id"]
    frozen = inventory(database)
    again = fd_counterpart.relink_fdorg(database)
    assert set(again) == set(first)
    assert again["linked"] == 0 and again["reasons"] == {"already_linked": 1}
    assert inventory(database) == frozen


def add_c500_projection(database, *, mapped=True):
    key = "c500:900105"
    add_copy(
        database,
        SAMPLE["fd_id"],
        key,
        result_provider=None,
        result_checked_utc=None,
        jc_num=None,
    )
    if mapped:
        with sqlite3.connect(database) as db:
            db.execute(
                "INSERT INTO sfc_issues(issue_no,snapshot) VALUES('99105',?)",
                (json.dumps([SAMPLE["sfc_projection"]], ensure_ascii=False),),
            )
            db.execute(
                "INSERT INTO sfc_issue_matches(issue_no,seq,match_id) VALUES('99105',1,?)", (key,)
            )
    return key


def test_mapped_pure_c500_schedule_does_not_block_fd_duplicate_merge(seeded):
    database, _ = seeded
    key = add_c500_projection(database)
    before = preserved_evidence(database)
    with sqlite3.connect(database) as db:
        projection = db.execute("SELECT * FROM matches WHERE match_id=?", (key,)).fetchone()
    report = apif_reconcile.reconcile(database, "synthetic-c500-projection")
    assert report["merged_teams"] == report["deleted_teams"] == 1
    assert report["rekeyed_matches"] == 1 and report["skipped_conflicts"] == 0
    assert preserved_evidence(database) == before
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT * FROM matches WHERE match_id=?", (key,)).fetchone() == projection
        assert db.execute(
            "SELECT counterpart_id FROM matches WHERE match_id=?", (SAMPLE["fdorg_id"],)
        ).fetchone() == (SAMPLE["fd_id"],)
    frozen = inventory(database)
    assert apif_reconcile.reconcile(database, "synthetic-c500-repeat")["merged_teams"] == 0
    assert inventory(database) == frozen


@pytest.mark.parametrize(
    "problem",
    [
        "missing_mapping",
        "result",
        "finished_without_result",
        "different_kickoff",
        "reverse",
        "counterpart",
        "external_claim",
        "wrong_source",
        "missing_snapshot",
        "mismatched_snapshot",
        "duplicate_snapshot_seq",
    ],
)
def test_c500_that_is_not_a_pure_schedule_still_blocks_entire_merge(seeded, problem):
    database, _ = seeded
    key = add_c500_projection(database, mapped=problem != "missing_mapping")
    if problem == "result":
        mutate(
            database,
            "INSERT INTO results(match_id,home_goals,away_goals) VALUES(?,1,2)",
            (key,),
        )
    elif problem == "finished_without_result":
        mutate(database, "UPDATE matches SET status='finished' WHERE match_id=?", (key,))
    elif problem == "different_kickoff":
        when = datetime.fromisoformat(SAMPLE["kickoff_utc"]) + timedelta(seconds=1)
        mutate(
            database, "UPDATE matches SET kickoff_utc=? WHERE match_id=?", (when.isoformat(), key)
        )
    elif problem == "reverse":
        mutate(
            database, "UPDATE matches SET home_team_id=2,away_team_id=1 WHERE match_id=?", (key,)
        )
    elif problem == "counterpart":
        mutate(
            database, "UPDATE matches SET counterpart_id=? WHERE match_id=?", (SAMPLE["fd_id"], key)
        )
    elif problem == "external_claim":
        add_copy(
            database,
            SAMPLE["fd_id"],
            "c500:unrelated-claim",
            league="无关合成联赛",
            kickoff_utc=SAMPLE["second_kickoff_utc"],
            counterpart_id=key,
        )
    elif problem == "wrong_source":
        with sqlite3.connect(database) as db:
            db.execute("DELETE FROM sfc_issue_matches WHERE match_id=?", (key,))
            db.execute(
                "UPDATE matches SET match_id='apif:900105',source='apif' WHERE match_id=?", (key,)
            )
            db.execute(
                "INSERT INTO sfc_issue_matches(issue_no,seq,match_id) "
                "VALUES('99105',1,'apif:900105')"
            )
    elif problem in {"missing_snapshot", "mismatched_snapshot", "duplicate_snapshot_seq"}:
        snapshot = json.loads(json.dumps([SAMPLE["sfc_projection"]]))
        if problem == "missing_snapshot":
            snapshot = []
        elif problem == "mismatched_snapshot":
            snapshot[0]["matched_identity"]["away"] = "合成第三队"
        else:
            snapshot.append(snapshot[0].copy())
        mutate(database, "UPDATE sfc_issues SET snapshot=?", (json.dumps(snapshot),))
    before = database.read_bytes()
    report = apif_reconcile.reconcile(database, "synthetic-c500-conflict")
    assert report["merged_teams"] == report["rekeyed_matches"] == report["deleted_teams"] == 0
    assert report["skipped_conflicts"] == 1
    assert database.read_bytes() == before
    assert not (database.parent / "state/audit/fdorg_relink.csv").exists()
