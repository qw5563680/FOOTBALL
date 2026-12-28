"""T231: synthetic T40 daily observations and T41 whole-team merges."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

import test_jc_counterpart as daily
from test_jc_counterpart import db as db
from test_reconcile_jc import CONFLICT, SAMPLE, add_copy, audit, inventory
from test_reconcile_jc import make_database as make_database
from zucai.db import get_engine, session_scope
from zucai.models import Match
from zucai.result_source_links import current_pairs, record_result_link
from zucai.sources import apif_reconcile
from zucai.sources.apif_reconcile import reconcile

PAIR = SAMPLE["pairs"][0]
API = f"fdorg:{PAIR['api_id']}"
JC = PAIR["jc_id"]
FD = "fd:elsewhere"
CLOCKS = ("current", "jc_old", "both_old")
CASES = ("empty", "self", "fd_missing", "fd_saved", "other", "api_linked", "claimed")


@pytest.fixture
def provider():
    return "fdorg"


def prepare(database, clock, case):
    engine = get_engine(database)
    with session_scope(engine) as session:
        jc, api = session.get(Match, JC), session.get(Match, API)
        if case in ("fd_missing", "fd_saved"):
            jc.counterpart_id = FD
            if case == "fd_saved":
                add_copy(session, jc, FD, kickoff_utc=SAMPLE["historical_utc"])
        elif case == "self":
            jc.counterpart_id = API
        elif case == "other":
            jc.counterpart_id = "apif:other"
        elif case == "api_linked":
            api.counterpart_id = FD
        elif case == "claimed":
            add_copy(
                session, jc, "fd:claim", counterpart_id=JC, kickoff_utc=SAMPLE["historical_utc"]
            )
    engine.dispose()
    if clock != "current":
        with sqlite3.connect(database) as conn:
            conn.execute(
                "UPDATE matches SET kickoff_utc=? WHERE match_id=? OR ?",
                (SAMPLE["kickoff_utc"], API if clock == "api_old" else JC, clock == "both_old"),
            )


@pytest.mark.parametrize("clock", CLOCKS)
@pytest.mark.parametrize("case", CASES)
def test_merge_pointer_matrix(make_database, clock, case):
    database = make_database()
    prepare(database, clock, case)
    before = database.read_bytes()
    start = datetime.now(UTC)
    report = reconcile(database, "merge")
    end = datetime.now(UTC)
    (merge,) = audit(database, "fdorg_identity_merges")
    keep = clock == "current" and case == "fd_missing"
    if case != "empty" and not keep:
        assert report["merged_teams"] == report["rekeyed_matches"] == 0
        assert report["skipped_conflicts"] == 1
        assert merge["reason"] == CONFLICT
        assert database.read_bytes() == before
        assert not (database.parent / "state/audit/jc_relink.csv").exists()
        return
    assert report["merged_teams"] == report["rekeyed_matches"] == 1
    assert merge["reason"] == "merged_and_linked"
    (link,) = audit(database, "jc_relink")
    assert (link["api_id"], link["jc_id"], link["outcome"]) == (API, JC, "linked")
    assert link["reason"] == ("reconcile_fd_pointer" if keep else "reconcile")
    with sqlite3.connect(database) as conn:
        assert conn.execute(
            "SELECT home_team_id,away_team_id,counterpart_id FROM matches WHERE match_id=?", (API,)
        ).fetchone() == (PAIR["home"], PAIR["canonical_id"], None)
        assert conn.execute(
            "SELECT counterpart_id FROM matches WHERE match_id=?", (JC,)
        ).fetchone() == (FD if keep else API,)
        proofs = conn.execute(
            "SELECT provider_match_id,counterpart_id,verified_utc FROM result_source_links"
        ).fetchall()
    if keep:
        ((source, target, observed),) = proofs
        assert (source, target) == (API, JC)
        assert start <= datetime.fromisoformat(observed) <= end
    else:
        assert proofs == []
    frozen = inventory(database)
    assert reconcile(database, "repeat")["rekeyed_matches"] == 0
    assert inventory(database) == frozen


def test_provider_only_legacy_clock_stays_blocked(make_database):
    database = make_database()
    prepare(database, "api_old", "fd_missing")
    before = database.read_bytes()
    assert reconcile(database, "legacy")["skipped_conflicts"] == 1
    assert audit(database, "fdorg_identity_merges")[0]["reason"] == CONFLICT
    assert database.read_bytes() == before


def test_one_other_conflict_blocks_the_entire_team(make_database):
    database = make_database()
    prepare(database, "current", "fd_missing")
    engine = get_engine(database)
    with session_scope(engine) as session:
        for original, key in [(API, "fdorg:older"), (JC, "jc:older")]:
            add_copy(
                session,
                session.get(Match, original),
                key,
                kickoff_utc=SAMPLE["historical_utc"],
                counterpart_id="apif:occupied" if original == JC else None,
            )
    engine.dispose()
    before = database.read_bytes()
    report = reconcile(database, "whole_team")
    assert report["merged_teams"] == report["rekeyed_matches"] == 0
    assert report["skipped_conflicts"] == 1
    assert audit(database, "fdorg_identity_merges")[0]["reason"] == CONFLICT
    assert database.read_bytes() == before
    assert not (database.parent / "state/audit/jc_relink.csv").exists()


def _with_prior_proof(make_database, another, stored_fd):
    database = make_database(SAMPLE["pairs"][: 2 if another else 1])
    prepare(database, "current", "fd_missing")
    engine = get_engine(database)
    with session_scope(engine) as session:
        # An old proof survives a reschedule outside the reverse lookup window.
        jc = session.get(Match, JC)
        when = datetime.fromisoformat(jc.kickoff_utc)
        add_copy(session, jc, "fdorg:prior", kickoff_utc=when - timedelta(hours=2))
        session.flush()
        prior = session.get(Match, "fdorg:prior")
        record_result_link(session, prior, jc, datetime.now(UTC))
        prior.kickoff_utc = when - timedelta(hours=4)
        if stored_fd:
            # T105 requires all leagues to pass when a stored FD pair is present.
            path = apif_reconcile.FDORG_ALIASES
            aliases = json.loads(path.read_bytes())
            aliases["意甲"] = aliases[PAIR["league"]]
            path.write_text(json.dumps(aliases), encoding="utf-8")
            add_copy(session, session.get(Match, API), "fdorg:italy", league="意甲")
            add_copy(session, jc, "fd:italy", league="意甲")
        if not another:
            # This pair sorts first. A later conflict must roll its proof back too.
            add_copy(
                session, session.get(Match, API), "fdorg:0", kickoff_utc=SAMPLE["historical_utc"]
            )
            add_copy(
                session, jc, "jc:0", kickoff_utc=SAMPLE["historical_utc"], counterpart_id="fd:0"
            )
    engine.dispose()
    return database


@pytest.mark.parametrize("another, stored_fd", [(False, False), (True, False), (False, True)])
def test_stale_proof_remains_in_history_without_blocking_merge(make_database, another, stored_fd):
    database = _with_prior_proof(make_database, another, stored_fd)
    report = reconcile(database, "stale_proof")
    assert report["status"] == "complete" and report["skipped_conflicts"] == 0
    assert report["merged_teams"] == 1 + int(another)
    assert report["rekeyed_matches"] == 2 + int(stored_fd)
    assert {row["jc_id"] for row in audit(database, "jc_relink")} == {
        JC,
        SAMPLE["pairs"][1]["jc_id"] if another else "jc:0",
    }
    with sqlite3.connect(database) as conn:
        assert conn.execute(
            "SELECT counterpart_id FROM matches WHERE match_id=?", (JC,)
        ).fetchone() == (FD,)
        assert set(
            conn.execute(
                "SELECT provider_match_id FROM result_source_links WHERE counterpart_id=?", (JC,)
            )
        ) == {("fdorg:prior",), (API,)}
        assert [key for key, peer in current_pairs(conn) if peer == JC] == [API]
        if stored_fd:
            assert conn.execute(
                "SELECT counterpart_id FROM matches WHERE match_id='fdorg:italy'"
            ).fetchone() == ("fd:italy",)


@pytest.mark.parametrize("another, stored_fd", [(False, False), (True, False), (False, True)])
def test_existing_proof_blocks_only_its_own_team(make_database, another, stored_fd, monkeypatch):
    database = _with_prior_proof(make_database, another, stored_fd)

    # A live competitor at preflight would already fail reverse lookup. Bring it
    # back into its original window at write time to exercise the real proof
    # conflict and savepoint rollback, including any earlier successful pair.
    def record_after_return(session, game, peer, observed):
        if peer.match_id == JC:
            prior = session.get(Match, "fdorg:prior")
            prior.kickoff_utc = datetime.fromisoformat(peer.kickoff_utc) - timedelta(hours=2)
        return record_result_link(session, game, peer, observed)

    monkeypatch.setattr(apif_reconcile, "record_result_link", record_after_return)
    before = database.read_bytes()
    report = reconcile(database, "existing_proof")
    assert report["status"] == "partial" and report["skipped_conflicts"] == 1 + int(stored_fd)
    assert report["merged_teams"] == report["rekeyed_matches"] == int(another)
    reasons = {row["reason"] for row in audit(database, "fdorg_identity_merges")}
    assert "赛果关联组件存在同来源的多个比赛" in reasons
    if stored_fd:
        assert "FD 同场例外要求整支球队全部比赛检查通过" in reasons
        assert not (database.parent / "state/audit/fdorg_relink.csv").exists()
    if not another:
        assert database.read_bytes() == before
        assert not (database.parent / "state/audit/jc_relink.csv").exists()
        return
    (linked,) = audit(database, "jc_relink")
    assert linked["jc_id"] == SAMPLE["pairs"][1]["jc_id"]
    with sqlite3.connect(database) as conn:
        assert conn.execute(
            "SELECT away_team_id FROM matches WHERE match_id=?", (API,)
        ).fetchone() == (PAIR["temporary_id"],)
        assert conn.execute(
            "SELECT counterpart_id FROM matches WHERE match_id=?", (JC,)
        ).fetchone() == (FD,)
        assert conn.execute(
            "SELECT provider_match_id,counterpart_id FROM result_source_links"
        ).fetchall() == [("fdorg:prior", JC)]


def prepare_daily(s, provider, case):
    if case in ("fd_missing", "fd_saved", "fd_claimed"):
        s.get(Match, daily.JC).counterpart_id = FD
        if case == "fd_saved":
            daily.seed(s, FD, hours=-24)
        if case == "fd_claimed":
            daily.conflict(s, provider, "jc_claimed")
    elif case == "self":
        s.get(Match, daily.JC).counterpart_id = f"{provider}:{daily.SAMPLE['provider_match_id']}"
    elif case != "empty":
        daily.conflict(s, provider, {"other": "jc_linked", "claimed": "jc_claimed"}.get(case, case))
    s.flush()


@pytest.mark.parametrize("provider", ["fdorg", "apif"])
@pytest.mark.parametrize("case", (*CASES, "fd_claimed"))
def test_daily_pointer_matrix_twice(db, provider, case):
    with session_scope(db) as s:
        prepare_daily(s, provider, case)
        before = daily.unchanged_columns(s)
        previous = s.get(Match, daily.JC).counterpart_id
        for turn in range(2):
            report = daily.ingest(s, provider)
            assert daily.unchanged_columns(s) == before
            assert s.get(Match, daily.JC).counterpart_id == (
                previous
                or (f"{provider}:{daily.SAMPLE['provider_match_id']}" if case == "empty" else None)
            )
            if case in ("empty", "self") or (case == "fd_missing" and provider == "fdorg"):
                late = case == "empty" and turn == 0
                assert report["linked_late_jc"] == late
                assert report["linked_existing"] == (not late)
                assert report["suspected_duplicates"] == 0
            else:
                assert report["suspected_duplicates"] == 1
                (suspect,) = report["suspected"]
                if case == "claimed" or (case == "fd_claimed" and provider == "fdorg"):
                    assert suspect["reason"] == "jc 行已被其他比赛声明"
                elif case == "api_linked":
                    assert suspect["reason"] == (
                        "既有 apif→fd 链接与当前观察不符"
                        if provider == "apif"
                        else "API 行已有 counterpart"
                    )
                else:
                    assert suspect["reason"] == "jc 行已有不同 counterpart"


def test_cleanup_command_does_not_take_the_fd_exception(db):
    from pathlib import Path

    from zucai.sources.jc_counterpart import relink_jc

    with session_scope(db) as s:
        prepare_daily(s, "fdorg", "fd_missing")
    path = Path(db.url.database)
    before = path.read_bytes()
    report = relink_jc(path)
    assert report["linked"] == 0 and report["skipped"] == 1
    assert report["pairs"][0]["reason"] == "jc 行已有不同 counterpart"
    assert path.read_bytes() == before


def test_daily_rechecks_an_actually_merged_pair(make_database):
    from zucai.sources.api_common import ApiGame
    from zucai.sources.fdorg_ingest import import_fdorg_games

    database = make_database()
    prepare(database, "current", "fd_missing")
    assert reconcile(database, "merge")["rekeyed_matches"] == 1
    league = PAIR["league"]
    aliases = {
        "901": dict(canonical=dict(SAMPLE["teams"])[PAIR["home"]], status="auto_verified"),
        PAIR["team_id"]: dict(canonical=PAIR["canonical"], status="approved"),
    }
    game = ApiGame(
        provider="fdorg",
        provider_match_id=int(PAIR["api_id"]),
        competition_code="EL",
        league=league,
        kickoff_utc=datetime.fromisoformat(SAMPLE["kickoff_utc"]),
        status="FINISHED",
        home_raw="Home FC",
        away_raw="Away FC",
        home_provider_id=901,
        away_provider_id=int(PAIR["team_id"]),
        full=tuple(SAMPLE["api_score"]),
        half=None,
        regular_time_basis="regular",
    )
    engine = get_engine(database)
    with session_scope(engine) as s:
        report = import_fdorg_games(
            s,
            [game],
            seen=datetime.fromisoformat(SAMPLE["available_utc"]),
            assume=None,
            aliases={league: aliases},
        )
        assert report["linked_existing"] == 1 and report["suspected_duplicates"] == 0
        assert s.get(Match, JC).counterpart_id == FD
    engine.dispose()
    with sqlite3.connect(database) as con:
        assert con.execute("SELECT count(*) FROM result_source_links").fetchone() == (1,)
