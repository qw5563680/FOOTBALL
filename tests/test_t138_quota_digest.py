"""The digest displays the quota-drop recheck known at its cutoff."""

import hashlib
import json
from datetime import UTC, datetime, timedelta

import pytest
import responses

from test_daily_digest import NOW
from test_daily_digest import digest_archive as digest_archive
from test_t138_quota_recheck import AT, INCIDENT, LIMIT, REMAINING, _client, _fixture, _status_bytes
from zucai.cloud_feeds import export_feeds
from zucai.daily_digest import generate
from zucai.db import get_engine, init_db
from zucai.digest_notify import _report_header
from zucai.sources.api_football import API
from zucai.sources.apif_quota import QuotaExceeded

RUN = "digest-late"
QUOTA = "state/api_football_quota.json"
DETECTED = "2026-11-03T08:32:44+00:00"
CHECKED = "2026-11-03T08:40:00+00:00"
RESTORED = "2026-11-03T08:55:00+00:00"
HEADER_HASH = "a" * 64
STATUS_HASH = "b" * 64


def _incident(detected=DETECTED):
    return {
        "detected_utc": detected,
        "previous_limit_day": 7500,
        "header_limit_day": 100,
        "header_remaining": 99,
        "local_used": 610,
        "header_sha256": HEADER_HASH,
    }


def _event(incident, at, outcome, *, limit=None, run=RUN):
    return {
        **incident,
        "at_utc": at,
        "run_id": run,
        "outcome": outcome,
        "plan": {100: "Free", 7500: "Pro"}.get(limit),
        "limit_day": limit,
        "current": {100: 1, 7500: 611}.get(limit),
        "status_sha256": STATUS_HASH if limit else None,
        "failure_reason": "STATUS_REQUEST_FAILED" if outcome == "status_failed" else None,
    }


def _archive_quota(archive, *, incident=None, events=(), stopped=True, reasons=(), report=None):
    date = (incident or {}).get("detected_utc", DETECTED)[:10]
    quota = {
        "date_utc": date,
        "used": 611,
        "remaining": 99 if stopped else 6889,
        "limit_day": 100 if stopped else 7500,
        "limit_source": "header" if stopped else "status",
        "observed_utc": events[-1]["at_utc"] if events else DETECTED,
    }
    if incident:
        quota["quota_drop_recheck"] = {
            "date_utc": date,
            "active": stopped,
            "incident": incident,
            "events": events,
        }
    path = archive / QUOTA
    path.write_text(json.dumps(quota), encoding="utf-8")

    path = archive / "feed_manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["files"][QUOTA] = hashlib.sha256((archive / QUOTA).read_bytes()).hexdigest()
    if report:
        manifest["collection"]["apif"].update(run_id=RUN, observed_utc=RESTORED, **report)
    manifest["collection"]["stats"] = {
        "run_id": RUN,
        "daily_injuries": {
            "planned": 11,
            "ingested": 0,
            "requests": 0,
            "reason_codes": reasons,
            "run_id": RUN,
            "observed_utc": CHECKED,
        },
        "daily_statistics": {
            "requests": 0,
            "reason_codes": reasons,
            "run_id": RUN,
            "observed_utc": CHECKED,
        },
    }
    path.write_text(json.dumps(manifest), encoding="utf-8")


def _header(archive, out, *, now=NOW):
    report = generate(archive, out, now=now, run_id=RUN).read_text(encoding="utf-8")
    return report.split("## ", 1)[0]


def _quota_lines(header):
    return [line for line in header.splitlines() if line.startswith("接口额度")]


def test_digest_shows_confirmed_drop_before_existing_collection_reasons(digest_archive, tmp_path):
    incident = _incident()
    _archive_quota(
        digest_archive,
        incident=incident,
        events=[_event(incident, CHECKED, "confirmed_drop", limit=100, run="earlier-run")],
        reasons=["QUOTA_UNAVAILABLE"],
        report={
            "quota_limit_drop": {"previous": 7500, "current": 100},
            "quota_blocked": {"used": 611, "limit_day": 100},
        },
    )

    header = _header(digest_archive, tmp_path / "daily")

    expected = (
        "接口额度：接口报每天只有 100 次（平时 7,500 次），今天已用 610 次，"
        "接口采集已停；上次复核 16:40，结果仍是 100 次。"
    )
    assert _quota_lines(header) == [expected]
    assert header.index(expected) < header.index("伤停：已采 0/11（QUOTA_UNAVAILABLE）")
    assert header.index(expected) < header.index("统计：不完整（QUOTA_UNAVAILABLE）")
    assert "接口每日额度由 7,500 变为 100" not in header
    assert "额度不足（已用 611，上限 100）" not in header
    assert expected in _report_header(header)


