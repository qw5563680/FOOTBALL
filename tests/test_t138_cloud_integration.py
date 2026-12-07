"""Exercise the shared quota receipt through offline hosted collection phases."""

import json
from datetime import timedelta

import pytest
import requests
import responses

import test_cloud_apis
from test_cloud_apis import environment as environment
from test_cloud_apis import mock_apis, run_apis
from test_stats_batch import NOW, response, run
from test_stats_batch import batch as batch
from test_stats_client import client as stats_client
from test_t128_apif_quota import apif_calls
from test_t138_quota_recheck import AT, INCIDENT, LIMIT, REMAINING, _status_bytes
from zucai import cloud_apis
from zucai.cloud_feeds import archive_info, digest
from zucai.sources.api_common import LocalValidationError
from zucai.sources.api_football import API
from zucai.stats_client import LineupWindowMissed
from zucai.stats_cursor import load_cursor

QUOTA = "state/api_football_quota.json"


@pytest.fixture
def incident(environment, monkeypatch):
    monkeypatch.setattr(test_cloud_apis, "CLOCK", AT)
    monkeypatch.setattr(cloud_apis, "fd_due", lambda *args: False)
    path = environment / QUOTA
    path.write_bytes((INCIDENT / "incident-quota.json").read_bytes())
    manifest_path = environment / "feed_manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["files"][QUOTA] = digest(path)
    manifest_path.write_text(json.dumps(manifest))
    return environment


@pytest.mark.parametrize("recovered", [True, False])
def test_hosted_0840_replay_rechecks_before_collection(incident, tmp_path, monkeypatch, recovered):
    limit, current = (7500, 611) if recovered else (100, 100)
    run_id = "replay-restored" if recovered else "replay-confirmed"
    with responses.RequestsMock() as api:
        mock_apis(api, apif_days=3 if recovered else 0, paid=True)
        api.get(
            API + "/status",
            body=_status_bytes(limit, current),
            headers={LIMIT: str(limit), REMAINING: str(limit - current)},
        )
        run_apis(tmp_path, monkeypatch, incident, run_id)
        assert apif_calls(api) == ["/status"] + (
            ["/fixtures?date=2026-12-03", "/fixtures?date=2026-12-02", "/fixtures?date=2026-12-01"]
            if recovered
            else []
        )
    quota = json.loads((incident / QUOTA).read_bytes())
    state = quota["quota_drop_recheck"]
    assert (quota["used"], quota["limit_day"], state["active"]) == (
        614 if recovered else 611,
        limit,
        not recovered,
    )
    (event,) = state["events"]
    assert event["run_id"] == run_id
    report = archive_info(incident)["collection"]["apif"]
    assert report["status_requests"] == 1
    assert report["requests"] == (3 if recovered else 0)
    assert report["status"] == ("complete" if recovered else "partial")
    assert ("quota_blocked" in report) is not recovered


def test_stats_shares_the_hosted_attempt_and_preserves_request_cap(
    batch, incident, tmp_path, monkeypatch
):
    shared_run = "failed-then-stats"
    with responses.RequestsMock() as api:
        mock_apis(api, apif_days=0)
        api.get(API + "/status", body=requests.ConnectionError("offline status failure"))
        run_apis(tmp_path, monkeypatch, incident, shared_run)
        assert apif_calls(api) == ["/status"]
    hosted = archive_info(incident)["collection"]["apif"]
    assert hosted["status_requests"] == 1 and hosted["requests"] == 0
    assert hosted["reason_codes"] == ["QUOTA_RECHECK_FAILED"]
    assert "offline status failure" not in str(hosted)

    database, *_ = batch
    path = database.parent / QUOTA
    path.write_bytes((incident / QUOTA).read_bytes())
    with responses.RequestsMock() as api:
        blocked = run(batch, shared_run, now=AT, daily=True)
        assert not api.calls
    assert blocked["requests"] == 0
    assert blocked["daily_statistics"]["reason_codes"] == ["QUOTA_RECHECK_FAILED"]

    with responses.RequestsMock() as api:
        api.get(API + "/status", body=_status_bytes(), headers={LIMIT: "7500", REMAINING: "6888"})
        capped = run(batch, "next-batch", now=AT, daily=True, max_requests=1)
        assert apif_calls(api) == ["/status"]
    assert capped["requests"] == 1
    assert capped["daily_statistics"]["reason_codes"] == ["REQUEST_LIMIT_REACHED"]
    cursor = load_cursor(database.parent / "state/stats_backfill_cursor.json")
    assert cursor["records"]
    assert {row["attempts"] for row in cursor["records"].values()} == {0}
    state = json.loads(path.read_bytes())["quota_drop_recheck"]
    assert not state["active"]
    assert [event["run_id"] for event in state["events"]] == [shared_run, "next-batch"]


def test_failed_status_during_stats_preserves_received_fixture(batch):
    database, *_ = batch
    path = database.parent / QUOTA
    quota = json.loads((INCIDENT / "preincident-quota.json").read_bytes())
    quota.update(
        date_utc=NOW.date().isoformat(), observed_utc=NOW.isoformat(), used=610, remaining=6890
    )
    path.write_text(json.dumps(quota))
    with responses.RequestsMock() as api:
        api.get(
            API + "/fixtures/statistics?fixture=102",
            json=response(102),
            headers={LIMIT: "100", REMAINING: "99"},
        )
        api.get(API + "/status", status=429, body=(INCIDENT / "incident-status.json").read_bytes())
        report = run(batch, "stats-drop")
        assert apif_calls(api) == ["/fixtures/statistics?fixture=102", "/status"]
    assert report["requests"] == 2
    assert report["reason_codes"] == ["QUOTA_RECHECK_FAILED"]
    cursor = load_cursor(database.parent / "state/stats_backfill_cursor.json")
    received = [row for row in cursor["records"].values() if row["received"]]
    assert [(row["outcome"], row["attempts"]) for row in received] == [("ok", 1)]
    assert report["inserted"] > 0


def test_quota_status_paces_independently_of_the_lineup_deadline(tmp_path, monkeypatch):
    source, clock, _ = stats_client(tmp_path, monkeypatch)
    source.quota_run_id = "lineup-review"
    quota = json.loads((INCIDENT / "incident-quota.json").read_bytes())
    quota.update(date_utc=clock.now().date().isoformat(), observed_utc=clock.now().isoformat())
    source.quota.path.write_text(json.dumps(quota))
    source.limiter.next_minute = clock.now() + timedelta(seconds=50)
    kickoff = clock.now() + timedelta(minutes=30, seconds=30)
    with responses.RequestsMock() as api:
        api.get(API + "/status", body=_status_bytes(), headers={LIMIT: "7500", REMAINING: "6888"})
        with pytest.raises(LineupWindowMissed):
            source.fetch(
                "lineups",
                league_id=39,
                season=2024,
                fixture_id="102",
                kickoff_utc=kickoff.isoformat(),
            )
        assert apif_calls(api) == ["/status"]
    assert clock.sleeps == [50, 1]
    assert source.request_count == source.drop_status_requests == 1


def test_explicit_status_keeps_transport_observation(tmp_path, monkeypatch):
    source, _, _ = stats_client(tmp_path, monkeypatch)
    with responses.RequestsMock() as http:
        http.get(API + "/status", status=429, body="<html>rate limited</html>")
        with pytest.raises(LocalValidationError, match="未能安全归档"):
            source.status()
        assert apif_calls(http) == ["/status"]
    assert source.last_http == 429
    assert source.stopped == "HTTP 429，立即停止本批"
    assert source.pages == []
    assert source.request_count == 1 and source.drop_status_requests == 0
