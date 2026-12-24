"""Verified archived fixture contexts and actual capture clocks, entirely offline."""

import copy
import json
from pathlib import Path

import pytest
from sqlalchemy import select

from zucai.db import get_engine, init_db, session_scope
from zucai.models import ApifFixtureIndex, Match, MatchLineup, Team
from zucai.sources.apif_stats import instant
from zucai.sources.base import RawStore
from zucai.stats_context import refresh_context
from zucai.stats_link import link_fixtures
from zucai.stats_storage import ingest_apif, read_audit

FIX = Path(__file__).parents[1] / "data/fixtures"
DOCUMENT = json.loads((FIX / "t32/daily_context.json").read_text())
ALIASES = json.loads((FIX / "t31/aliases.json").read_text())
OBSERVED_BATCH = FIX / "t164-backfill/47639144775-1.observed.json"


def page():
    return copy.deepcopy(DOCUMENT["date_page"])


def initial():
    doc = page()
    doc["parameters"] = {"league": "2", "season": "2024"}
    doc["response"][0]["fixture"]["status"]["short"] = "NS"
    return doc


@pytest.fixture
def database(tmp_path, monkeypatch):
    def forbid_network(*args, **kwargs):
        raise AssertionError("context refresh must only use archived fixtures")

    monkeypatch.setattr("requests.sessions.Session.request", forbid_network)
    config = tmp_path / "config/team_aliases"
    config.mkdir(parents=True)
    (config / "api_football.json").write_text(json.dumps(ALIASES))
    monkeypatch.setattr("zucai.stats_context.CONFIG_ROOT", config.parent)
    path = tmp_path / "feeds.db"
    engine = get_engine(path)
    init_db(engine)
    store = json.loads((FIX / "t31/store.json").read_text())
    with session_scope(engine) as session:
        session.add_all(Team(**row) for row in store["teams"])
        session.flush()
        session.add_all(Match(**row) for row in store["matches"])
        session.flush()
        assert (
            link_fixtures(
                session,
                initial(),
                league_id=2,
                season=2024,
                aliases=ALIASES,
                metadata=dict(
                    captured_utc="2024-10-02T17:00:00Z",
                    raw_sha256="a" * 64,
                    raw_location="fixture://initial",
                ),
            )["linked"]
            == 1
        )
    engine.dispose()
    return path


def save(tmp_path, doc=None, *, url=None, captured="2024-10-02T20:00:00Z"):
    return RawStore(tmp_path / "raw").save(
        "api-football",
        "fixtures",
        json.dumps(doc or page()).encode(),
        "json",
        captured_at=instant(captured),
        url=url or "https://v3.football.api-sports.io/fixtures?date=2024-10-02",
        status_code=200,
    )


def refresh(database, tmp_path):
    updated, skipped = refresh_context(
        database, tmp_path / "raw", lambda path: "fixture://" + path.name
    )
    assert skipped == 0
    return updated


def evidence(database):
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            return copy.deepcopy(session.get(ApifFixtureIndex, "102").evidence)
    finally:
        engine.dispose()


def test_verified_date_page_refreshes_context_and_provenance_idempotently(database, tmp_path):
    path = save(tmp_path)
    meta = json.loads(path.with_suffix(".json.meta.json").read_text())
    assert refresh(database, tmp_path) == 1
    result = evidence(database)
    assert result["fixture"] == page()["response"][0]
    assert instant(result["fixture_captured_utc"]) == instant(meta["fetched_at_utc"])
    assert result["fixture_raw_sha256"] == meta["sha256"]
    assert result["fixture_raw_location"] == "fixture://" + path.name
    before = database.read_bytes()
    assert refresh(database, tmp_path) == 0
    assert database.read_bytes() == before


def test_date_page_can_link_existing_match_and_reports_change(database, tmp_path):
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.delete(session.get(ApifFixtureIndex, "102"))
    engine.dispose()
    save(tmp_path)
    assert refresh(database, tmp_path) == 1
    assert evidence(database)["fixture"] == page()["response"][0]


def test_only_schedule_pages_refresh_context_alongside_an_observed_batch(database, tmp_path):
    api = "https://v3.football.api-sports.io/fixtures?"
    save(tmp_path)
    season = page()
    season["parameters"] = {"league": "2", "season": "2024", "page": "1"}
    league_page = save(
        tmp_path, season, url=api + "league=2&season=2024&page=1", captured="2024-10-02T20:10:00Z"
    )
    batch = json.loads(OBSERVED_BATCH.read_bytes())["batch"]
    path = save(
        tmp_path,
        batch,
        url=api + "ids=" + batch["parameters"]["ids"],
        captured="2026-12-06T10:36:11Z",
    )
    raw_before = path.read_bytes()
    assert refresh_context(database, tmp_path / "raw", str) == (2, 1)
    assert evidence(database)["fixture_raw_location"] == str(league_page)
    assert evidence(database)["fixture"] == season["response"][0]
    assert path.read_bytes() == raw_before
    assert refresh_context(database, tmp_path / "raw", str) == (0, 1)