def test_digest_shows_latest_recovery_known_at_its_cutoff(digest_archive, tmp_path):
    incident = _incident()
    _archive_quota(
        digest_archive,
        incident=incident,
        events=[
            _event(incident, CHECKED, "confirmed_drop", limit=100, run="earlier-run"),
            _event(incident, RESTORED, "restored", limit=7500),
        ],
        stopped=False,
        report={"quota_blocked": {"used": 7500, "limit_day": 7500}},
    )

    before = _header(
        digest_archive, tmp_path / "before", now=datetime(2026, 11, 3, 8, 50, tzinfo=UTC)
    )
    after = _header(digest_archive, tmp_path / "after")

    assert len(_quota_lines(before)) == 1
    assert "接口采集已停" in _quota_lines(before)[0]
    assert _quota_lines(after) == ["接口额度 16:55 已恢复（复核结果 7,500 次）。"]
    assert "额度不足（已用 7,500，上限 7,500）" in after


def test_digest_shows_failed_recheck_without_raw_failure_reason(digest_archive, tmp_path):
    incident = _incident()
    _archive_quota(
        digest_archive,
        incident=incident,
        events=[_event(incident, CHECKED, "status_failed")],
        reasons=["QUOTA_RECHECK_FAILED"],
    )

    header = _header(digest_archive, tmp_path / "daily")

    assert _quota_lines(header) == [
        "接口额度：接口报每天只有 100 次（平时 7,500 次），今天已用 610 次，"
        "接口采集已停；上次复核 16:40，未能核实额度。"
    ]
    assert "STATUS_REQUEST_FAILED" not in header
    assert "统计：不完整（QUOTA_RECHECK_FAILED）" in header


def test_digest_does_not_invent_previous_limit_for_legacy_drop(digest_archive, tmp_path):
    incident = _incident()
    incident.update(previous_limit_day=None, header_sha256=None)
    _archive_quota(
        digest_archive,
        incident=incident,
        events=[_event(incident, CHECKED, "confirmed_drop", limit=100)],
    )

    header = _header(digest_archive, tmp_path / "daily")

    assert _quota_lines(header) == [
        "接口额度：接口报每天只有 100 次，今天已用 610 次，"
        "接口采集已停；上次复核 16:40，结果仍是 100 次。"
    ]


@pytest.mark.parametrize(
    "detected", [None, "2026-11-03T10:01:00+00:00", "2026-11-02T23:50:00+00:00"]
)
def test_digest_omits_incident_outside_cutoff(digest_archive, tmp_path, detected):
    incident = _incident(detected) if detected else None
    _archive_quota(digest_archive, incident=incident, stopped=False)

    assert _quota_lines(_header(digest_archive, tmp_path / "daily")) == []


@pytest.mark.parametrize(
    ("limit", "current", "expected"),
    [
        (7500, 611, "接口额度 16:40 已恢复（复核结果 7,500 次）。"),
        (
            100,
            100,
            "接口额度：接口报每天只有 100 次，今天已用 610 次，"
            "接口采集已停；上次复核 16:40，结果仍是 100 次。",
        ),
    ],
    ids=["restored", "confirmed-drop"],
)
def test_0840_replay_reaches_the_digest(tmp_path, monkeypatch, limit, current, expected):
    monkeypatch.setenv("API_FOOTBALL_KEY", "offline-t138-key")
    quota = tmp_path / "quota.json"
    quota.write_bytes((INCIDENT / "incident-quota.json").read_bytes())
    client = _client(tmp_path, RUN)
    with responses.RequestsMock() as http:
        http.get(
            f"{API}/status",
            body=_status_bytes(limit, current),
            headers={LIMIT: str(limit), REMAINING: str(limit - current)},
        )
        if limit == 7500:
            _fixture(http)
            client.fetch_raw(date=AT.date().isoformat())
        else:
            with pytest.raises(QuotaExceeded):
                client.fetch_raw(date=AT.date().isoformat())

    state = tmp_path / QUOTA
    state.parent.mkdir()
    state.write_bytes(quota.read_bytes())
    database = tmp_path / "feed.db"
    engine = get_engine(database)
    init_db(engine)
    engine.dispose()
    archive = tmp_path / "archive"
    export_feeds(database, archive, AT.date(), RUN)

    header = _header(archive, tmp_path / "daily", now=AT + timedelta(minutes=1))

    assert _quota_lines(header) == [expected]
