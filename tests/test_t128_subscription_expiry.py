import json
from datetime import datetime
from pathlib import Path

import responses

from zucai.sources.api_football import API, ApiFootball
from zucai.sources.apif_quota import DailyQuota
from zucai.sources.base import RawStore

FIXTURE = Path(__file__).parents[1] / "data/fixtures/t128/apif-status-expiry.redacted.json"
OBSERVED = datetime.fromisoformat("2026-11-06T16:55:45.121721+00:00")
EXPIRES = "2026-12-03T06:51:14+00:00"
HEADERS = {
    "x-ratelimit-requests-limit": "7500",
    "x-ratelimit-requests-remaining": "7491",
}


@responses.activate
def test_archived_status_response_persists_subscription_expiry(tmp_path, monkeypatch):
    monkeypatch.setenv("API_FOOTBALL_KEY", "t128-offline-fixture")
    quota = tmp_path / "quota.json"
    client = ApiFootball(store=RawStore(tmp_path / "raw"), quota_path=quota, min_interval=0)
    client.quota.now = lambda: OBSERVED
    responses.get(API + "/status", body=FIXTURE.read_bytes(), headers=HEADERS)
    with client.session:
        assert client.status()["plan"] == "Pro"
    saved = json.loads(quota.read_bytes())
    assert saved["subscription_expires_utc"] == EXPIRES
    assert saved["subscription_observed_utc"] == OBSERVED.isoformat()
    rebuilt = DailyQuota(quota, now=lambda: OBSERVED)._read()
    assert rebuilt["subscription_expires_utc"] == EXPIRES
    assert client.request_count == 1


def test_missing_or_invalid_optional_expiry_leaves_quota_observations_usable(tmp_path):
    quota = tmp_path / "quota.json"
    budget = DailyQuota(quota, now=lambda: OBSERVED)
    doc = json.loads(FIXTURE.read_bytes())
    subscription = doc["response"]["subscription"]
    end = subscription.pop("end")
    budget.observe_status(doc, {})
    saved = json.loads(quota.read_bytes())
    assert saved["limit_day"] == 7500 and saved["current"] == 9
    assert "subscription_expires_utc" not in saved
    assert "subscription_observed_utc" not in saved

    subscription["end"] = end
    budget.observe_status(doc, {})
    subscription["end"] = "2026-12-03"
    doc["response"]["requests"]["current"] = 10
    budget.observe_status(doc, {})
    saved = json.loads(quota.read_bytes())
    assert saved["current"] == 10
    assert saved["subscription_expires_utc"] == EXPIRES
    assert saved["subscription_observed_utc"] == OBSERVED.isoformat()
