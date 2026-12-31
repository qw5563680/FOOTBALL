"""Replay rejected and recovered fixture responses through the actual tail collector."""

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from zipfile import ZipFile

import pytest
import responses
from requests import ConnectionError

from test_stats_batch import FIX, NOW
from test_stats_batch import batch as batch
from test_t141_people_tail import calls, register_people
from zucai import stats_people_queue
from zucai.cloud_feeds import archive_info, export_feeds
from zucai.db import get_engine, session_scope
from zucai.models import ApifFixtureIndex, Match, Result
from zucai.sources.api_football import API
from zucai.stats_batch import collect_batch
from zucai.stats_cursor import CURSOR_FILE, load_cursor, save_cursor
from zucai.stats_people_queue import TeamScope
from zucai.stats_schedule import is_error_review, plan, record, unit
from zucai.stats_tail import TailBudget

SOURCE = FIX / "t164-backfill/constructed-not-observed.json"
REJECTED = "批量回答的比赛编号、状态、开球或主客联赛季与已存记录不符"


def _fixture(database, number, season):
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            original = session.get(ApifFixtureIndex, "102")
            match_id = f"jc:t167:{number}"
            kickoff = datetime(season, 10, 25, 18, tzinfo=UTC)
            match = Match(
                match_id=match_id,
                source="jc",
                league=original.league,
                home_team_id=original.home_team_id,
                away_team_id=original.away_team_id,
                kickoff_utc=kickoff,
                status="finished",
            )
            session.add(match)
            session.flush()
            session.add(Result(match_id=match_id, home_goals=1, away_goals=0))
            fields = {
                column.name: getattr(original, column.name) for column in original.__table__.columns
            }
            evidence = deepcopy(original.evidence)
            fixture = evidence["fixture"]
            fixture["fixture"].update(
                id=number, date=kickoff.isoformat(), timestamp=int(kickoff.timestamp())
            )
            fixture["league"]["season"] = season
            session.add(
                ApifFixtureIndex(
                    **dict(
                        fields,
                        provider_fixture_id=str(number),
                        match_id=match_id,
                        season=season,
                        kickoff_utc=kickoff,
                        evidence=evidence,
                    )
                )
            )
    finally:
        engine.dispose()
    return fixture


def _register(http, *fixtures, rejected=False, status=200, transport=None, errors=None):
    ids = "-".join(str(fixture["fixture"]["id"]) for fixture in fixtures)
    url = f"{API}/fixtures?ids={ids}"
    if transport:
        http.get(url, body=transport)
        return
    statistics = json.loads(SOURCE.read_bytes())["response"][0]["statistics"]
    members = [dict(deepcopy(fixture), statistics=statistics) for fixture in fixtures]
    if rejected:
        teams = members[0]["teams"]
        teams["home"], teams["away"] = teams["away"], teams["home"]
    http.get(
        url,
        status=status,
        json={
            "get": "fixtures",
            "parameters": {"ids": ids},
            "errors": errors or [],
            "results": len(members),
            "paging": {"current": 1, "total": 1},
            "response": members,
        },
    )


def _tail(batch, run, at, *, seasons="2026", people=False):
    database, archive, release, client = batch
    client.clock[0] = at
    report = collect_batch(
        database,
        archive,
        plan("2", seasons, "statistics", at),
        release=release,
        run_id=run,
        now=at,
        daily=True,
        phase="tail",
        tail_budget=TailBudget(at, lambda: False),
        client_factory=client,
        fixture_batch_charge=1,
        include_people=people,
    )
    assert not report.get("archive_failed"), report
    return report


def _receipt(archive, number=104, season=2026):
    cursor = load_cursor(archive / CURSOR_FILE)
    row = unit("statistics", 2, season, number, league="欧冠")
    return cursor["records"][row["key"]], is_error_review(row, cursor)


