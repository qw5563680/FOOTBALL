"""Exercise schedule changes against the public storage and archive paths offline."""

import json
import sqlite3
from datetime import timedelta
from types import SimpleNamespace

import pytest

from test_injuries_archive import publish
from test_injuries_storage import document, rows
from test_stats_context import ALIASES, FIX, page, refresh, save
from test_stats_context import database as database
from test_stats_rows import LocalRelease
from zucai.db import get_engine, session_scope
from zucai.injuries_storage import ingest_injuries
from zucai.models import ApifFixtureIndex, Match, MatchStat, Result, Team
from zucai.predict.national_teams import _match_identities
from zucai.prematch.official import _fixture
from zucai.prematch.schema import physical
from zucai.sources.apif_scoped_reconcile import _scoped_fixture_indexes
from zucai.sources.apif_stats import instant
from zucai.sources.base import RawStore
from zucai.stats_archive import check_injuries
from zucai.stats_context import refresh_context
from zucai.stats_people_identity import PeopleIdentity
from zucai.stats_people_queue import people_teams
from zucai.stats_storage import ingest_apif_payload, read_audit

OLD = "2024-10-02T19:00:00Z"
NEW = "2024-10-03T19:00:00Z"
OBSERVED = "2024-10-03T22:00:00Z"


def game(key, kickoff=NEW, status="finished"):
    return Match(
        match_id=key,
        source=key.split(":")[0],
        league="欧冠",
        kickoff_utc=kickoff,
        home_team_id=1,
        away_team_id=2,
        status=status,
    )


def prepare(database, case=None):
    engine = get_engine(database)
    with session_scope(engine) as session:
        item = session.get(ApifFixtureIndex, "102")
        session.get(Match, "jc:1").status = "scheduled" if case == "active" else "cancelled"
        session.add(game("fdorg:2", status="cancelled" if case == "cancelled" else "finished"))
        if case == "ambiguous":
            session.add(game("fdorg:3"))
        if case == "own":
            session.add(game("apif:102", OLD, "cancelled"))
            session.flush()
            item.match_id = "apif:102"
        if case == "provider":
            item.home_provider_id = 77
        if case == "stat":
            stat = json.loads((FIX / "t31/store.json").read_bytes())["stat"]
            stat.update(
                provider="apif", provider_fixture_id="102", match_id="jc:1", provider_team_id=1
            )
            session.add(MatchStat(**stat))
    engine.dispose()
    doc = page()
    doc["parameters"]["date"] = NEW[:10]
    doc["response"][0]["fixture"]["date"] = NEW
    return save(
        database.parent,
        doc,
        url="https://v3.football.api-sports.io/fixtures?date=" + NEW[:10],
        captured=OBSERVED,
    )


@pytest.mark.parametrize("case", ["provider", "active", "own", "cancelled", "ambiguous", "stat"])
def test_repoint_requires_unique_compatible_target_and_no_old_details(database, case):
    prepare(database, case)
    before = database.read_bytes()
    assert refresh(database, database.parent) == 0
    assert database.read_bytes() == before
    [receipt] = read_audit(database.parent / "state/audit/stats_link_audit.csv")
    assert receipt["outcome"] == "rejected"


def injury(database, kickoff, captured):
    doc = document()
    doc["parameters"]["league"] = "2"
    doc["response"] = doc["response"][:1]
    doc["results"] = 1
    entry = doc["response"][0]
    entry["fixture"].update(id=102, date=kickoff)
    entry["league"]["id"] = 2
    path = RawStore(database.parent / "observations").save(
        "api-football",
        "injuries",
        json.dumps(doc).encode(),
        "json",
        captured_at=instant(captured),
        status_code=200,
        url="https://v3.football.api-sports.io/injuries?league=2&season=2024",
    )
    ingest_injuries(database, path, league_id=2, season=2024, daily=False)


