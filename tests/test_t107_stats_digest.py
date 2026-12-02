"""Statistics status stays separate for each same-run collection step."""

from test_daily_digest import NOW
from test_daily_digest import digest_archive as digest_archive
from zucai.daily_digest import generate


def test_same_run_statistics_warnings_preserve_both_sources(digest_archive, tmp_path):
    rendered = generate(
        digest_archive,
        tmp_path / "daily",
        now=NOW,
        stats_collection={
            "apif": {"status": "partial", "reason_codes": '["COLLECTION_FAILED"]'},
            "fd": {
                "status": "failure",
                "reason_codes": '["https://signed.example/file?token=fixture-secret"]',
            },
        },
    ).read_text()
    header = rendered.split("## ", 1)[0]
    assert "技术统计采集：API-Football 不完整（COLLECTION_FAILED）" in header
    assert "技术统计采集：FD 失败（COLLECTION_FAILED）" in header
    assert "signed.example" not in rendered and "fixture-secret" not in rendered


def test_successful_or_skipped_stats_do_not_change_the_digest(digest_archive, tmp_path):
    control = generate(digest_archive, tmp_path / "control", now=NOW).read_bytes()
    healthy = generate(
        digest_archive,
        tmp_path / "healthy",
        now=NOW,
        stats_collection={"apif": {"status": "complete"}, "fd": {"status": "skipped"}},
    ).read_bytes()
    assert healthy == control