def test_real_batch_keeps_proof_skips_week_and_recovers_successfully(batch):
    database, archive, release, _ = batch
    fixture = _fixture(database, 104, 2026)
    export_feeds(database, archive, NOW.date(), "t167-retry-seed")
    for offset in range(3):
        at = NOW + timedelta(hours=offset)
        with responses.RequestsMock() as http:
            _register(http, fixture, rejected=True)
            report = _tail(batch, f"rejected-{offset}", at)
            assert report["requests"] == len(http.calls) == 1
        receipt, held = _receipt(archive)
        assert receipt["response_errors"] == offset + 1
        assert held == (offset == 2)
    assert report["stats_progress"]["current"]["review_pending"] == 1
    assert report["stats_progress"]["current"]["pending"] == 0
    entry, _ = _receipt(archive)
    assert entry["reason"] == REJECTED
    asset, member = entry["raw_location"].removeprefix("release:").split("#")
    assert member.endswith("?fixture=104/statistics")
    with ZipFile(release.root / asset) as archive_zip:
        raw = json.loads(archive_zip.read(member.partition("?fixture=")[0]))
    assert raw["parameters"] == {"ids": "104"}

    last_attempt = NOW + timedelta(hours=2)
    with responses.RequestsMock() as http:
        report = _tail(batch, "still-held", last_attempt + timedelta(days=7, seconds=-1))
        assert report["requests"] == len(http.calls) == 0
    assert _receipt(archive)[0] == entry

    with responses.RequestsMock() as http:
        _register(http, fixture, rejected=True)
        report = _tail(batch, "weekly-rejected", last_attempt + timedelta(days=7))
        assert report["requests"] == len(http.calls) == 1
    assert _receipt(archive)[0]["response_errors"] == 4

    with responses.RequestsMock() as http:
        _register(http, fixture)
        report = _tail(batch, "weekly-fixed", last_attempt + timedelta(days=14))
        assert report["requests"] == len(http.calls) == 1
    assert report["inserted"] > 0
    recovered, held = _receipt(archive)
    assert recovered["outcome"] == "ok" and not held
    assert not report["stats_progress"]["current"].get("review_pending")


@pytest.mark.parametrize("failure", ["connection", "503", "429", "body_quota"])
def test_transport_and_quota_errors_do_not_use_the_three_response_attempts(batch, failure):
    database, archive, _, _ = batch
    fixture = _fixture(database, 104, 2026)
    export_feeds(database, archive, NOW.date(), "t167-transport-seed")
    with responses.RequestsMock() as http:
        _register(http, fixture, rejected=True)
        assert _tail(batch, "before-transport", NOW)["requests"] == 1
    before, held = _receipt(archive)
    assert not held and before["response_errors"] == 1
    options = {
        "connection": {"transport": ConnectionError("offline disconnect")},
        "503": {"status": 503},
        "429": {"status": 429},
        "body_quota": {"errors": {"requests": "offline quota"}},
    }
    with responses.RequestsMock() as http:
        _register(http, fixture, **options[failure])
        report = _tail(batch, "transport", NOW + timedelta(hours=1))
        # Only a dropped connection is asked once more; an answered refusal is not.
        assert report["requests"] == (2 if failure == "connection" else 1)
    entry, held = _receipt(archive)
    assert not held and entry["attempts"] == 2 and entry["response_errors"] == 1
    assert (entry["raw_location"], entry["reason"]) == (before["raw_location"], before["reason"])


def test_legacy_held_current_does_not_block_people_or_2025_before_2024(batch, monkeypatch):
    database, archive, _, _ = batch
    _fixture(database, 104, 2026)
    newer = _fixture(database, 105, 2025)
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            older = [
                deepcopy(session.get(ApifFixtureIndex, id).evidence["fixture"])
                for id in ("103", "102")
            ]
    finally:
        engine.dispose()
    path = database.parent / CURSOR_FILE
    cursor = load_cursor(path)
    current = unit("statistics", 2, 2026, 104, league="欧冠")
    record(cursor, current, "error", NOW - timedelta(hours=1), requested=True, received=True)
    cursor["records"][current["key"]].update(
        attempts=3,
        reason=REJECTED,
        raw_sha256="f" * 64,
        raw_location="release:stats-raw-202611/stats-raw-old.zip#raw.json?fixture=104/statistics",
    )
    cursor["records"][current["key"]].pop("response_errors", None)
    save_cursor(path, cursor)
    export_feeds(database, archive, NOW.date(), "t167-legacy")
    monkeypatch.setattr(
        stats_people_queue, "people_teams", lambda *_: ([TeamScope(47, False, NOW, True)], {})
    )
    with responses.RequestsMock() as http:
        register_people(http, (47,))
        _register(http, newer, *older)
        result = _tail(batch, "advance-history", NOW, seasons="2024-2026", people=True)
        assert calls(http) == [
            ("coachs", {"team": ["47"]}),
            ("transfers", {"team": ["47"]}),
            ("players/squads", {"team": ["47"]}),
            ("fixtures", {"ids": ["105-103-102"]}),
        ]
    assert result["requests"] == 4 and result["people"]["empty"] == 3
    assert result["stats_progress"]["current"]["review_pending"] == 1
    assert result["stats_progress"]["history"]["pending"] == 0
    assert _receipt(archive)[0]["response_errors"] == 3
    snapshot = archive_info(archive)
    assert snapshot["collection"]["stats_tail"]["stats_progress"] == result["stats_progress"]
    coverage = json.loads((archive / "state/stats_coverage.json").read_bytes())
    assert coverage["fixture_progress"]["current"]["review_pending"] == 1
