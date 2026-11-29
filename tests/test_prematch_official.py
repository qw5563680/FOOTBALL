"""Offline replay tests for API-Football technical evidence."""

import json
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest
from sqlalchemy.orm import Session

from zucai.db import get_engine, init_db
from zucai.models import ApifFixtureIndex, Match, Team
from zucai.prematch.history import History
from zucai.prematch.official import OfficialStatistics
from zucai.sources.apif_stats import instant

FIXTURES = Path(__file__).resolve().parents[1] / "data/fixtures/t75/epl2026"
RAW = FIXTURES / "full.json"
CAPTURED = instant("2026-11-18T18:13:33.619134Z")
AT = CAPTURED + timedelta(seconds=1)
DEADLINE = AT + timedelta(minutes=1)
WANTED = [
    {"key": "corners", "side": "home", "provider": "apif"},
    {"key": "shots", "side": "away", "provider": "apif"},
    {"key": "shots_on_target", "side": "away", "provider": "apif"},
    {"key": "first_half_corners", "side": "home", "provider": "apif"},
    {"key": "shots_on_target", "side": "home", "provider": "fd"},
    {"key": "goals", "side": "match"},
]


@pytest.fixture
def game():
    engine = get_engine(":memory:")
    init_db(engine)
    raw = json.loads((FIXTURES / "fixture.json").read_bytes())
    with Session(engine) as session:
        session.add_all([Team(id=1, name="Arsenal"), Team(id=2, name="Coventry")])
        session.flush()
        match = dict(
            league="英超",
            home_team_id=1,
            away_team_id=2,
            kickoff_utc=raw["fixture"]["date"],
            status="finished",
        )
        session.add_all(
            [
                Match(match_id="jc:historical", source="jc", **match),
                Match(match_id="fd:historical", source="fd", **match),
            ]
        )
        session.flush()
        session.add(
            ApifFixtureIndex(
                provider_fixture_id="1557367",
                match_id="fd:historical",
                **{k: v for k, v in match.items() if k != "status"},
                provider_league_id=39,
                season=2026,
                home_provider_id=42,
                away_provider_id=1346,
                captured_utc="2026-11-18T18:13:31Z",
                raw_sha256="5d27c1adfbd84f1cf51c6c4458ba6f1ffda17caea323b257c78ef1e01bcf1b10",
                raw_location="fixture://t75/epl2026",
                parser_version="t31.1",
                evidence={"fixture": raw},
            )
        )
        session.commit()
        history = History(session)
        yield history, history.matches["jc:historical"]
    engine.dispose()


def collect(collector, game, *, at=AT, live=False, wanted=WANTED):
    history, match = game
    return collector.collect(history, match, wanted, at=at, live=live, deadline=DEADLINE)


def test_archived_api_receipt_exact_identity_and_only_requested_cells(game):
    client = Mock()
    result = collect(OfficialStatistics([RAW], clock=lambda: AT, client=client), game, live=True)
    client.fetch.assert_not_called()
    assert result["status"] == "archive"
    facts = {row["key"]: row for row in result["facts"]}
    assert {key: (row["home"], row["away"]) for key, row in facts.items()} == {
        "corners": (8, None),
        "shots": (None, 4),
        "shots_on_target": (None, 1),
    }
    for fact in facts.values():
        assert fact["period"] == "90" and fact["provider"] == "apif"
        assert fact["captured_utc"] == fact["source_fetched_utc"] == CAPTURED.isoformat()
        assert fact["source_method"] == "apif_api"
        assert fact["raw_location"].endswith("/full.json")
        assert fact["source_sha256"] == (
            "7e84c4ef917d93fb4aa292641410caf2feca1e22b8ca3f07f8a0bb58b180a9c5"
        )
        assert (
            fact["url"] == "https://v3.football.api-sports.io/fixtures/statistics?fixture=1557367"
        )
        assert "published_utc" not in fact


