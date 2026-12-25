"""Replay the observed official empty envelope and the shared 500 root offline."""

import json
import re
import sys
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path

import pytest
import responses
from requests import ConnectionError

from test_cloud_predict import NOW as PREDICT_AT
from test_cloud_predict import scheduled_archive as scheduled_archive
from test_t98_backup_collection import AT, DAY, MID, ROOT
from test_t98_backup_collection import seed as seed
from zucai import cloud_feeds, cloud_predict
from zucai.digest_views import header_lines
from zucai.forecast_archive import verify_forecasts
from zucai.jc_fixture_backup import read_state
from zucai.sources.base import RawStore
from zucai.sources.c500 import URL, C500FixtureBridge
from zucai.sources.sporttery import API, SportteryCalculator, utc_stamp

FIXTURES = Path(__file__).resolve().parents[1] / "data/fixtures"
OFFICIAL = (FIXTURES / "t114/official-empty-roster.json").read_bytes()
CALCULATOR = API + "getMatchCalculatorV1.qry"
RUN = "46531300104-1"
CHECKED = AT - timedelta(minutes=1)
ROOT_READ = AT - timedelta(seconds=12)


def test_parse_observed_official_empty_roster():
    assert len(OFFICIAL) == 277
    assert sha256(OFFICIAL).hexdigest() == (
        "38629eaeff25257d4dce790918929cace16704b6d957c118b977e0bd40ba1a9d"
    )
    assert SportteryCalculator().parse(OFFICIAL) == []


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"value": {"vtoolsConfig": {}, "unexpected": []}}, "体彩响应缺少 matchInfoList"),
        ({"success": False}, "体彩接口失败"),
        ({"success": 1}, "体彩接口失败"),
        ({"errorCode": "1"}, "体彩接口失败"),
        ({"errorCode": 0}, "体彩响应缺少 matchInfoList"),
        ({"errorCode": 0, "value": {}}, "体彩响应缺少 matchInfoList"),
        ({"value": []}, "体彩响应缺少 value"),
    ],
)
def test_reject_other_missing_roster_envelopes(changes, message):
    raw = json.dumps(json.loads(OFFICIAL) | changes).encode()
    with pytest.raises(ValueError, match=message):
        SportteryCalculator().parse(raw)


def test_parse_legacy_empty_value():
    assert SportteryCalculator().parse(b'{"success":true,"errorCode":"0","value":{}}') == []


def _root_with_rows(*ids):
    return re.sub(
        rb'<tr\b[^>]*\bdata-id="(\d+)"[^>]*>.*?</tr>',
        lambda row: row[0] if row[1].decode() in ids else b"",
        ROOT,
        flags=re.DOTALL,
    )


def _digest_header(manifest):
    return "\n".join(
        header_lines(
            manifest,
            {},
            {},
            AT,
            run_id=RUN,
            jc_sync_status="success",
            jc_sync_run_id="46531300104",
            jc_publish_status="success",
        )
    )


