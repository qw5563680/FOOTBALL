"""Fixed technical-collection reason codes, without external addresses or exception text."""

import logging
import re

import requests

from zucai.github_api import GitHubRateLimited
from zucai.request_budget import DeferredRequestBudget
from zucai.sources.api_common import CredentialError
from zucai.sources.apif_quota import QuotaExceeded, QuotaRecheckFailed
from zucai.stats_client import StatsStopped
from zucai.stats_release import ReleaseHttpError, ReleaseRejectedError

LOG = logging.getLogger(__name__)
SCOPED_AUDIT = "state/audit/apif_scoped_identity_merges.csv"
SCOPED_IDENTITY_REDIRECT_REQUIRED = "SCOPED_IDENTITY_REDIRECT_REQUIRED"
_REASON_LABELS = {
    "RESTORE_ROWS_FAILED": "上次存的技术数据没能还原",
    SCOPED_IDENTITY_REDIRECT_REQUIRED: "并队后技术数据存档未跟上",
    "FD_RAW_INVALID": "英国站的原始文件格式有误",
    "FD_RAW_MISSING_COLUMNS": "英国站的文件缺少技术统计列",
    "FD_RAW_UNAVAILABLE": "没取到英国站的文件",
    "CONTEXT_REFRESH_FAILED": "比赛信息更新失败",
    "ARCHIVE_UPLOAD_FAILED": "技术数据存档上传失败",
    "ARCHIVE_VALIDATION_FAILED": "技术数据存档校验失败",
    "RELEASE_REJECTED": "存档平台拒收文件",
    "COLLECTION_FAILED": "采集失败",
    "REQUEST_LIMIT_REACHED": "本班请求次数已用完",
    "QUOTA_UNAVAILABLE": "接口额度不足或不可用",
    "QUOTA_RECHECK_FAILED": "接口额度复核失败",
    "RATE_LIMITED": "请求过于频繁，接口已限流",
    "AUTHORIZATION_DENIED": "没有接口访问权限",
    "NETWORK_FAILED": "网络请求失败",
    "FIXTURE_CONTEXT_MISSING": "缺少比赛信息",
    "FIXTURE_NOT_FINISHED": "比赛尚未结束",
    "RESPONSE_EMPTY": "接口没有返回数据",
    "XG_MISSING": "缺少预期进球数",
    "RESPONSE_INVALID": "接口返回的数据不符合要求",
    "INGEST_REJECTED": "部分数据未通过入库检查",
    "UNSUPPORTED_SCOPE": "数据源不支持这项采集",
    "MATCH_UNLINKED": "没能对应到库里的比赛",
}


class ScopedIdentityRedirectError(ValueError):
    """A stale technical team ID lacks a fully verified scoped merge."""


def reason_label(code):
    return _REASON_LABELS.get(code, code)


REASON_CODES = frozenset(
    {
        "RESTORE_ROWS_FAILED",
        SCOPED_IDENTITY_REDIRECT_REQUIRED,
        "FD_RAW_INVALID",
        "FD_RAW_MISSING_COLUMNS",
        "FD_RAW_UNAVAILABLE",
        "CONTEXT_REFRESH_FAILED",
        "ARCHIVE_UPLOAD_FAILED",
        "ARCHIVE_VALIDATION_FAILED",
        "RELEASE_REJECTED",
        "COLLECTION_FAILED",
        "REQUEST_LIMIT_REACHED",
        "QUOTA_UNAVAILABLE",
        "QUOTA_RECHECK_FAILED",
        "RATE_LIMITED",
        "AUTHORIZATION_DENIED",
        "NETWORK_FAILED",
        "FIXTURE_CONTEXT_MISSING",
        "FIXTURE_NOT_FINISHED",
        "RESPONSE_EMPTY",
        "XG_MISSING",
        "RESPONSE_INVALID",
        "INGEST_REJECTED",
        "UNSUPPORTED_SCOPE",
        "MATCH_UNLINKED",
    }
)
PROVIDERS = frozenset({"fd", "apif", "archive", "all"})
ENDPOINTS = frozenset(
    {
        "all",
        "fd",
        "index",
        "statistics",
        "statistics_half",
        "events",
        "lineups",
        "players",
        "injuries",
        "coachs",
        "transfers",
        "players/squads",
        "restore_rows",
        "fd_raw",
        "context_refresh",
        "archive_upload",
        "archive_validation",
        "collection",
    }
)
_STAGE_CODES = {
    "restore_rows": "RESTORE_ROWS_FAILED",
    "context_refresh": "CONTEXT_REFRESH_FAILED",
    "archive_upload": "ARCHIVE_UPLOAD_FAILED",
    "archive_validation": "ARCHIVE_VALIDATION_FAILED",
}