@pytest.mark.parametrize("case", ["url", "parameters", "query_page", "duplicate", "sha", "paging"])
def test_batch_scope_does_not_bypass_archive_validation(database, tmp_path, case):
    api = "https://v3.football.api-sports.io/fixtures?"
    doc = json.loads(OBSERVED_BATCH.read_bytes())["batch"]
    url = api + "ids=" + doc["parameters"]["ids"]
    if case == "url":
        url = url.replace("https://", "http://")
    elif case == "parameters":
        doc["parameters"]["ids"] = "102"
    elif case == "query_page":
        doc["parameters"]["page"] = "2"
        url += "&page=2"
    elif case == "duplicate":
        doc["parameters"]["ids"] = "102-102"
        url = api + "ids=102-102"
    elif case == "paging":
        doc["paging"] = {"current": 2, "total": 2}
    path = save(tmp_path, doc, url=url)
    if case == "sha":
        path.write_bytes(path.read_bytes() + b"\n")
    before = database.read_bytes()
    if case == "paging":
        assert refresh_context(database, tmp_path / "raw", str) == (0, 0)
    else:
        with pytest.raises(ValueError):
            refresh_context(database, tmp_path / "raw", str)
    assert database.read_bytes() == before


@pytest.mark.parametrize(
    "url",
    [
        "http://v3.football.api-sports.io/fixtures?date=2024-10-02",
        "https://v3.football.api-sports.io.evil/fixtures?date=2024-10-02",
        "https://user@v3.football.api-sports.io/fixtures?date=2024-10-02",
        "https://v3.football.api-sports.io/fixtures?date=2024-10-02#fragment",
        "https://v3.football.api-sports.io/injuries?date=2024-10-02",
        "https://v3.football.api-sports.io/fixtures?date=2024-10-03",
        "https://v3.football.api-sports.io/fixtures?date=2024-10-02&date=2024-10-02",
        "https://v3.football.api-sports.io/fixtures?date=2024-10-02&key=unexpected",
    ],
)
def test_untrusted_original_url_or_parameter_scope_cannot_refresh(database, tmp_path, url):
    save(tmp_path, url=url)
    before = database.read_bytes()
    with pytest.raises(ValueError):
        refresh(database, tmp_path)
    assert database.read_bytes() == before


def test_sha_and_exact_envelope_parameter_validation(database, tmp_path):
    path = save(tmp_path)
    path.write_text(json.dumps(initial()))
    before = database.read_bytes()
    with pytest.raises(ValueError, match="哈希"):
        refresh(database, tmp_path)
    assert database.read_bytes() == before


@pytest.mark.parametrize(
    "case",
    [
        "duplicate",
        "cross_league_duplicate",
        "reverse",
        "date_scope",
        "ambiguous_match",
        "corrupt_index_team",
    ],
)
def test_rejected_identity_observation_never_refreshes_existing_context(database, tmp_path, case):
    doc = page()
    if case in {"duplicate", "cross_league_duplicate"}:
        other = copy.deepcopy(doc["response"][0])
        if case == "cross_league_duplicate":
            other["league"]["id"] = 39
        doc["response"].append(other)
        doc["results"] = 2
    elif case == "reverse":
        row = doc["response"][0]
        row["teams"]["home"], row["teams"]["away"] = row["teams"]["away"], row["teams"]["home"]
    elif case == "date_scope":
        doc["response"][0]["fixture"]["date"] = "2024-10-03T19:00:00Z"
    elif case == "corrupt_index_team":
        engine = get_engine(database)
        with session_scope(engine) as session:
            session.add(Team(id=3, name="Unrelated existing team", aliases=[]))
            session.flush()
            session.get(ApifFixtureIndex, "102").home_team_id = 3
        engine.dispose()
    else:
        engine = get_engine(database)
        with session_scope(engine) as session:
            match = session.get(Match, "jc:1")
            session.add(
                Match(
                    match_id="jc:ambiguous",
                    source="jc",
                    league=match.league,
                    home_team_id=match.home_team_id,
                    away_team_id=match.away_team_id,
                    kickoff_utc=match.kickoff_utc,
                )
            )
        engine.dispose()
    save(tmp_path, doc)
    before = evidence(database)
    assert refresh(database, tmp_path) == 0
    assert evidence(database) == before
    audit = read_audit(database.parent / "state/audit/stats_link_audit.csv")
    assert audit and all(row["outcome"] == "rejected" for row in audit)


