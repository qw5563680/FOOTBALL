"""Daily collection notes identify the API-Football run recorded in the archive."""

import json

import pytest

from test_daily_digest import NOW
from test_daily_digest import digest_archive as digest_archive
from zucai.daily_digest import generate

RUN = "400-2"
OBSERVED = "2026-11-03T09:50:00+00:00"


def _record_daily_collection(archive, *, run_id=RUN, observed=OBSERVED):
    path = archive / "feed_manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["collection"]["stats"] = {
        "run_id": f"{RUN}-fd",
        "status": "complete",
        "mode": "daily",
        "daily_injuries": {
            "date_beijing": "2026-11-03",
            "planned": 11,
            "ingested": 11,
            "requests": 11,
            "reason_codes": [],
            "run_id": run_id,
            "observed_utc": observed,
        },
        "daily_statistics": {
            "requests": 289,
            "reason_codes": ["REQUEST_LIMIT_REACHED"],
            "run_id": run_id,
            "observed_utc": observed,
        },
    }
    path.write_text(json.dumps(manifest), encoding="utf-8")


def _header(archive, out, *apif_codes):
    statuses = {
        "apif": {"status": "partial", "reason_codes": json.dumps(apif_codes)},
        "fd": {"status": "failure", "reason_codes": '["FD_RAW_UNAVAILABLE"]'},
    }
    return (
        generate(archive, out, now=NOW, run_id=RUN, stats_collection=statuses)
        .read_text(encoding="utf-8")
        .split("## ", 1)[0]
    )


def test_digest_separates_current_injuries_and_statistics_after_fd_publication(
    digest_archive, tmp_path
):
    _record_daily_collection(digest_archive)
    header = _header(digest_archive, tmp_path / "daily", "REQUEST_LIMIT_REACHED")

    assert "伤停：已采 11/11" in header
    assert "统计：撞上限（REQUEST_LIMIT_REACHED）" in header
    assert "技术统计采集：API-Football" not in header
    assert "技术统计采集：FD 失败（FD_RAW_UNAVAILABLE）" in header


def test_digest_keeps_archive_failure_outside_daily_collection_scopes(digest_archive, tmp_path):
    _record_daily_collection(digest_archive)
    header = _header(
        digest_archive, tmp_path / "daily", "REQUEST_LIMIT_REACHED", "ARCHIVE_UPLOAD_FAILED"
    )

    assert "统计：撞上限（REQUEST_LIMIT_REACHED）" in header
    assert "技术统计采集：API-Football 不完整（ARCHIVE_UPLOAD_FAILED）" in header


@pytest.mark.parametrize(
    ("run_id", "observed"),
    [("400-1", OBSERVED), (RUN, "2026-11-03T10:01:00+00:00"), (RUN, "invalid")],
)
def test_digest_uses_legacy_status_when_stats_record_is_not_current(
    digest_archive, tmp_path, run_id, observed
):
    _record_daily_collection(digest_archive, run_id=run_id, observed=observed)
    header = _header(digest_archive, tmp_path / "daily", "COLLECTION_FAILED")

    assert "伤停：已采" not in header
    assert "统计：撞上限" not in header
    assert "技术统计采集：API-Football 不完整（COLLECTION_FAILED）" in header
