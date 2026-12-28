"""T237-6. Offline old club bindings with the synthetic T09/T10 and T202 fixtures."""

import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest

import test_apif_ingest as apif
import test_fdorg_ingest as fdorg
import test_t202_identity_retry as retry
from test_apif_ingest import db as db
from test_cloud_apis import environment as environment
from test_t202_identity_retry import database as database
from zucai import identity_retry, identity_retry_plan
from zucai.db import session_scope
from zucai.identity_clubs import ClubIndex
from zucai.identity_review import write_review
from zucai.models import Match, Team
from zucai.sources.apif_audit import audit_apif
from zucai.sources.fdorg_command import _audit

BINDING = "apif:日联赛杯:team:551"
ERROR = "已有生效的球队ID关联，新别名未获核准"


def entry(name="北港", scope=None):
    record = dict(status="auto_verified", canonical=name)
    if scope:
        record["binding_scope"] = dict(leagues=[scope], category="club/men/senior/first")
    return record


def cup(**changes):
    return apif.game(league="日联赛杯", competition_code="101", **changes)


def bind(session, binding=BINDING):
    home = session.get(Team, 1)
    home.aliases.extend([binding, "北港别称"])
    session.flush()
    return home


def test_old_binding_borrows_only_unscoped_proof_and_replays_once(db):
    aliases = {"日乙": {"551": entry("北港别称")}, "日职": {"551": entry(scope="日职")}}
    with session_scope(db) as s:
        home = bind(s)
        # Neither a cup nor another fixture less than 48 hours away vetoes a stored ID.
        apif.seed(s, "apif:earlier", when=apif.WHEN - timedelta(hours=19))
        index = ClubIndex(s.connection().connection.driver_connection, "apif", aliases)
        assert index.authority("日联赛杯", "551", [])["section"] == "previous"
        result = apif.ingest(s, cup(home_raw="西山"), mapping=aliases)
        assert result["inserted"] == 1
        assert s.get(Match, "apif:91001").home_team_id == home.id
        assert home.aliases.count("t209:" + BINDING) == 1
    path = Path(db.url.database)
    before = path.read_bytes()
    with session_scope(db) as s:
        assert apif.ingest(s, cup(home_raw="西山"), mapping=aliases)["unchanged"] == 1
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "aliases",
    [
        {"日乙": {"551": entry("东岸")}},
        {"日乙": {"551": entry(scope="日乙")}},
        {"日乙": {"551": entry(), "599": entry("北港别称")}},
        {"英超": {"551": entry()}},
        {},
        {"日乙": {"551": entry()}, "日职": {"551": entry("东岸", "日职")}},
    ],
    ids=["other-team", "scoped-only", "collision", "country", "withdrawn", "scoped-conflict"],
)
def test_failure_rejects_fixture_and_lists_group_with_reason(db, aliases):
    with session_scope(db) as s:
        home = bind(s)
        result = apif.ingest(s, cup(), mapping=aliases)
        assert result["rejected"][0]["reason"] == f"{ERROR}：{BINDING}"
        assert "t209:" + BINDING not in home.aliases
        assert s.get(Match, "apif:91001") is None
    database = Path(db.url.database)
    path = database.parent / "state/audit/apif_rejected_rows.csv"
    audit_apif(path, result["rejected"], "1" * 64)
    audit_apif(path, result["rejected"], "2" * 64)
    before = path.read_bytes()
    report = write_review(database, date(2026, 12, 26), apif_aliases=aliases)
    assert path.read_bytes() == before
    (row,) = report["rows"]
    assert (row["league"], row["provider_team_id"]) == ("日联赛杯", "551")
    assert row["reason"] and row["reason"] != ERROR
    assert (row["count"], row["example"]) == (1, "apif:91001")
    assert not write_review(database, date(2026, 12, 27), apif_aliases={"日乙": {"551": entry()}})[
        "rows"
    ]


