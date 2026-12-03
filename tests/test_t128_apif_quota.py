import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest
import requests
import responses

from test_cloud_apis import CLOCK, FIXTURES, ROOT, mock_apis, run_apis
from test_cloud_apis import environment as environment
from zucai.cloud_feeds import archive_info, digest
from zucai.sources.api_football import API, ApiFootball
from zucai.sources.apif_quota import QuotaExceeded
from zucai.sources.base import RawStore

CASES = json.loads((ROOT / "data/fixtures/t22/quota_cases.json").read_bytes())
LOW_HEADERS = {
    "x-ratelimit-requests-limit": "100",
    "x-ratelimit-requests-remaining": "0",
}


def set_quota(archive, **fields):
    path = archive / "state/api_football_quota.json"
    path.write_text(
        json.dumps(
            {
                "date_utc": CLOCK.date().isoformat(),
                "used": 610,
                "remaining": 0,
                "limit_day": 100,
                "limit_source": "header",
                **fields,
            }
        )
    )
    manifest_path = archive / "feed_manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["files"]["state/api_football_quota.json"] = digest(path)
    manifest_path.write_text(json.dumps(manifest))
    return path


def apif_calls(api):
    return [
        call.request.url.removeprefix(API) for call in api.calls if call.request.url.startswith(API)
    ]


def status_original(work):
    (original,) = (
        path
        for path in (work / "data/raw").rglob("status_*.json")
        if not path.name.endswith(".meta.json")
    )
    return original.read_bytes()


def test_exhausted_daily_quota_recovers_and_resumes_in_the_same_run(
    environment, tmp_path, monkeypatch
):
    path = set_quota(environment)
    raw = json.dumps(CASES["status"]).encode()
    with responses.RequestsMock() as api:
        mock_apis(api, paid=True)
        api.get(API + "/status", body=raw, headers=CASES["paid_headers"])
        work = run_apis(tmp_path, monkeypatch, environment, "recover-quota", slot="late")
        assert apif_calls(api) == [
            "/status",
            "/fixtures?date=2026-11-02",
            "/fixtures?date=2026-11-01",
            "/fixtures?date=2026-10-31",
        ]
    state = json.loads(path.read_bytes())
    assert (state["used"], state["limit_day"], state["plan"], state["remaining"]) == (
        614,
        7500,
        "Pro",
        7496,
    )
    report = archive_info(environment)["collection"]["apif"]
    assert (report["status"], report["status_requests"], report["requests"]) == ("complete", 1, 3)
    assert "quota_blocked" not in report
    assert status_original(work) == raw


@pytest.mark.parametrize("outcome", ["still-exhausted", "network", "api-error", "bad-body"])
def test_failed_or_exhausted_recovery_is_charged_and_not_retried_in_later_runs(
    outcome, environment, tmp_path, monkeypatch
):
    path = set_quota(environment)
    doc = json.loads(json.dumps(CASES["status"]))
    headers = CASES["paid_headers"]
    if outcome == "still-exhausted":
        doc["response"]["requests"] = {"limit_day": 100, "current": 100}
        doc["response"]["subscription"]["plan"] = "Free"
        headers = LOW_HEADERS
    elif outcome == "api-error":
        doc["errors"] = {"access": CASES["errors"]["access"]}
    elif outcome == "bad-body":
        doc["response"]["requests"]["limit_day"] = 100  # Contradicts 7,500 in headers.
    raw = json.dumps(doc).encode()
    with responses.RequestsMock() as api:
        mock_apis(api, apif_days=0)
        api.get(
            API + "/status",
            body=requests.ConnectionError("should not appear") if outcome == "network" else raw,
            headers=headers,
        )
        work = run_apis(tmp_path, monkeypatch, environment, "blocked-first", slot="late")
        assert apif_calls(api) == ["/status"]
    first = archive_info(environment)["collection"]["apif"]
    assert (first["status"], first["status_requests"], first["requests"]) == ("partial", 1, 0)
    assert first["quota_blocked"] == {"used": 611, "limit_day": 100}
    if outcome != "still-exhausted":
        assert first["errors"][0].startswith("status: ")
    if outcome == "network":
        assert "网络请求失败" in first["errors"][0]
        assert "should not appear" not in str(first)
    else:
        assert status_original(work) == raw
    saved = path.read_bytes()
    assert (json.loads(saved)["limit_day"], json.loads(saved)["used"]) == (100, 611)
    with responses.RequestsMock() as api:
        mock_apis(api, apif_days=0)
        run_apis(tmp_path, monkeypatch, environment, "blocked-second", slot="late")
        assert apif_calls(api) == []
    second = archive_info(environment)["collection"]["apif"]
    assert second["status_requests"] == 0
    assert second["quota_blocked"] == {"used": 611, "limit_day": 100}
    assert path.read_bytes() == saved


