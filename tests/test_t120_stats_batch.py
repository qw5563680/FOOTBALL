"""Offline request-order and commit-boundary regressions for the daily technical batch."""

import csv
import json
from copy import deepcopy
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
import responses

from test_stats_batch import FIX, NOW, register, table
from test_stats_batch import batch as batch
from zucai.cloud_feeds import archive_info, export_feeds
from zucai.db import get_engine, session_scope
from zucai.models import ApifFixtureIndex, Match, Result
from zucai.sources.api_football import API
from zucai.sources.sporttery import BEIJING
from zucai.stats_batch import collect_batch
from zucai.stats_schedule import match_units, plan

INJURY_LEAGUES = (39, 61)
SELECTION = plan("2,39,61", "2024,2026", "statistics,injuries", NOW)
TODAY = NOW + timedelta(hours=9)
CAP = 5


@pytest.fixture(autouse=True)
def legacy_injury_catalogue(monkeypatch):
    """The T120 fixture only has injury responses for its original two leagues."""
    from zucai import stats_scope

    monkeypatch.setattr(stats_scope, "ALWAYS_ASK_INJURIES", INJURY_LEAGUES)
    supports = stats_scope.catalogue_supports

    def legacy_supports(league_id, season, endpoint):
        if endpoint == "injuries" and league_id not in INJURY_LEAGUES:
            return None
        return supports(league_id, season, endpoint)

    monkeypatch.setattr(stats_scope, "catalogue_supports", legacy_supports)


@pytest.fixture
def backlog(batch):
    database, archive, _, _ = batch
    engine = get_engine(database)
    with session_scope(engine) as session:
        original = session.get(ApifFixtureIndex, "103")
        template = {
            column.key: getattr(original, column.key)
            for column in ApifFixtureIndex.__table__.columns
        }
        for bucket in range(98):
            key = str(200 + bucket)
            kickoff = datetime.fromisoformat(original.kickoff_utc) + timedelta(days=bucket + 1)
            match = Match(
                match_id=f"jc:{key}",
                source="jc",
                league=original.league,
                home_team_id=original.home_team_id,
                away_team_id=original.away_team_id,
                kickoff_utc=kickoff.isoformat(),
                status="finished",
            )
            session.add(match)
            session.flush()
            session.add(
                Result(
                    match_id=match.match_id,
                    home_goals=1,
                    away_goals=0,
                    available_utc=(kickoff + timedelta(hours=3)).isoformat(),
                    available_source="synthetic",
                )
            )
            evidence = deepcopy(original.evidence)
            evidence["fixture"]["fixture"].update(id=int(key), date=kickoff.isoformat())
            session.add(
                ApifFixtureIndex(
                    **{
                        **template,
                        "provider_fixture_id": key,
                        "match_id": match.match_id,
                        "kickoff_utc": kickoff.isoformat(),
                        "evidence": evidence,
                    }
                )
            )
    engine.dispose()
    export_feeds(database, archive, NOW.date(), "t120-100-fixtures")
    queued = list(match_units(database, SELECTION, TODAY, daily=True))
    assert len(queued) == 100
    return batch, [item["fixture_id"] for item, _ in queued]


def _register_injuries(http, *, empty=False, season=2026):
    for league in INJURY_LEAGUES:
        data = json.loads((FIX / "t38/injuries.json").read_bytes())
        data["parameters"] = {"league": str(league), "season": str(season)}
        if empty:
            data.update(results=0, response=[])
        for row in data["response"]:
            row["league"] = {"id": league, "season": season}
            row["fixture"]["id"] = 100 + league
            if season == 2026:
                row["fixture"]["date"] = json.loads((FIX / "t38/archive.json").read_bytes())[
                    "match"
                ]["kickoff_utc"]
        http.get(f"{API}/injuries?league={league}&season={season}", json=data)


def _run(batch, run_id, *, now=TODAY, daily=True, cap=CAP, selection=SELECTION):
    database, archive, release, client = batch
    client.clock[0] = now
    return collect_batch(
        database,
        archive,
        selection,
        release=release,
        run_id=run_id,
        now=now,
        daily=daily,
        client_factory=client,
        max_requests=cap,
    )


def _calls(http):
    calls = []
    for call in http.calls:
        url = urlsplit(call.request.url)
        query = parse_qs(url.query)
        calls.append((url.path.rsplit("/", 1)[1], (query.get("league") or query["fixture"])[0]))
    return calls


