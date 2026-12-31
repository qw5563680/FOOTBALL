"""Hosted API collection; existing adapters own parsing, identity and import policy."""

import json
import logging
import os
import re
from datetime import UTC, date, timedelta
from pathlib import Path
from uuid import uuid4

import requests

from zucai.api_missed_dates import update_missed_dates
from zucai.fd_collection import FD_COLLECTION_FILE, read_fd_success, save_fd_success
from zucai.league_registry import daily_codes, provider_config
from zucai.nations import collect_editions
from zucai.sources.api_common import CredentialError, LocalValidationError
from zucai.sources.api_football import ApiFootball, ApifResponseError
from zucai.sources.apif_command import fetch_apif
from zucai.sources.apif_quota import DailyQuota, QuotaExceeded, QuotaRecheckFailed
from zucai.sources.base import RawStore, _atomic_write
from zucai.sources.cup_identity import CUP_LEAGUES, league_counts
from zucai.sources.fd_ingest import fetch_fd
from zucai.sources.fdorg_command import _requests, fetch_fdorg
from zucai.sources.football_data import LEAGUES_PATH, read_json, verified_league
from zucai.sources.football_data_org import FdorgHttpError, FootballDataOrg
from zucai.stats_captured_fd import daily_fd_unit, weekly_fd_saved
from zucai.stats_cursor import CURSOR_FILE, load_cursor, save_cursor
from zucai.stats_release import ReleaseHttpError
from zucai.stats_schedule import FD_CODES

LOG = logging.getLogger(__name__)
COMPETITION_CODES = ",".join(daily_codes("fdorg"))
# A forecast looks up to three days out, and reads each side's next match within eight days
# of that one. The usual window stops at three, so the days after it are asked for as well.
FDORG_AHEAD = 12
_DEFAULT_FD_LEAGUES = LEAGUES_PATH
_REQUEST_ADDRESS = re.compile(r"(?i)https?://[^\s<>\"']+|\?[^\s<>\"')\]}]+")
_SECRET_FIELD = re.compile(
    r"""(?ix)(\b(?:authorization|x-auth-token|x-apisports-key|x-rapidapi-key|"""
    r"""[\w-]*(?:token|api[_-]?key|secret|password)|key|signature|sig)[\"']?\s*[:=]\s*)"""
    r"""(?:"[^"\r\n]*"|'[^'\r\n]*'|(?:(?:bearer|basic)\s+)?[^\s,;\]}]+)"""
)
_COLLECTION_CREDENTIALS = ("API_FOOTBALL_KEY", "FOOTBALL_DATA_ORG_TOKEN", "GITHUB_TOKEN")


def fd_due(now, slot="auto", state: Path | None = None):
    """Due without a successful run in the current Monday-anchored UTC week.

    ``slot`` is retained for call compatibility and does not affect FD freshness.
    ``state`` is the optional receipt file, not its directory. Missing, invalid or
    future evidence is due; archive export/restore validates the same file strictly.
    """
    now = now.astimezone(UTC)
    if state is None or not state.exists():
        return True
    try:
        previous = read_fd_success(state, latest=now)
    except ValueError:
        LOG.warning("FD 成功采集状态无效，本次重试采集")
        return True
    monday = now.date() - timedelta(days=now.weekday())
    if previous.date() < monday:
        return True
    return not weekly_fd_saved(load_cursor(state.parent.parent / CURSOR_FILE))


def fd_scopes(today, leagues):
    """European seasons start in July; configured country feeds use calendar years."""
    start = today.year - (today.month < 7)
    for code, config in sorted(leagues.items()):
        if config.get("status") != "verified":
            continue
        verified_league(leagues, code)
        if config.get("publisher_country"):
            year = int(config.get("current_season", today.year))
            yield code, dict(country=code, from_season=year, to_season=year)
        else:
            season = config.get("current_season", f"{start % 100:02d}{(start + 1) % 100:02d}")
            yield code, dict(div=code, seasons=[season])