def test_downgrade_during_regular_status_is_visible_when_recovery_remains_exhausted(
    environment, tmp_path, monkeypatch
):
    path = set_quota(
        environment,
        limit_day=7500,
        remaining=6890,
        plan="Pro",
        status_free=True,
        status_checked_utc="2026-11-02T02:00:00Z",
        status_evidence=["a" * 64, "b" * 64],
    )
    doc = json.loads(json.dumps(CASES["status"]))
    doc["response"]["requests"] = {"limit_day": 100, "current": 100}
    doc["response"]["subscription"]["plan"] = "Free"
    with responses.RequestsMock() as api:
        mock_apis(api, apif_days=0)
        api.get(API + "/status", json={**doc, "errors": {"access": "denied"}}, headers=LOW_HEADERS)
        api.get(API + "/status", json=doc, headers=LOW_HEADERS)
        run_apis(tmp_path, monkeypatch, environment, "downgrade", slot="late")
        assert apif_calls(api) == ["/status", "/status"]
    report = archive_info(environment)["collection"]["apif"]
    assert report["status_requests"] == 2
    assert report["quota_limit_drop"] == {"previous": 7500, "current": 100}
    assert report["quota_blocked"] == {"used": 612, "limit_day": 100}
    assert json.loads(path.read_bytes())["used"] == 612


@pytest.mark.parametrize("recovered", [True, False])
def test_recovery_handles_a_blocked_second_fixture_page_without_replaying_page_one(
    recovered, environment, tmp_path, monkeypatch
):
    path = set_quota(environment, limit_day=7500, remaining=6890, plan="Pro")
    day = CLOCK.date().isoformat()
    first = json.loads((FIXTURES / "apif.json").read_bytes())
    first["parameters"]["date"] = day
    first["paging"] = {"current": 1, "total": 2}
    kickoff = datetime.fromisoformat(day + "T00:00:00+00:00")
    first["response"][0]["fixture"].update(
        timestamp=int(kickoff.timestamp()), date=kickoff.isoformat()
    )
    second = {**first, "results": 0, "response": [], "paging": {"current": 2, "total": 2}}
    with responses.RequestsMock(assert_all_requests_are_fired=recovered) as api:
        mock_apis(api, paid=True)
        api.replace(
            responses.GET,
            API + "/fixtures",
            json=first,
            headers=LOW_HEADERS,
            match=[responses.matchers.query_param_matcher({"date": day})],
        )
        api.get(
            API + "/status",
            json=CASES["status"],
            headers=CASES["paid_headers"] if recovered else LOW_HEADERS,
        )
        api.get(
            API + "/fixtures",
            json=second,
            headers=CASES["paid_headers"],
            match=[responses.matchers.query_param_matcher({"date": day, "page": "2"})],
        )
        run_apis(tmp_path, monkeypatch, environment, "mid-page-quota", slot="late")
        expected = ["/fixtures?date=2026-11-02", "/status"]
        if recovered:
            expected += [
                "/fixtures?date=2026-11-02&page=2",
                "/fixtures?date=2026-11-01",
                "/fixtures?date=2026-10-31",
            ]
        assert apif_calls(api) == expected
    report = archive_info(environment)["collection"]["apif"]
    assert report["status_requests"] == 1
    if recovered:
        assert (report["status"], report["requests"]) == ("complete", 4)
        assert json.loads(path.read_bytes())["used"] == 615
    else:
        assert (report["status"], report["requests"]) == ("partial", 1)
        assert json.loads(path.read_bytes())["used"] == 612
        assert report["quota_blocked"] == {"used": 612, "limit_day": 100, "partial": True}