def test_repoint_keeps_published_injury_and_binds_next_version(database, tmp_path):
    injury(database, OLD, "2024-10-02T21:00:00Z")
    [old] = rows(database)
    assert old["match_id"] == "jc:1"
    release = LocalRelease(tmp_path / "release")
    publish(database, tmp_path / "assets", release)
    path = prepare(database)
    sha = json.loads(path.with_suffix(".json.meta.json").read_bytes())["sha256"]

    def replay(previous):
        return refresh_context(
            database,
            tmp_path / "raw",
            str,
            fixture_filters={path: {"102"}},
            previous_receipts=previous,
        )

    assert replay({}) == (1, 0)
    audit = tmp_path / "state/audit/stats_link_audit.csv"
    [receipt] = read_audit(audit)
    assert (receipt["outcome"], receipt["reason"], receipt["detail"]) == (
        "linked",
        "repointed_cancelled_target",
        "原比赛已取消，改指向同场 fdorg:2",
    )
    engine = get_engine(database)
    with session_scope(engine) as session:
        item = session.get(ApifFixtureIndex, "102")
        assert item.match_id == "fdorg:2" and instant(item.kickoff_utc) == instant(NEW)
        assert item.evidence["home"]["canonical"] == "主队"
        assert item.evidence["away"]["canonical"] == "客队"
        assert item.evidence["fixture"]["fixture"]["date"] == NEW
        [move] = item.evidence["repoints"]
        assert move["from_match_id"] == "jc:1" and move["to_match_id"] == "fdorg:2"
        assert instant(move["captured_utc"]) == instant(OBSERVED)
        assert move["raw_sha256"] == sha
    engine.dispose()
    before = database.read_bytes()
    assert replay({"102": receipt}) == (0, 0)
    assert database.read_bytes() == before and read_audit(audit) == [receipt]
    assert rows(database) == [old]
    injury(database, NEW, "2024-10-03T23:00:00Z")
    first, second = rows(database)
    assert first == old
    assert second["match_id"] == "fdorg:2" and second["version"] == 2
    publish(database, tmp_path / "assets", release, "second")
    with sqlite3.connect(database) as db:
        check_injuries(db)
        for sql in (
            "UPDATE match_injuries SET side='away' WHERE version=1",
            "UPDATE match_injuries SET team_id=2 WHERE version=1",
            "UPDATE match_injuries SET provider_season=2023 WHERE version=1",
            "UPDATE match_injuries SET "
            "fixture_kickoff_utc='2024-10-02T12:00:00.000000Z' WHERE version=1",
            "UPDATE apif_fixture_index SET evidence=json_remove(evidence,'$.repoints')",
        ):
            db.execute(sql)
            with pytest.raises(ValueError, match="伤停"):
                check_injuries(db)
            db.rollback()


def test_page_four_hours_from_match_despite_two_hours_from_index(database):
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.get(ApifFixtureIndex, "102").kickoff_utc = instant(OLD) + timedelta(hours=2)
    engine.dispose()
    fixture = page()["response"][0]
    fixture["fixture"]["date"] = "2024-10-02T23:00:00Z"
    result = ingest_apif_payload(
        database,
        (FIX / "t30/lineups.json").read_bytes(),
        dict(captured_utc=OBSERVED, raw_sha256="b" * 64, raw_location="fixture://lineups"),
        fixture=fixture,
        endpoint="lineups",
        daily=False,
    )
    assert result["rejected"] and not result["inserted"]
    [receipt] = read_audit(database.parent / "state/audit/stats_ingest_audit.csv")
    assert receipt["detail"] == "缺少一致的关联索引"


@pytest.mark.parametrize("hours,linked", [(1, True), (3, True), (4, False)])
def test_five_consumers_keep_identity_and_share_window(database, hours, linked):
    at = instant(OBSERVED)
    engine = get_engine(database)
    with session_scope(engine) as session:
        index = session.get(ApifFixtureIndex, "102")
        moved = instant(OLD) + timedelta(hours=hours)
        index.kickoff_utc = moved
        fixture = page()["response"][0]
        fixture["fixture"]["date"] = moved.isoformat()
        index.evidence = dict(index.evidence, fixture=fixture, fixture_captured_utc=OBSERVED)
        session.flush()
        teams, _ = people_teams(session, at, aliases=ALIASES)
        assert {team.provider_id for team in teams} == ({1, 2} if linked else set())
        resolver = PeopleIdentity(session)
        resolver.approvals = {1, 2}
        resolver._read_teams_and_matches()
        assert bool(resolver.observations[1][("欧冠", 1)]) is linked
        # Prematch uses its own set of leagues, including the Premier League.
        fixture["league"]["id"] = 39
        index.provider_league_id = 39
        index.league = "英超"
        session.get(Match, "jc:1").league = "英超"
        session.flush()
        row = dict(
            match_id="jc:1",
            kickoff_utc=OLD,
            home="主队",
            away="客队",
            league="英超",
            home_team_id=1,
            away_team_id=2,
        )
        history = SimpleNamespace(
            session=session,
            tables={"apif_fixture_index"},
            matches={"jc:1": row},
            groups={physical(row): [row]},
        )
        assert bool(_fixture(history, row, at)) is linked
        index.league = "欧冠"
        index.provider_league_id = 2
        own = game("apif:102", OLD)
        session.add(own)
        session.flush()
        index.match_id = own.match_id
        session.add(
            Result(
                match_id=own.match_id,
                home_goals=1,
                away_goals=0,
                available_utc=OBSERVED,
                available_source="fixture",
            )
        )
        session.flush()
        ids, _, _ = _match_identities(session, {"欧冠": 2})
        assert ids[own.match_id] == ((1, 2) if linked else (None, None))
        args = (session, [own], "欧冠", "2", session.get(Team, 1), "1")
        if linked:
            assert _scoped_fixture_indexes(*args) == [(index, "home")]
        else:
            with pytest.raises(ValueError, match="开球"):
                _scoped_fixture_indexes(*args)
    engine.dispose()