@pytest.mark.parametrize(
    ("root_state", "rows", "inserted", "message"),
    [
        ("one", 1, 1, "500 网备用名单补入 1 场，仍缺 0 场"),
        ("empty", 0, 0, "500 网备用名单同样为空"),
        ("closed", 0, 0, "500 网备用名单同样为空"),
        ("unparseable", None, 0, "缺口数未确认"),
        ("unavailable", None, 0, "缺口数未确认"),
        ("unattempted", None, 0, None),
    ],
)
def test_sync_empty_official_roster_checks_only_the_existing_root_read(
    tmp_path, monkeypatch, seed, root_state, rows, inserted, message
):
    root_bodies = {
        "one": _root_with_rows("2042439"),
        "empty": _root_with_rows(),
        "closed": _root_with_rows("2042433"),
        "unparseable": (FIXTURES / "backup_sources/t97-probe-home.html").read_bytes(),
    }
    root_raw = root_bodies.get(root_state)
    archive = tmp_path / "archive"
    cloud_feeds.export_feeds(seed, archive, DAY - timedelta(days=1), "seed")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ZUCAI_DB", str(tmp_path / "runtime/zucai.db"))
    monkeypatch.setattr(
        sys,
        "argv",
        ["feeds", "sync", "--archive", str(archive), "--through", DAY.isoformat(), "--run-id", RUN],
    )

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return AT.astimezone(tz)

    def sfc(_, *, jc_root, **kwargs):
        if root_state != "unattempted":
            bridge = C500FixtureBridge()
            try:
                jc_root.snapshot(bridge)
            except ConnectionError:
                assert root_state == "unavailable"
            finally:
                bridge.session.close()
        return dict(status="complete", inserted=0, linked_existing=0, rejected_rows=0, errors=[])

    save = RawStore.save_response

    def save_at(self, source, name, response, extension):
        observed = CHECKED if source == "sporttery-calculator" else ROOT_READ
        return save(self, source, name, response, extension, captured_at=observed)

    # Keep the separate draw collector out of the roster's HTTP budget.
    draw_requests = []

    def draw_request(url, headers, timeout):
        draw_requests.append(url)
        return 403, b""

    monkeypatch.setattr("zucai.sfc_draws._bounded_get", draw_request)
    monkeypatch.setattr(cloud_feeds, "datetime", Clock)
    monkeypatch.setattr(cloud_feeds, "fetch_results", lambda *args, **kwargs: None)
    monkeypatch.setattr(cloud_feeds.time, "sleep", lambda _: None)
    monkeypatch.setattr("zucai.sources.sfc.collect_current_sfc", sfc)
    monkeypatch.setattr("zucai.sources.c500.sleep", lambda _: None)
    monkeypatch.setattr(RawStore, "save_response", save_at)
    with responses.RequestsMock() as http:
        http.get(CALCULATOR, status=200, body=OFFICIAL)
        if root_state != "unattempted":
            http.get(URL, body=root_raw if root_raw is not None else ConnectionError("offline"))
        cloud_feeds.main()
        attempts = {"unattempted": 0, "unavailable": 3}.get(root_state, 1)
        assert [c.request.url for c in http.calls].count(URL) == attempts
        assert len(http.calls) == 1 + attempts
    assert draw_requests == ["https://webapi.sporttery.cn/robots.txt"]

    manifest = cloud_feeds.archive_info(archive)
    jc = manifest["collection"]["jc"]
    assert jc["schedule_status"] == "complete" and jc["official_empty_roster"] is True
    assert jc["schedule_matches"] == jc["odds_snapshots"] == 0
    assert jc["schedule_updated_utc"] == utc_stamp(CHECKED)
    assert jc["errors"] == jc["failed_stages"] == []
    assert manifest["counts"]["odds"] == 0
    assert set(read_state(archive)["active"]) == ({MID} if inserted else set())
    digest = _digest_header(manifest)
    assert "本次竞彩官方当前没有在售名单" in digest
    assert "采集失败" not in digest
    if message is not None:
        backup = manifest["collection"]["jc_backup"]
        assert backup["inserted"] == inserted
        assert backup["root_rows"] == rows
        assert backup["root_raw_sha256"] == (sha256(root_raw).hexdigest() if root_raw else None)
        assert backup["root_observed_utc"] == (utc_stamp(ROOT_READ) if root_raw else None)
        assert message in digest
    else:
        assert "jc_backup" not in manifest["collection"]
    if root_state in {"empty", "closed"}:
        assert "补入 0 场，仍缺 0 场" not in digest


def test_non_200_envelope_is_not_a_successful_empty_roster(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ZUCAI_DB", str(tmp_path / "zucai.db"))
    with responses.RequestsMock() as http:
        http.get(CALCULATOR, status=201, body=OFFICIAL)
        with pytest.raises(ValueError, match="体彩响应缺少 matchInfoList"):
            cloud_feeds.fetch_schedule()


def test_empty_official_roster_keeps_same_day_predictions_current(
    scheduled_archive, tmp_path, monkeypatch
):
    archive, params = scheduled_archive
    database = tmp_path / "seed.db"
    today = (PREDICT_AT + timedelta(hours=8)).date()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ZUCAI_DB", str(database))
    monkeypatch.setattr(cloud_feeds, "fetch_results", lambda *args, **kwargs: None)
    monkeypatch.setattr(cloud_feeds.time, "sleep", lambda _: None)
    monkeypatch.setattr(cloud_predict, "_now", lambda: PREDICT_AT)
    save = RawStore.save_response
    monkeypatch.setattr(
        RawStore, "save_response", lambda self, *args: save(self, *args, captured_at=PREDICT_AT)
    )
    with responses.RequestsMock() as http:
        http.get(CALCULATOR, status=200, body=OFFICIAL)
        jc, completed = cloud_feeds.collect_jc(
            database, cloud_feeds.archive_info(archive), today, 3
        )
    assert completed
    cloud_feeds.export_feeds(database, archive, today, "current", collection={"jc": jc})
    result = cloud_predict.run(
        archive,
        params,
        "empty-roster",
        sporttery_status="success",
        sporttery_publish_status="success",
        production_state=tmp_path / "predict-work",
    )
    assert result["sporttery_stale"] is False
    assert verify_forecasts(archive)["runs"]["empty-roster"]["sporttery_stale"] is False