def test_recovered_limit_does_not_bypass_the_remaining_reserve(environment, tmp_path, monkeypatch):
    path = set_quota(environment)
    with responses.RequestsMock() as api:
        mock_apis(api, apif_days=0)
        api.get(
            API + "/status",
            json=CASES["status"],
            headers={"x-ratelimit-requests-remaining": "10"},
        )
        run_apis(tmp_path, monkeypatch, environment, "recovered-at-reserve", slot="late")
        assert apif_calls(api) == ["/status"]
    state = json.loads(path.read_bytes())
    assert (state["limit_day"], state["remaining"], state["used"]) == (7500, 10, 611)
    report = archive_info(environment)["collection"]["apif"]
    assert report["status"] == "partial" and "quota_blocked" not in report


@pytest.mark.parametrize("limiting_guard", ["local-cap", "fallback", "reserve"])
def test_other_quota_guards_do_not_enable_recovery(
    limiting_guard, environment, tmp_path, monkeypatch
):
    if limiting_guard == "local-cap":
        monkeypatch.setenv("ZUCAI_APIF_DAILY_CAP", "610")
        path = set_quota(environment, remaining=6890, limit_day=7500)
    elif limiting_guard == "fallback":
        path = set_quota(environment, limit_source="fallback")
    else:
        path = set_quota(environment, used=90, remaining=10)
    saved = path.read_bytes()
    with responses.RequestsMock() as api:
        mock_apis(api, apif_days=0)
        run_apis(tmp_path, monkeypatch, environment, limiting_guard, slot="late")
        assert apif_calls(api) == []
    assert path.read_bytes() == saved
    assert "quota_blocked" not in archive_info(environment)["collection"]["apif"]


def test_recovery_reservation_is_shared_by_clients_and_applies_for_one_utc_day(
    environment, tmp_path
):
    path = set_quota(environment)
    now = CLOCK
    clients = [
        ApiFootball(store=RawStore(tmp_path / "raw"), quota_path=path, min_interval=0, reserve=0)
        for _ in range(2)
    ]
    for client in clients:
        client.quota.now = lambda: now

    def recover(client):
        try:
            return client.status(recovery=True)["plan"]
        except QuotaExceeded:
            return None

    low_doc = json.loads(json.dumps(CASES["status"]))
    low_doc["response"]["subscription"]["plan"] = "Free"
    low_doc["response"]["requests"] = {"limit_day": 100, "current": 100}
    with responses.RequestsMock() as api, ThreadPoolExecutor(max_workers=2) as pool:
        api.get(API + "/status", json=low_doc, headers=LOW_HEADERS)
        assert list(pool.map(recover, clients)).count("Free") == 1
        assert apif_calls(api) == ["/status"]
    assert json.loads(path.read_bytes())["used"] == 611

    now += timedelta(days=1)
    quota = clients[0].quota
    for _ in range(100):
        quota.before_request()
    with responses.RequestsMock() as api:
        api.get(API + "/status", json=CASES["status"], headers=CASES["paid_headers"])
        assert recover(clients[0]) == "Pro"
        assert apif_calls(api) == ["/status"]
    state = json.loads(path.read_bytes())
    assert (state["used"], state["date_utc"], state["limit_day"]) == (101, "2026-11-03", 7500)
