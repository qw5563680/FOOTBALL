"""Registered technical scopes with the pinned league catalogue and offline responses."""

from datetime import datetime, timedelta

import pytest
import responses

from test_stats_client import FIX, client
from zucai.stats_client import StatsStopped
from zucai.stats_scope import catalogue_season, catalogue_supports, unsupported_reason


@pytest.mark.parametrize("endpoint", ["statistics", "events", "lineups", "players"])
def test_registered_2_bundesliga_can_request_every_supported_detail(
    tmp_path, monkeypatch, endpoint
):
    source, _, _ = client(tmp_path, monkeypatch)
    with responses.RequestsMock() as http:
        http.get(
            f"https://v3.football.api-sports.io/fixtures/{endpoint}?fixture=102",
            body=(FIX / "t30/statistics.json").read_bytes(),
        )
        path = source.fetch(endpoint, league_id=79, season=2025, fixture_id="102")
        assert path.is_file() and len(http.calls) == 1
    assert source.request_count == 1


def test_catalogue_false_candidate_and_unknown_routes_do_not_request(tmp_path, monkeypatch):
    source, _, _ = client(tmp_path, monkeypatch)
    with responses.RequestsMock() as http:
        with pytest.raises(ValueError, match="目录标注不提供"):
            source.fetch("statistics", league_id=102, season=2025, fixture_id="102")
        for league_id in (916, 999999):
            with pytest.raises(ValueError, match="技术请求联赛季超出允许范围"):
                source.fetch("statistics", league_id=league_id, season=2025, fixture_id="102")
        assert len(http.calls) == source.request_count == 0


def test_new_injury_scope_and_legacy_detail_request(tmp_path, monkeypatch):
    source, _, _ = client(tmp_path, monkeypatch)
    raw = (FIX / "t30/statistics.json").read_bytes()
    with responses.RequestsMock() as http:
        http.get("https://v3.football.api-sports.io/injuries?league=79&season=2025", body=raw)
        http.get("https://v3.football.api-sports.io/fixtures/statistics?fixture=102", body=raw)
        source.fetch("injuries", league_id=79, season=2025)
        # T30's established technical route remains available despite the historical catalogue flag.
        source.fetch("statistics", league_id=244, season=2024, fixture_id="102")
        with pytest.raises(ValueError, match="目录标注不提供"):
            source.fetch("injuries", league_id=98, season=2024)
        assert len(http.calls) == source.request_count == 2


def test_catalogue_keeps_season_ranges_and_t30_rules_separate():
    assert catalogue_season(79, datetime.fromisoformat("2026-02-18T12:30:00Z")) == 2025
    assert catalogue_season(79, datetime.fromisoformat("2026-06-18T12:30:00Z")) is None
    assert catalogue_season(102, datetime.fromisoformat("2025-08-20T12:30:00Z")) == 2025
    assert catalogue_supports(102, 2025, "statistics") is False
    assert catalogue_supports(3, 2025, "players") is True
    assert "T30" in unsupported_reason(3, 2025, "players", round_name="Qualifying Round")
    assert unsupported_reason(3, 2025, "players", round_name="League Stage") is None


@pytest.mark.parametrize("league_id", [94, 98, 169, 292, 848])
def test_absence_pages_follow_the_catalogue_season_by_season(league_id):
    # T30 only asked 2022, 2024 and 2026; the provider's own list has 2025.
    asked = {year: unsupported_reason(league_id, year, "injuries") for year in range(2022, 2027)}
    assert asked == dict.fromkeys(range(2022, 2027), "目录标注不提供") | {2025: None}


def test_tail_preflight_rechecks_after_pacing_without_charging(tmp_path, monkeypatch):
    source, clock, runtime = client(tmp_path, monkeypatch)
    cutoff = clock.now() + timedelta(seconds=20)

    def stop_at_cutoff(now):
        if now >= cutoff:
            raise StatsStopped("补采截止")

    source.batch_preflight = stop_at_cutoff
    with responses.RequestsMock() as http:
        http.get(
            "https://v3.football.api-sports.io/fixtures/statistics?fixture=102",
            body=(FIX / "t30/statistics.json").read_bytes(),
            headers=runtime["headers"],
        )
        source.fetch("statistics", league_id=79, season=2025, fixture_id="102")
        with pytest.raises(StatsStopped, match="补采截止"):
            source.fetch("statistics", league_id=79, season=2025, fixture_id="102")
        assert len(http.calls) == source.request_count == 1
        assert source.limiter.preflight is None
    assert clock.sleeps == [50.0]