def failure_reason(exc):
    """Publish safe APIF wording and redacted Release diagnostics; bound other errors."""
    from zucai.github_api import GitHubRateLimited
    from zucai.request_budget import DeferredRequestBudget

    if isinstance(exc, DeferredRequestBudget):
        return "请求中途达到本批上限，分页/范围未完成"
    if isinstance(exc, QuotaRecheckFailed):
        return "API-Football 配额复核失败，已停止本班"
    if isinstance(exc, ReleaseHttpError):
        return exc.summary
    if isinstance(exc, GitHubRateLimited):
        return str(exc)
    if isinstance(exc, ApifResponseError):
        return exc.summary.replace("\r", "\\r").replace("\n", "\\n")
    if isinstance(exc, requests.RequestException):
        return "网络请求失败"
    if isinstance(exc, CredentialError):
        return exc.reason
    if isinstance(exc, FdorgHttpError):
        return f"HTTP {exc.status_code}"
    message = exc.summary if isinstance(exc, LocalValidationError) else str(exc)
    status = re.search(r"HTTP\s+(\d{3})\b", message)
    if isinstance(exc, LocalValidationError) and status:
        return "HTTP " + status[1]
    if "网络" in message or isinstance(exc, (ConnectionError, TimeoutError)):
        return "网络请求失败"
    if isinstance(exc, QuotaExceeded) or "配额" in message or "reserve" in message:
        return "配额不足或配额状态无效"
    if "请设置有效" in message:
        return "缺少有效的环境凭据"
    if isinstance(exc, LocalValidationError):
        return message[:80]
    return "响应、配置或导入校验失败 (" + type(exc).__name__ + ")"


def _row_warnings(result):
    return result.get("rejected_rows") or result.get("suspected_duplicates")


def _record(report, result):
    for key, value in result.items():
        if key == "remaining_quota":
            report[key] = value
        elif type(value) is int:
            report[key] = report.get(key, 0) + value
    if _row_warnings(result):
        report["status"] = "partial"
        note = "单行拒绝或疑似重复，详见 state/audit"
        if note not in report["errors"]:
            report["errors"].append(note)


def _safe_detail(value):
    text = _REQUEST_ADDRESS.sub("[请求地址已省略]", str(value))
    text = _SECRET_FIELD.sub(r"\1[已隐藏]", text)
    for name in _COLLECTION_CREDENTIALS:
        if secret := os.environ.get(name):
            text = text.replace(secret, "[已隐藏]")
    return " ".join(text.split())[:120]


def _record_identity_conflicts(report, provider, result):
    dates = set()
    for conflict in result.get("identity_conflicts", ()):
        record = {
            **conflict,
            "source": provider,
            "league": _safe_detail(conflict["league"]),
            "names": [_safe_detail(name) for name in conflict["names"]],
            "reason": _safe_detail(conflict["reason"]),
        }
        dates.update(record["dates"])
        report["status"] = "partial"
        report.setdefault("identity_conflicts", []).append(record)
        detail = (
            f"{provider} {', '.join(record['dates'])} {record['league']} "
            f"球队编号 {record['team_id']}，名称 {' / '.join(record['names'])}"
            f"：{record['reason']}"
        )
        report["errors"].append(detail)
        LOG.warning("%s", detail)
    return dates


def _failed(report, scope, exc):
    if isinstance(exc, QuotaRecheckFailed):
        codes = report.setdefault("reason_codes", [])
        if "QUOTA_RECHECK_FAILED" not in codes:
            codes.append("QUOTA_RECHECK_FAILED")
    reason = failure_reason(exc)
    if reason.startswith("响应、配置或导入校验失败 (") or (
        isinstance(exc, LocalValidationError)
        and not isinstance(exc, ApifResponseError)
        and reason == exc.summary[:80]
    ):
        detail = exc.summary if isinstance(exc, LocalValidationError) else str(exc)
        reason = _safe_detail(detail) or reason
    else:
        reason = _safe_detail(reason)
    report["status"] = "partial"
    report["errors"].append(f"{scope}: {reason}")
    LOG.warning("%s: %s", scope, reason)


