"""Safe technical-collection diagnostics never expose exception text or request credentials."""

import logging

import pytest
import requests

from zucai.github_api import GitHubDiagnostic, GitHubRateLimited
from zucai.request_budget import DeferredRequestBudget
from zucai.sources.apif_quota import QuotaExceeded
from zucai.stats_client import StatsStopped
from zucai.stats_failures import add_issue, reason_code

SECRET = (
    "https://release-assets.githubusercontent.com/file?sig=fake-signed-token "
    "API_KEY=fake-private-key"
)


@pytest.mark.parametrize(
    ("stage", "message", "expected"),
    [
        ("restore_rows", SECRET, "RESTORE_ROWS_FAILED"),
        ("fd_raw", "原件哈希不符 " + SECRET, "FD_RAW_INVALID"),
        ("fd", "CSV列头缺少身份/赛果字段或重复，未导入此文件 " + SECRET, "FD_RAW_MISSING_COLUMNS"),
        ("context_refresh", SECRET, "CONTEXT_REFRESH_FAILED"),
        ("archive_upload", SECRET, "ARCHIVE_UPLOAD_FAILED"),
        ("archive_validation", SECRET, "ARCHIVE_VALIDATION_FAILED"),
        ("collection", SECRET, "COLLECTION_FAILED"),
        ("unknown-stage", SECRET, "COLLECTION_FAILED"),
    ],
)
def test_stage_is_identifiable_without_disclosing_exception_message(stage, message, expected):
    assert reason_code(ValueError(message), stage) == expected


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (StatsStopped("已达 max_requests，本批停止 " + SECRET), "REQUEST_LIMIT_REACHED"),
        (DeferredRequestBudget(SECRET), "REQUEST_LIMIT_REACHED"),
        (
            StatsStopped("剩余配额不足 reserve + 日常预留 300，本批停止 " + SECRET),
            "QUOTA_UNAVAILABLE",
        ),
        (QuotaExceeded(SECRET), "QUOTA_UNAVAILABLE"),
        (StatsStopped("HTTP 429，立即停止本批 " + SECRET), "RATE_LIMITED"),
        (StatsStopped("技术数据分钟配额头无效，本批停止 " + SECRET), "QUOTA_UNAVAILABLE"),
        (StatsStopped(SECRET), "COLLECTION_FAILED"),
        (requests.ConnectionError(SECRET), "NETWORK_FAILED"),
        (requests.Timeout(SECRET), "NETWORK_FAILED"),
        (RuntimeError(SECRET), "COLLECTION_FAILED"),
    ],
)
def test_client_causes_have_fixed_codes(exc, expected):
    assert reason_code(exc, "collection") == expected


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (401, "AUTHORIZATION_DENIED"),
        (403, "AUTHORIZATION_DENIED"),
        (429, "RATE_LIMITED"),
        (503, "NETWORK_FAILED"),
    ],
)
def test_http_status_comes_from_the_response_not_its_signed_address(status, expected):
    response = requests.Response()
    response.status_code = status
    response.url = SECRET
    response._content = SECRET.encode()
    exc = requests.HTTPError(SECRET, response=response)
    assert reason_code(exc, "collection") == expected


def test_known_github_rate_limit_is_classified_without_logging_its_message():
    diagnostic = GitHubDiagnostic(429, "rate_limited", None, {}, None)
    assert reason_code(GitHubRateLimited(diagnostic), "collection") == "RATE_LIMITED"


def test_success_report_is_unchanged_and_issue_fields_are_lazy():
    report = {"status": "complete", "inserted": 3, "errors": []}
    before = report.copy()
    assert reason_code(RuntimeError(SECRET), "collection") == "COLLECTION_FAILED"
    assert report == before
    assert "issues" not in report and "reason_codes" not in report


def test_issues_are_deduplicated_and_only_safe_codes_are_logged(caplog):
    report = {"status": "complete", "inserted": 3, "errors": []}
    with caplog.at_level(logging.WARNING):
        for _ in range(2):
            add_issue(report, "apif", "statistics", reason_code(RuntimeError(SECRET), "collection"))
        add_issue(report, "fd", "fd", "FD_RAW_INVALID")
    assert report["status"] == "partial"
    assert report["inserted"] == 3 and report["errors"] == []
    assert report["reason_codes"] == ["COLLECTION_FAILED", "FD_RAW_INVALID"]
    assert report["issues"] == [
        {"provider": "apif", "endpoint": "statistics", "code": "COLLECTION_FAILED"},
        {"provider": "fd", "endpoint": "fd", "code": "FD_RAW_INVALID"},
    ]
    assert len(caplog.records) == 2
    assert all(SECRET not in r.getMessage() and not r.exc_info for r in caplog.records)
    assert all(
        "https:" not in r.getMessage() and "API_KEY" not in r.getMessage() for r in caplog.records
    )


def test_same_code_can_keep_distinct_provider_endpoint_evidence(caplog):
    report = {"status": "complete"}
    add_issue(report, "apif", "statistics", "NETWORK_FAILED")
    add_issue(report, "apif", "events", "NETWORK_FAILED")
    assert report["reason_codes"] == ["NETWORK_FAILED"]
    assert len(report["issues"]) == 2


def test_unknown_code_and_untrusted_labels_cannot_become_log_content(caplog):
    report = {"status": "complete"}
    add_issue(report, SECRET, SECRET, SECRET)
    assert report["reason_codes"] == ["COLLECTION_FAILED"]
    assert report["issues"] == [{"provider": "all", "endpoint": "all", "code": "COLLECTION_FAILED"}]
    assert SECRET not in caplog.text