@pytest.mark.parametrize(
    "hours,move_match,allowed",
    [(-3, False, True), (3, False, True), (1, False, True), (4, False, False), (4, True, True)],
)
def test_refresh_uses_match_three_hour_window(database, tmp_path, hours, move_match, allowed):
    from datetime import timedelta

    doc = page()
    old = instant(doc["response"][0]["fixture"]["date"])
    kickoff = old + timedelta(hours=hours)
    doc["response"][0]["fixture"]["date"] = kickoff.isoformat()
    engine = get_engine(database)
    if move_match:
        with session_scope(engine) as session:
            session.get(Match, "jc:1").kickoff_utc = kickoff.isoformat()
    path = save(tmp_path, doc)
    before = evidence(database)
    assert refresh(database, tmp_path) == int(allowed)
    with session_scope(engine) as session:
        item = session.get(ApifFixtureIndex, "102")
        assert instant(item.kickoff_utc) == (kickoff if allowed else old)
        if allowed:
            [change] = item.evidence["kickoff_history"]
            assert instant(change["previous_kickoff_utc"]) == old
            assert instant(change["captured_utc"]) == instant("2024-10-02T20:00:00Z")
            assert (
                change["raw_sha256"]
                == json.loads(path.with_suffix(".json.meta.json").read_bytes())["sha256"]
            )
        else:
            assert item.evidence == before
            [receipt] = read_audit(tmp_path / "state/audit/stats_link_audit.csv")
            assert receipt["reason"] == "同窗冲突"
            assert receipt["detail"] == "fixture 开球偏离比赛超过三小时"
    engine.dispose()
    if allowed:
        state = database.read_bytes()
        save(tmp_path, captured="2024-10-02T19:00:00Z")
        assert refresh(database, tmp_path) == 0
        assert database.read_bytes() == state


def test_repair_latest_retained_kickoff_once_without_raw(database, tmp_path):
    engine = get_engine(database)
    with session_scope(engine) as session:
        item = session.get(ApifFixtureIndex, "102")
        doc = page()["response"][0]
        doc["fixture"]["date"] = "2024-10-02T20:00:00Z"
        item.evidence = dict(
            item.evidence,
            fixture=doc,
            fixture_captured_utc="2024-10-03T03:00:00Z",
            fixture_raw_sha256="b" * 64,
        )
    assert refresh(database, tmp_path) == 1
    with session_scope(engine) as session:
        item = session.get(ApifFixtureIndex, "102")
        assert instant(item.kickoff_utc) == instant(doc["fixture"]["date"])
        [change] = item.evidence["kickoff_history"]
        assert instant(change["previous_kickoff_utc"]) == instant("2024-10-02T19:00:00Z")
        assert change["captured_utc"] == item.evidence["fixture_captured_utc"]
        assert change["raw_sha256"] == "b" * 64
    engine.dispose()
    before = database.read_bytes()
    assert refresh(database, tmp_path) == 0
    assert database.read_bytes() == before


@pytest.mark.parametrize("captured", ["2024-10-02T16:00:00Z", "2024-10-02T17:00:00Z"])
def test_old_or_same_timestamp_conflicting_context_is_preserved(database, tmp_path, captured):
    before = evidence(database)
    save(tmp_path, captured=captured)
    assert refresh(database, tmp_path) == 0
    assert evidence(database) == before


@pytest.mark.parametrize(
    "captured,expected", [("2024-10-02T18:15:00Z", True), ("2024-10-02T19:05:00Z", False)]
)
def test_lineups_storage_uses_actual_capture_not_pregame_planning_time(
    database, tmp_path, captured, expected
):
    planned_at = instant("2024-10-02T18:15:00Z")
    assert planned_at < instant(initial()["response"][0]["fixture"]["date"])
    path = RawStore(tmp_path / "raw").save(
        "api-football",
        "lineups",
        (FIX / "t30/lineups.json").read_bytes(),
        "json",
        captured_at=instant(captured),
        url="https://v3.football.api-sports.io/fixtures/lineups?fixture=102",
        status_code=200,
    )
    result = ingest_apif(database, path, endpoint="lineups")
    assert result["inserted"] > 0 and result["rejected"] == 0
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            rows = list(session.scalars(select(MatchLineup)))
            assert rows and all(row.captured_before_kickoff is expected for row in rows)
            assert all(instant(row.captured_utc) == instant(captured) for row in rows)
    finally:
        engine.dispose()