def collect_apis(database: Path, now, days=3, slot="auto", *, run_id=None):
    from zucai.cloud_aliases import write_candidates

    if type(days) is not int or not 0 <= days <= 14:
        raise LocalValidationError("apis --days 必须在 0–14 之间")
    now = now.astimezone(UTC)
    run_id = run_id if run_id is not None else uuid4().hex
    today = now.date()
    if slot == "auto":
        slot = "early" if now.hour < 9 else "late"
    state = database.parent / "state"
    audit = state / "audit"
    raw = database.parent / "raw"
    quota = state / "api_football_quota.json"
    reports = {
        source: dict(
            status="complete",
            inserted=0,
            linked_existing=0,
            linked_fd=0,
            linked_fdorg=0,
            rejected_rows=0,
            requests=0,
            errors=[],
        )
        for source in ("fd", "fdorg", "apif")
    }
    captures = {"fdorg": [], "apif": []}
    attempted_dates = {provider: set() for provider in captures}
    failed_dates = {provider: set() for provider in captures}
    cup_before = {provider: league_counts(database, provider) for provider in captures}
    reports["fd"].pop("requests")
    reports["fd"]["downloaded_files"] = 0
    common = dict(db=database, audit_dir=audit, raw_root=raw)

    # Higher-priority FD is imported first; a bad league does not stop other scopes.
    fd_state = database.parent / FD_COLLECTION_FILE
    if fd_due(now, slot, fd_state):
        try:
            if LEAGUES_PATH == _DEFAULT_FD_LEAGUES:
                config = provider_config("fd")
                allowed = daily_codes("fd")
                config = {code: entry for code, entry in config.items() if code in allowed}
            else:
                config = read_json(LEAGUES_PATH)
            scopes = list(fd_scopes(today, config))
            if not scopes:
                raise LocalValidationError("没有可采集的已核验 FD 范围")
        except Exception as exc:
            scopes = []
            _failed(reports["fd"], "configuration", exc)
        completed = bool(scopes)
        weekly_keys = []
        for code, scope in scopes:
            try:
                result = fetch_fd(
                    **scope, assume=timedelta(hours=3), leagues_path=LEAGUES_PATH, **common
                )
                _record(reports["fd"], result)
                if code in FD_CODES:
                    for season, file in zip(scope["seasons"], result["files"], strict=True):
                        item = daily_fd_unit(
                            code, season, file["raw_sha256"], config[code]["league"]
                        )
                        weekly_keys.append(item["key"])
            except Exception as exc:
                completed = False
                _failed(reports["fd"], code, exc)
        # Row warnings keep partial reporting but do not mean a league file failed.
        if completed:
            try:
                # Record the expected files before publishing the download receipt.
                # Only the separate technical batch can commit their "ok" records.
                cursor_path = database.parent / CURSOR_FILE
                cursor = load_cursor(cursor_path)
                cursor["fd_weekly_keys"] = weekly_keys
                save_cursor(cursor_path, cursor)
                save_fd_success(fd_state, now)
            except Exception as exc:
                _failed(reports["fd"], "success state", exc)
    else:
        reports["fd"].update(status="skipped", reason="本 UTC 自然周已成功采集全部已核验 FD 范围")

    source = None
    try:
        source = FootballDataOrg(store=RawStore(raw))
        ahead = FDORG_AHEAD if 0 < days < FDORG_AHEAD else None
        scopes = _requests(
            COMPETITION_CODES, None, days, None, False, today, provider_config("fdorg"), ahead
        )
        for scope in scopes:
            start, end = (date.fromisoformat(scope[key]) for key in ("date_from", "date_to"))
            window = {
                (start + timedelta(days=offset)).isoformat()
                for offset in range((min(end, today + timedelta(days=1)) - start).days)
            }
            try:
                path = source.fetch_raw(**scope)
                meta = source.store.load_metadata(path)
                meta["window_anchor_date"] = today.isoformat()
                if ahead is not None and start > today + timedelta(days=days):
                    meta["window_ahead"] = ahead
                _atomic_write(
                    path.with_suffix(path.suffix + ".meta.json"), json.dumps(meta).encode()
                )
                result = fetch_fdorg(
                    competition=COMPETITION_CODES, days=days, raw_file=path, **common
                )
                _record(reports["fdorg"], result)
                blocked = window & _record_identity_conflicts(reports["fdorg"], "fdorg", result)
                failed_dates["fdorg"].update(blocked)
                attempted_dates["fdorg"].update(blocked if _row_warnings(result) else window)
                captures["fdorg"].extend(result["files"])
            except Exception as exc:
                attempted_dates["fdorg"].update(window)
                failed_dates["fdorg"].update(window)
                _failed(reports["fdorg"], scope["date_from"], exc)
    except Exception as exc:
        _failed(reports["fdorg"], "configuration", exc)
    finally:
        if source is not None:
            source.session.close()
            reports["fdorg"].update(
                requests=source.request_count, remaining_quota=source.remaining_quota
            )

    budget = DailyQuota(quota)
    apif_report = reports["apif"]
    score_doubt_ids = set()
    apif_report.update(remaining_quota=None, status_requests=0)

    def collect_status(*, recovery=False, recheck=False):
        status_client = ApiFootball(store=RawStore(raw), quota_path=quota, quota_run_id=run_id)
        try:
            if recheck:
                status_client.recheck_quota_drop()
            else:
                status_client.status(recovery=recovery)
        finally:
            apif_report["status_requests"] += status_client.request_count
            status_client.session.close()

    def recover_status():
        if not budget.recovery_status_due(budget._read()):
            return False
        try:
            collect_status(recovery=True)
        except QuotaExceeded:
            return False  # Another collector consumed the recovery attempt under the quota lock.
        except Exception as exc:
            _failed(apif_report, "status", exc)
            return False
        return True

    def fetch_daily_apif(**scope):
        previous_rechecks = budget.recheck_count(run_id)
        try:
            result = fetch_apif(**scope, on_quota_block=recover_status, quota_run_id=run_id)
        except Exception:
            # A failed fixture scope cannot return its separately charged status request.
            apif_report["status_requests"] += max(
                0, budget.recheck_count(run_id) - previous_rechecks
            )
            raise
        apif_report["status_requests"] += result.pop("status_requests", 0)
        score_doubt_ids.update(result.get("score_doubt_ids", ()))
        if score_doubt_ids:
            apif_report["score_doubts"] = len(score_doubt_ids)
        return result

    initial = None
    quota_blocked = None
    try:
        initial = budget._read()
        if budget.drop_blocked(initial):
            collect_status(recheck=True)
        elif initial["status_free"] is True and not budget.provider_limit_reached(initial):
            collect_status()
    except Exception as exc:
        _failed(apif_report, "status", exc)
    for offset in range(days):
        day = (today - timedelta(days=offset)).isoformat()
        previous_status_requests = apif_report["status_requests"]
        try:
            before = budget._read()
        except Exception as exc:
            _failed(apif_report, "quota", exc)
            break
        try:
            result = fetch_daily_apif(date=day, quota_path=quota, **common)
            _record(apif_report, result)
            if _record_identity_conflicts(apif_report, "apif", result):
                attempted_dates["apif"].add(day)
                failed_dates["apif"].add(day)
            elif not _row_warnings(result):
                attempted_dates["apif"].add(day)
            captures["apif"].extend(result["files"])
        except Exception as exc:
            attempted_dates["apif"].add(day)
            failed_dates["apif"].add(day)
            _failed(apif_report, day, exc)
            saved = budget._read()
            if isinstance(exc, QuotaExceeded) and budget.provider_limit_reached(saved):
                quota_blocked = saved
            previous_used = before["used"] if saved["date_utc"] == before["date_utc"] else 0
            status_requests = apif_report["status_requests"] - previous_status_requests
            apif_report["requests"] += max(0, saved["used"] - previous_used - status_requests)
        apif_report["remaining_quota"] = budget._read()["remaining"]

    if os.environ.get("ZUCAI_NATIONS_LEAGUE") == "1":
        try:
            for edition in collect_editions(now, state, common, fetch=fetch_daily_apif):
                _record(apif_report, edition)
        except Exception as exc:
            _failed(apif_report, "欧国联历史与赛程", exc)
            if isinstance(exc, QuotaExceeded):
                saved = budget._read()
                if budget.provider_limit_reached(saved):
                    quota_blocked = saved

    try:
        apif_report.update(budget.describe())
        saved = budget._read()
        if budget.drop_blocked(saved):
            quota_blocked = saved
            try:
                budget.check_drop_block()
            except QuotaRecheckFailed as exc:
                if "QUOTA_RECHECK_FAILED" not in apif_report.get("reason_codes", ()):
                    _failed(apif_report, "status", exc)
            except QuotaExceeded:
                pass
        if initial is not None:
            if initial["limit_source"] != "fallback" and saved["limit_day"] < initial["limit_day"]:
                apif_report["quota_limit_drop"] = {
                    "previous": initial["limit_day"],
                    "current": saved["limit_day"],
                }
            if quota_blocked is not None:
                blocked = {key: quota_blocked[key] for key in ("used", "limit_day")}
                initial_used = initial["used"] if saved["date_utc"] == initial["date_utc"] else 0
                if (
                    apif_report["requests"] > 0
                    or saved["used"] - initial_used > apif_report["status_requests"]
                ):
                    blocked["partial"] = True
                apif_report["quota_blocked"] = blocked
    except ValueError:
        pass  # The collection already records a quota failure; never invent a fresh budget.

    for provider in ("fdorg", "apif"):
        try:
            reports[provider]["alias_candidates"] = write_candidates(
                provider, database, raw, captures[provider], state / "alias_candidates"
            )
        except Exception as exc:
            _failed(reports[provider], "alias verification", exc)
        after = league_counts(database, provider)
        reports[provider]["cups"] = {
            league: dict(
                matches_after=after.get(league, {}).get("matches", 0),
                results_after=after.get(league, {}).get("results", 0),
                matches_added=after.get(league, {}).get("matches", 0)
                - cup_before[provider].get(league, {}).get("matches", 0),
                results_added=after.get(league, {}).get("results", 0)
                - cup_before[provider].get(league, {}).get("results", 0),
            )
            for league in sorted(CUP_LEAGUES[provider])
        }
    update_missed_dates(
        database.parent, now, attempted_dates=attempted_dates, failed_dates=failed_dates
    )
    return reports