def archive_failure_code(record):
    """Use the exception that aborted publication, not every issue in the batch."""
    code = record.get("archive_failure_code")
    if isinstance(code, str) and code in REASON_CODES:
        return code
    # Saved notices have one code. Older notices also listed earlier row warnings.
    codes = record.get("reason_codes")
    if isinstance(codes, list):
        for code in reversed(codes):
            if isinstance(code, str) and code in REASON_CODES and code != "INGEST_REJECTED":
                return code
    return "COLLECTION_FAILED"


def _message(exc):
    """Read only for matching known local error categories; never return it to a report."""
    try:
        return str(exc)
    except Exception:
        return ""


def _http_code(status):
    if status == 429:
        return "RATE_LIMITED"
    if status in (401, 403):
        return "AUTHORIZATION_DENIED"
    return None


def reason_code(exc, stage="collection"):
    """Classify the operation that failed, then known collection transport/quota causes.

    Canonical stages are restore_rows, fd_raw (or fd), context_refresh,
    archive_upload, archive_validation and collection. A declared archive/restore
    stage remains distinguishable even if its underlying exception is a transport error.
    """
    if isinstance(exc, ScopedIdentityRedirectError):
        return SCOPED_IDENTITY_REDIRECT_REQUIRED
    if stage == "archive_upload" and isinstance(exc, ReleaseRejectedError):
        return "RELEASE_REJECTED"
    if stage in _STAGE_CODES:
        return _STAGE_CODES[stage]
    if stage in {"fd", "fd_raw"}:
        if _message(exc).startswith(("CSV列头缺少", "原件缺列")):
            return "FD_RAW_MISSING_COLUMNS"
        return "FD_RAW_INVALID"
    if isinstance(exc, QuotaRecheckFailed) or (
        isinstance(exc, StatsStopped) and isinstance(exc.__cause__, QuotaRecheckFailed)
    ):
        return "QUOTA_RECHECK_FAILED"
    if isinstance(exc, QuotaExceeded):
        return "QUOTA_UNAVAILABLE"
    if isinstance(exc, DeferredRequestBudget):
        return "REQUEST_LIMIT_REACHED"
    if isinstance(exc, GitHubRateLimited):
        return "RATE_LIMITED"
    if isinstance(exc, CredentialError):
        return "AUTHORIZATION_DENIED"
    if isinstance(exc, StatsStopped):
        message = _message(exc)
        if message.startswith(("已达 max_requests", "已达本批请求上限")):
            return "REQUEST_LIMIT_REACHED"
        if message.startswith(("剩余配额", "技术数据分钟配额头无效", "API-Football 接口额度下降")):
            return "QUOTA_UNAVAILABLE"
        status = re.match(r"HTTP\s+(401|403|429)\b", message)
        return _http_code(int(status[1])) if status else "COLLECTION_FAILED"
    if isinstance(exc, ReleaseHttpError):
        status = re.match(r"Release HTTP (\d{3}):", exc.summary)
        if status and (code := _http_code(int(status[1]))):
            return code
    if isinstance(exc, requests.HTTPError):
        response = exc.response
        if response is not None and (code := _http_code(response.status_code)):
            return code
    if isinstance(exc, (requests.RequestException, ConnectionError, TimeoutError)):
        return "NETWORK_FAILED"
    return "COLLECTION_FAILED"


def add_issue(report, provider, endpoint, code):
    """Mark one safe, distinct issue; successful reports stay unchanged until this is called."""
    provider = provider if provider in PROVIDERS else "all"
    endpoint = endpoint if endpoint in ENDPOINTS else "all"
    code = code if code in REASON_CODES else "COLLECTION_FAILED"
    report["status"] = "partial"
    codes = report.setdefault("reason_codes", [])
    if code not in codes:
        codes.append(code)
    issue = {"provider": provider, "endpoint": endpoint, "code": code}
    issues = report.setdefault("issues", [])
    if issue not in issues:
        issues.append(issue)
        LOG.warning("技术统计采集原因码：%s", code)