@pytest.mark.parametrize("origin,accepted", [("英超", True), ("巴甲", False)])
def test_fdorg_binding_and_club_review_agree(db, origin, accepted):
    aliases = {origin: {"551": entry()}}
    binding = "fdorg:欧冠:team:551"
    with session_scope(db) as s:
        home = bind(s, binding)
        clubs = ClubIndex(s.connection().connection.driver_connection, "fdorg", aliases)
        assert (clubs.authority("欧冠", "551", [])["section"] == "previous") is accepted
        result = fdorg.ingest(s, fdorg.game(league="欧冠", competition_code="CL"), mapping=aliases)
        assert result["inserted"] == int(accepted)
        assert ("t209:" + binding in home.aliases) is accepted
        if accepted:
            assert s.get(Match, "fdorg:91001").home_team_id == home.id
        else:
            assert result["rejected"][0]["reason"] == f"{ERROR}：{binding}"
    if not accepted:
        database = Path(db.url.database)
        path = database.parent / "state/audit/fdorg_rejected_rows.csv"
        assert not write_review(database, date(2026, 12, 26), fdorg_aliases=aliases)["rows"]
        _audit(path, result["rejected"], "1" * 64)
        (row,) = write_review(database, date(2026, 12, 26), fdorg_aliases=aliases)["rows"]
        assert (row["provider"], row["example"]) == ("fdorg", "fdorg:91001")
        assert "UEFA" in row["reason"]


def test_linking_jc_confirms_existing_binding_without_creating_an_api_match(db):
    aliases = {"日乙": {"551": entry()}, "日联赛杯": {"552": entry("东岸")}}
    with session_scope(db) as s:
        home = bind(s)
        apif.seed(s, "jc:1", league="日联赛杯")
        result = apif.ingest(s, cup(), mapping=aliases)
        assert result["linked_existing"] == 1
        assert s.get(Match, "jc:1").counterpart_id == "apif:91001"
        assert s.get(Match, "apif:91001") is None
        assert home.aliases.count("t209:" + BINDING) == 1


def test_old_binding_still_requires_resolving_existing_temporary_identity(db):
    with session_scope(db) as s:
        home = bind(s)
        s.add(Team(name="apif:team:551"))
        s.flush()
        apif.seed(s, "apif:other", home="apif:team:551", league="日联赛杯")
        result = apif.ingest(s, cup(), mapping={"日乙": {"551": entry()}})
        assert "须先核对存量比赛" in result["rejected"][0]["reason"]
        assert "t209:" + BINDING not in home.aliases


def test_proposed_local_entry_stays_blocked(db):
    with session_scope(db) as s:
        bind(s)
        aliases = {"日联赛杯": {"551": dict(status="proposed")}, "日乙": {"551": entry()}}
        assert ERROR in apif.ingest(s, cup(), mapping=aliases)["rejected"][0]["reason"]


def test_rule_version_retries_finished_pages_once(database, monkeypatch):
    retry.pair(database)
    assert retry.run(database)["finished"] == 2
    assert retry.run(database, 1)["attempted"] == 0
    monkeypatch.setattr(identity_retry_plan, "RULE_VERSION", identity_retry_plan.RULE_VERSION + 1)
    assert retry.run(database, 1)["finished"] == 2
    assert retry.run(database, 2)["attempted"] == 0


@pytest.mark.parametrize("status", ["FT", "NS"])
def test_rechecking_rejected_original_keeps_an_unchanged_match_clock(database, status):
    sha = retry.store(database, status=status)
    retry.block(database, sha, reason=ERROR + "：apif:英甲:team:551", audit="rejected_rows")
    assert retry.run(database)["finished"] == 1
    page = next(identity_retry_plan.rows(database.parent, identity_retry_plan.PAGES))

    def snapshot():
        with sqlite3.connect(database) as con:
            return (
                con.execute("SELECT * FROM matches WHERE match_id='apif:9901'").fetchone(),
                con.execute("SELECT * FROM results WHERE match_id='apif:9901'").fetchone(),
            )

    # The confirmed match predates this rejected capture.
    with sqlite3.connect(database) as con:
        con.execute(
            "UPDATE matches SET result_checked_utc=? WHERE match_id='apif:9901'",
            ((retry.SEEN - timedelta(hours=1)).isoformat(),),
        )
    original = snapshot()
    assert original[0] and bool(original[1]) == (status == "FT")
    for _ in range(2):
        identity_retry._retry(database, page, {"9901"})
        assert snapshot() == original

    if status == "FT":
        # A genuine score correction must still arrive, even from this page.
        with sqlite3.connect(database) as con:
            con.execute(
                "UPDATE results SET home_goals=7, available_utc=?, available_source='captured' "
                "WHERE match_id='apif:9901'",
                ((retry.SEEN - timedelta(hours=1)).isoformat(),),
            )
        identity_retry._retry(database, page, {"9901"})
        assert snapshot()[1][1] == original[1][1] != 7
