"""Check T117 intake boundaries and diagnostic disclosure through the normal entry point."""

import sys
from datetime import UTC, datetime, timedelta

import pytest
import responses

from test_cloud_apis import CLOCK, mock_apis, run_apis
from test_cloud_apis import environment as environment
from test_t117_daily_import import _apif_replay, _seed_bindings
from zucai import cloud_apis
from zucai.api_missed_dates import read_missed_dates
from zucai.cloud_feeds import archive_info, export_feeds, main
from zucai.daily_digest import generate


def test_invalid_manual_lookback_rejects_before_restore_or_requests(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(
        sys,
        "argv",
        ["feeds", "apis", "--archive", str(tmp_path / "missing"), "--days", "15", "--run-id", "x"],
    )
    with responses.RequestsMock() as api, pytest.raises(SystemExit) as stopped:
        main()
    assert stopped.value.code == 2
    assert "0–14" in capsys.readouterr().err
    assert not api.calls


def test_explicit_zero_days_preserves_fdorg_current_day_window(environment, tmp_path, monkeypatch):
    work = tmp_path / "zero"
    work.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setenv("ZUCAI_DB", str(work / "data/zucai.db"))
    monkeypatch.setattr(
        sys,
        "argv",
        ["feeds", "apis", "--archive", str(environment), "--days", "0", "--run-id", "zero"],
    )
    fdorg = "https://api.football-data.org/v4/matches"
    with responses.RequestsMock() as api:
        api.get(fdorg, json={"resultSet": {"count": 0}, "matches": []})
        main()
        requested = [call.request.url for call in api.calls]
    assert len(requested) == 1 and requested[0].startswith(fdorg)
    assert "dateFrom=2026-11-02" in requested[0] and "dateTo=2026-11-03" in requested[0]
    assert archive_info(environment)["collection"]["apif"]["requests"] == 0


def test_cup_conflict_reaches_digest_and_unclean_recovery_keeps_pending(tmp_path, monkeypatch):
    database = _seed_bindings(tmp_path, monkeypatch, "apif", "欧罗巴", 51, conflict=True)
    fetch = cloud_apis.fetch_apif
    replay = _apif_replay(tmp_path)
    replay_day = replay.pop("date")
    now = datetime.fromisoformat(replay_day).replace(tzinfo=UTC) + timedelta(hours=21)
    monkeypatch.setenv("FOOTBALL_DATA_ORG_TOKEN", "offline-placeholder")
    monkeypatch.setenv("API_FOOTBALL_KEY", "offline-placeholder")
    monkeypatch.setattr(cloud_apis, "fd_due", lambda *_: False)
    monkeypatch.setattr(cloud_apis, "_requests", lambda *_: [])

    def replay_apif(**kwargs):
        assert kwargs["date"] == replay_day
        return fetch(**(kwargs | replay))

    monkeypatch.setattr(cloud_apis, "fetch_apif", replay_apif)
    with responses.RequestsMock() as api:
        reports = cloud_apis.collect_apis(database, now, days=1)
        assert not api.calls
    assert reports["apif"]["status"] == "partial"
    assert reports["apif"]["inserted"] == 1
    assert reports["apif"]["identity_conflicts"][0]["source"] == "apif"
    assert read_missed_dates(tmp_path) == {"apif": {replay_day: now}}
    archive = tmp_path / "archive"
    export_feeds(database, archive, now.date(), "t117-conflict", collection=reports)
    digest = generate(archive, tmp_path / "daily", now=now + timedelta(minutes=5)).read_text()
    for detail in (
        f"apif {replay_day} 欧罗巴 球队编号 51",
        "Brighton",
        "布赖顿",
        "跨联赛的同源数字球队 ID 存在规范名冲突",
    ):
        assert detail in digest

    monkeypatch.setattr(cloud_apis, "fetch_apif", lambda **_: {"files": [], "rejected_rows": 1})
    with responses.RequestsMock() as api:
        retry = cloud_apis.collect_apis(database, now + timedelta(hours=1), days=1)
        assert not api.calls
    assert retry["apif"]["status"] == "partial"
    assert read_missed_dates(tmp_path) == {"apif": {replay_day: now}}


def test_raw_import_failure_is_readable_in_digest_without_secrets(
    environment, tmp_path, monkeypatch, caplog
):
    fetch = cloud_apis.fetch_apif
    failed = CLOCK.date().isoformat()
    message = (
        "导入时发现赛果字段不完整，"
        "https://example.invalid/fixtures?league=secret-query&token=secret-token "
        "Authorization: Bearer offline-placeholder token=unmarked-test-token " + "校验细节" * 80
    )

    def fail_today(*, date, **kwargs):
        if date == failed:
            raise ValueError(message)
        return fetch(date=date, **kwargs)

    monkeypatch.setattr(cloud_apis, "fetch_apif", fail_today)
    with responses.RequestsMock(assert_all_requests_are_fired=False) as api:
        mock_apis(api)
        work = run_apis(tmp_path, monkeypatch, environment, "safe-import-error", slot="late")
    report = archive_info(environment)["collection"]["apif"]
    assert report["status"] == "partial"
    reason = report["errors"][0].split(": ", 1)[1]
    assert len(reason) == 120
    assert "导入时发现赛果字段不完整" in reason
    digest = generate(environment, tmp_path / "daily", now=CLOCK + timedelta(minutes=5))
    for text in (str(report), digest.read_text(), (work / "summary.md").read_text(), caplog.text):
        assert "导入时发现赛果字段不完整" in text
        for item in ("secret-query", "secret-token", "offline-placeholder", "unmarked-test-token"):
            assert item not in text
