"""Offline replay of the December quota incident and same-day recovery."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import requests
import responses

from zucai.sources.api_common import LocalValidationError
from zucai.sources.api_football import API, ApiFootball
from zucai.sources.apif_quota import QuotaExceeded
from zucai.sources.base import RawStore

FIXTURES = Path(__file__).parents[1] / "data/fixtures"
INCIDENT = FIXTURES / "t138"
AT = datetime(2026, 12, 3, 8, 40, tzinfo=UTC)
LIMIT = "x-ratelimit-requests-limit"
REMAINING = "x-ratelimit-requests-remaining"


def _status_bytes(limit=7500, current=611):
    doc = json.loads((FIXTURES / "t128/apif-status-expiry.redacted.json").read_bytes())
    doc["response"]["requests"] = {"limit_day": limit, "current": current}
    doc["response"]["subscription"].update(
        plan="Pro" if limit == 7500 else "Free", end="2027-01-03T06:51:14+00:00"
    )
    return json.dumps(doc).encode()


def _fixture(api, day="2026-12-03", *, limit=7500, remaining=6888):
    api.get(
        f"{API}/fixtures?date={day}",
        json={
            "get": "fixtures",
            "parameters": {"date": day},
            "errors": [],
            "results": 0,
            "paging": {"current": 1, "total": 1},
            "response": [],
        },
        headers={LIMIT: str(limit), REMAINING: str(remaining)},
    )


def _client(root, run_id, now=AT, *, reserve=10):
    source = ApiFootball(
        store=RawStore(root / "raw"),
        quota_path=root / "quota.json",
        min_interval=0,
        reserve=reserve,
    )
    source.quota_run_id = run_id
    source.quota.now = lambda: now
    return source


def test_original_trigger_rechecks_immediately_and_recovers(tmp_path, monkeypatch):
    monkeypatch.setenv("API_FOOTBALL_KEY", "offline-t138-key")
    path = tmp_path / "quota.json"
    path.write_bytes((INCIDENT / "preincident-quota.json").read_bytes())
    client = _client(tmp_path, "trigger")
    raw = (INCIDENT / "incident-status.json").read_bytes()
    headers = json.loads((INCIDENT / "incident-status.meta.json").read_bytes())["quota_headers"]
    recovered = _status_bytes()
    with responses.RequestsMock(assert_all_requests_are_fired=False) as api:
        api.get(f"{API}/status", body=raw, headers=headers)
        api.get(f"{API}/status", body=recovered, headers={LIMIT: "7500", REMAINING: "6889"})
        with pytest.raises(LocalValidationError, match="API 错误"):
            client.status()
        assert [call.request.url for call in api.calls] == [f"{API}/status"] * 2
        _fixture(api)
        client.fetch_raw(date="2026-12-03")
    quota = json.loads(path.read_bytes())
    assert (quota["limit_day"], quota["current"], quota["used"]) == (7500, 611, 612)
    (event,) = quota["quota_drop_recheck"]["events"]
    assert event["outcome"] == "restored"
    assert (event["previous_limit_day"], event["header_limit_day"], event["header_remaining"]) == (
        7500,
        100,
        99,
    )
    assert event["local_used"] == 610 and event["run_id"] == "trigger"
    assert event["plan"] == "Pro" and event["limit_day"] == 7500 and event["current"] == 611
    assert event["header_sha256"] == hashlib.sha256(raw).hexdigest()
    assert event["status_sha256"] == hashlib.sha256(recovered).hexdigest()
    assert client.drop_status_requests == 1
    assert len(client.pages) == 1 and "fixtures_" in client.pages[0].name


@pytest.mark.parametrize("limit,allowed", [(7500, True), (100, False)])
def test_0840_quota_snapshot_replay(tmp_path, monkeypatch, limit, allowed):
    monkeypatch.setenv("API_FOOTBALL_KEY", "offline-t138-key")
    path = tmp_path / "quota.json"
    path.write_bytes((INCIDENT / "incident-quota.json").read_bytes())
    client = _client(tmp_path, "first")
    current = 611 if allowed else 100
    with responses.RequestsMock(assert_all_requests_are_fired=False) as api:
        api.get(
            f"{API}/status",
            body=_status_bytes(limit, current),
            headers={LIMIT: str(limit), REMAINING: str(limit - current)},
        )
        if allowed:
            _fixture(api)
            client.fetch_raw(date="2026-12-03")
        else:
            with pytest.raises(QuotaExceeded):
                client.fetch_raw(date="2026-12-03")
            with pytest.raises(QuotaExceeded):
                _client(tmp_path, "first").fetch_raw(date="2026-12-03")
        assert [call.request.url for call in api.calls] == [
            f"{API}/status",
            *([f"{API}/fixtures?date=2026-12-03"] if allowed else []),
        ]
    state = json.loads(path.read_bytes())["quota_drop_recheck"]
    assert state["active"] is not allowed
    (event,) = state["events"]
    assert event["outcome"] == ("restored" if allowed else "confirmed_drop")
    assert event["previous_limit_day"] is None and event["header_sha256"] is None


def test_eight_checks_per_day_and_one_per_run(tmp_path, monkeypatch):
    monkeypatch.setenv("API_FOOTBALL_KEY", "offline-t138-key")
    path = tmp_path / "quota.json"
    path.write_bytes((INCIDENT / "incident-quota.json").read_bytes())
    with responses.RequestsMock(assert_all_requests_are_fired=False) as api:
        api.get(
            f"{API}/status", body=_status_bytes(100, 100), headers={LIMIT: "100", REMAINING: "0"}
        )
        for batch in (*[f"run-{index}" for index in range(9)], "run-0"):
            with pytest.raises(QuotaExceeded):
                _client(tmp_path, batch).fetch_raw(date="2026-12-03")
        assert len(api.calls) == 8
        assert all(call.request.url == f"{API}/status" for call in api.calls)
        after = _client(tmp_path, "next-day", AT + timedelta(days=1))
        _fixture(api, "2026-12-04")
        after.fetch_raw(date="2026-12-04")
        assert len(api.calls) == 9
    state = json.loads(path.read_bytes())
    assert state["date_utc"] == "2026-12-04" and state["used"] == 1
    assert "quota_drop_recheck" not in state


@pytest.mark.parametrize("failure", ["network", "structure"])
def test_recheck_failure_has_distinct_reason_and_safe_evidence(tmp_path, monkeypatch, failure):
    monkeypatch.setenv("API_FOOTBALL_KEY", "offline-t138-key")
    path = tmp_path / "quota.json"
    path.write_bytes((INCIDENT / "incident-quota.json").read_bytes())
    invalid = (INCIDENT / "incident-status.json").read_bytes()
    raw = requests.ConnectionError("must not be recorded") if failure == "network" else invalid
    with responses.RequestsMock(assert_all_requests_are_fired=False) as api:
        api.get(f"{API}/status", body=raw)
        with pytest.raises(QuotaExceeded, match="配额复核失败"):
            _client(tmp_path, "run-1").fetch_raw(date="2026-12-03")
        assert len(api.calls) == 1
    (event,) = json.loads(path.read_bytes())["quota_drop_recheck"]["events"]
    assert event["outcome"] == "status_failed"
    assert event["failure_reason"] == (
        "STATUS_REQUEST_FAILED" if failure == "network" else "STATUS_INVALID"
    )
    assert event["status_sha256"] == (
        None if failure == "network" else hashlib.sha256(invalid).hexdigest()
    )
    assert "must not be recorded" not in path.read_text()


@pytest.mark.parametrize("unsafe", [False, True])
def test_error_response_still_checks_dropped_limit(tmp_path, monkeypatch, unsafe):
    monkeypatch.setenv("API_FOOTBALL_KEY", "offline-t138-key")
    path = tmp_path / "quota.json"
    path.write_bytes((INCIDENT / "preincident-quota.json").read_bytes())
    url = f"{API}/fixtures?date=2026-12-03"
    raw = b"<html>unavailable</html>" if unsafe else b'{"errors": []}'
    with responses.RequestsMock() as api:
        api.get(url, status=503, body=raw, headers={LIMIT: "100", REMAINING: "99"})
        api.get(f"{API}/status", body=_status_bytes())
        with pytest.raises(LocalValidationError, match="安全归档" if unsafe else "HTTP 503"):
            _client(tmp_path, "auto").fetch_raw(date="2026-12-03")
        assert [call.request.url for call in api.calls] == [url, f"{API}/status"]
    (event,) = json.loads(path.read_bytes())["quota_drop_recheck"]["events"]
    assert event["outcome"] == "restored"
    assert event["header_sha256"] == (None if unsafe else hashlib.sha256(raw).hexdigest())


@pytest.mark.parametrize("run_id,daily_cap", [(None, None), ("auto", "610")])
def test_no_extra_request_outside_batch_or_at_local_cap(tmp_path, monkeypatch, run_id, daily_cap):
    monkeypatch.setenv("API_FOOTBALL_KEY", "offline-t138-key")
    if daily_cap is not None:
        monkeypatch.setenv("ZUCAI_APIF_DAILY_CAP", daily_cap)
    path = tmp_path / "quota.json"
    path.write_bytes((INCIDENT / "preincident-quota.json").read_bytes())
    with responses.RequestsMock() as api:
        _fixture(api, limit=100, remaining=99)
        client = _client(tmp_path, run_id)
        client.fetch_raw(date="2026-12-03")
        with pytest.raises(QuotaExceeded, match="接口额度下降"):
            client.fetch_raw(date="2026-12-03")
        assert len(api.calls) == 1
    quota = json.loads(path.read_bytes())
    assert quota["used"] == 610
    assert quota["quota_drop_recheck"]["events"] == []


def test_normal_exhaustion_keeps_main_request_order_and_quota_bytes(tmp_path, monkeypatch):
    monkeypatch.setenv("API_FOOTBALL_KEY", "offline-t138-key")
    monkeypatch.delenv("ZUCAI_APIF_DAILY_CAP", raising=False)
    path = tmp_path / "quota.json"
    quota = json.loads((INCIDENT / "preincident-quota.json").read_bytes())
    quota.update(used=7499, remaining=1)
    path.write_text(json.dumps(quota))
    client = _client(tmp_path, "ordinary-batch", reserve=0)
    with responses.RequestsMock() as api:
        _fixture(api, remaining=0)
        api.get(
            f"{API}/status", body=_status_bytes(7500, 7500), headers={LIMIT: "7500", REMAINING: "0"}
        )
        client.fetch_raw(date="2026-12-03")
        with pytest.raises(QuotaExceeded):
            client.fetch_raw(date="2026-12-03")
        # SHA-256 of these same checkpoints on the parent code, including the T128 status attempt.
        assert hashlib.sha256(path.read_bytes()).hexdigest() == (
            "eed8c0e6ccb1e0d4ff23598154dbadad0d689f1e6c3a5dde2cb0532a5d5478b8"
        )
        client.status(recovery=True)
        with pytest.raises(QuotaExceeded):
            client.fetch_raw(date="2026-12-03")
        assert hashlib.sha256(path.read_bytes()).hexdigest() == (
            "fb31e9c260c64f2c463a0f391ec96f53e60a6fef4d897d86080de19a8053fa37"
        )
        assert [call.request.url for call in api.calls] == [
            f"{API}/fixtures?date=2026-12-03",
            f"{API}/status",
        ]