def test_daily_injuries_precede_100_stats_units_share_cap_and_use_beijing_cursor(backlog):
    batch, ordered = backlog
    database, archive, _, _ = batch
    with responses.RequestsMock(assert_all_requests_are_fired=False) as http:
        _register_injuries(http)
        for key in ordered[:CAP]:
            register(http, key)
        first = _run(batch, "t120-first")
        assert _calls(http) == [
            ("injuries", "39"),
            ("injuries", "61"),
            *(("statistics", key) for key in ordered[:3]),
        ]
    assert len(table(database, "match_injuries")) == 8
    with (database.parent / "state/audit/injuries_ingest_audit.csv").open(
        encoding="utf-8", newline=""
    ) as stream:
        assert sum(row["outcome"] == "ingested" for row in csv.DictReader(stream)) == 2
    assert first["requests"] == CAP
    assert first["daily_injuries"] == {
        "date_beijing": TODAY.astimezone(BEIJING).date().isoformat(),
        "run_id": "t120-first",
        "observed_utc": TODAY.isoformat(),
        "planned": 2,
        "ingested": 2,
        "requests": 2,
        "reason_codes": [],
    }
    assert first["daily_statistics"] == {
        "run_id": "t120-first",
        "observed_utc": TODAY.isoformat(),
        "requests": 3,
        "reason_codes": ["REQUEST_LIMIT_REACHED"],
    }
    assert archive_info(archive)["collection"]["stats"]["daily_injuries"] == first["daily_injuries"]
    next_utc_day = TODAY + timedelta(hours=6)
    assert TODAY.date() != next_utc_day.date()
    assert TODAY.astimezone(BEIJING).date() == next_utc_day.astimezone(BEIJING).date()
    with responses.RequestsMock() as http:
        for key in ordered[3:8]:
            register(http, key)
        second = _run(batch, "t120-repeat", now=next_utc_day)
        assert _calls(http) == [("statistics", key) for key in ordered[3:8]]
    assert second["requests"] == CAP
    assert second["daily_injuries"]["ingested"] == 2
    assert second["daily_injuries"]["requests"] == 0
    assert len(table(database, "match_injuries")) == 8


def test_backfill_keeps_match_statistics_before_injuries(batch):
    with responses.RequestsMock() as http:
        _register_injuries(http, season=2024)
        for key in ("102", "103"):
            register(http, key)
        result = _run(
            batch,
            "t120-backfill",
            daily=False,
            selection=plan("2,39,61", "2024", "injuries,statistics", TODAY),
        )
        assert _calls(http) == [
            ("statistics", "102"),
            ("statistics", "103"),
            ("injuries", "39"),
            ("injuries", "61"),
        ]
    assert result["requests"] == 4
    assert "daily_injuries" not in result
    assert "daily_statistics" not in result


def test_entire_batch_cap_can_be_used_by_injuries_and_explains_untouched_statistics(batch):
    with responses.RequestsMock(assert_all_requests_are_fired=False) as http:
        _register_injuries(http, empty=True)
        result = _run(batch, "t120-injury-cap", cap=1)
        assert _calls(http) == [("injuries", "39")]
    assert result["requests"] == 1
    assert result["daily_injuries"]["planned"] == 2
    assert result["daily_injuries"]["ingested"] == 1
    assert "REQUEST_LIMIT_REACHED" in result["daily_injuries"]["reason_codes"]
    assert result["daily_statistics"]["requests"] == 0
    assert result["daily_statistics"]["reason_codes"] == ["REQUEST_LIMIT_REACHED"]


def test_archive_failure_reports_only_durable_injury_pages(batch):
    database, archive, release, _ = batch
    release.fail = "stats-raw"
    before = database.read_bytes()
    with responses.RequestsMock() as http:
        _register_injuries(http)
        result = _run(
            batch, "t120-archive-failed", selection=plan("39,61", "2026", "injuries", TODAY)
        )
        assert _calls(http) == [("injuries", "39"), ("injuries", "61")]
    assert result["archive_failed"]
    assert result["requests"] == 2
    assert database.read_bytes() == before
    assert archive_info(archive)["collection"]["stats"]["daily_injuries"] == {
        "date_beijing": TODAY.astimezone(BEIJING).date().isoformat(),
        "run_id": "t120-archive-failed",
        "observed_utc": TODAY.isoformat(),
        "planned": 2,
        "ingested": 0,
        "requests": 2,
        "reason_codes": ["ARCHIVE_UPLOAD_FAILED"],
    }


def test_failed_fd_batch_keeps_preceding_apif_summaries(batch, monkeypatch):
    _, archive, _, _ = batch
    with responses.RequestsMock() as http:
        _register_injuries(http)
        for key in ("102", "103"):
            register(http, key)
        first = _run(batch, "t120-before-fd")

    def refresh_failed(*args):
        raise OSError("fixture for failed FD context refresh")

    monkeypatch.setattr("zucai.stats_batch.refresh_context", refresh_failed)
    with responses.RequestsMock() as http:
        fd = _run(
            batch,
            "t120-before-fd-fd",
            selection=plan("E0", "2026", "fd", TODAY),
        )
        assert not http.calls
    assert fd["archive_failed"]
    preserved = archive_info(archive)["collection"]["stats"]
    assert preserved["run_id"] == "t120-before-fd-fd"
    for key in ("daily_injuries", "daily_statistics"):
        assert key not in fd
        assert preserved[key] == first[key]