@pytest.mark.parametrize(
    "problem",
    [
        "index_capture",
        "future_ft_witness",
        "raw_capture",
        "missing_index",
        "clock_conflict",
        "provider_team",
        "not_ft",
        "multiple_links",
    ],
)
def test_unverified_identity_or_capture_cannot_supply_facts(game, problem):
    history, _ = game
    index = history.session.get(ApifFixtureIndex, "1557367")
    at = AT
    if problem == "index_capture":
        index.captured_utc = AT + timedelta(seconds=1)
    elif problem == "future_ft_witness":
        index.evidence = dict(
            index.evidence, fixture_captured_utc=(AT + timedelta(seconds=1)).isoformat()
        )
    elif problem == "raw_capture":
        at = CAPTURED - timedelta(milliseconds=1)
    elif problem == "missing_index":
        history.session.delete(index)
    elif problem == "clock_conflict":
        index.kickoff_utc = instant(index.kickoff_utc) + timedelta(minutes=1)
    elif problem == "provider_team":
        index.home_provider_id = 1346 + 1
    elif problem == "multiple_links":
        alternate = {
            column.name: getattr(index, column.name)
            for column in ApifFixtureIndex.__table__.columns
        }
        history.session.add(
            ApifFixtureIndex(
                **(alternate | {"provider_fixture_id": "5555555", "match_id": "jc:historical"})
            )
        )
    else:
        document = json.loads((FIXTURES / "fixture.json").read_bytes())
        document["fixture"]["status"]["short"] = "AET"
        index.evidence = {"fixture": document}
    history.session.flush()
    assert collect(OfficialStatistics([RAW], clock=lambda: AT), game, at=at)["facts"] == []


def test_scheduled_index_can_link_a_later_pre_cutoff_ft_receipt(game):
    history, match = game
    index = history.session.get(ApifFixtureIndex, "1557367")
    index.captured_utc = instant(match["kickoff_utc"]) - timedelta(days=1)
    index.evidence = dict(
        index.evidence, fixture_captured_utc=(CAPTURED - timedelta(seconds=2)).isoformat()
    )
    assert collect(OfficialStatistics([RAW], clock=lambda: AT), game)["status"] == "archive"


def test_sidecar_and_endpoint_are_verified(game, tmp_path):
    tampered = tmp_path / "full.json"
    tampered.write_bytes(RAW.read_bytes() + b" ")
    tampered.with_suffix(".json.meta.json").write_bytes(
        RAW.with_suffix(".json.meta.json").read_bytes()
    )
    collector = OfficialStatistics([tampered, FIXTURES / "half.json"], clock=lambda: AT)
    assert collect(collector, game)["facts"] == []


def test_live_capture_is_reused_once_at_final_cutoff(game):
    client = Mock()
    client.request_count = 0

    def fetch(*args, **kwargs):
        client.request_count += 1
        return RAW

    client.fetch.side_effect = fetch
    collector = OfficialStatistics([], clock=lambda: AT, client=client)
    early = CAPTURED - timedelta(milliseconds=1)
    assert collect(collector, game, live=True, at=early)["status"] == "api"
    assert collect(collector, game, at=early)["facts"] == []
    assert collector.requests == 1
    final = collect(collector, game)
    assert final["status"] == "api" and len(final["facts"]) == 3
    assert collect(collector, game, live=True) == final
    client.fetch.assert_called_once_with(
        "statistics", league_id=39, season=2026, fixture_id="1557367"
    )


def test_no_call_for_wrong_provider_unresolved_fixture_or_past_deadline(game):
    client = Mock()
    collector = OfficialStatistics([], clock=lambda: AT, client=client)
    assert collect(collector, game, live=True, wanted=WANTED[3:])["facts"] == []
    history, match = game
    assert (
        collect(collector, (history, dict(match, match_id="web:fixture")), live=True)["facts"] == []
    )
    collector = OfficialStatistics([], clock=lambda: DEADLINE, client=client)
    assert collect(collector, game, live=True)["facts"] == []
    client.fetch.assert_not_called()


def test_rate_limiter_wakeup_at_kickoff_prevents_http_and_quota_charge(game, tmp_path, monkeypatch):
    from zucai.sources.base import RawStore
    from zucai.stats_client import StatsClient

    time = AT

    def now():
        return time

    def sleep(seconds):
        nonlocal time
        time += timedelta(seconds=seconds)

    monkeypatch.setenv("API_FOOTBALL_KEY", "unit-test")
    client = StatsClient(
        now=now,
        sleep=sleep,
        max_requests=1,
        store=RawStore(tmp_path / "raw"),
        quota_path=tmp_path / "quota.json",
    )
    monkeypatch.setattr(client.quota, "describe", lambda: {"remaining_quota": 1000})
    http = Mock(side_effect=AssertionError("kickoff must stop HTTP"))
    monkeypatch.setattr(client.session, "get", http)
    client.limiter.next_minute = DEADLINE

    collector = OfficialStatistics([], clock=now, client=client)
    assert collect(collector, game, live=True)["facts"] == []
    assert not collector.requests and time == DEADLINE
    http.assert_not_called()


def test_late_return_of_api_does_not_supply_live_packet(game):
    time = AT

    def now():
        return time

    client = Mock()

    def fetch(*args, **kwargs):
        nonlocal time
        time = DEADLINE
        return RAW

    client.fetch.side_effect = fetch
    collector = OfficialStatistics([], clock=now, client=client)
    assert collect(collector, game, live=True)["facts"] == []
