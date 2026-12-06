"""Durable UTC daily request budget; reserve before dispatch, including failed GETs."""

import json
import os
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock

from zucai.apif_budget import MAX_DROP_RECHECKS, normalize_quota, utc_stamp
from zucai.sources.base import _atomic_write

try:  # POSIX only. The Windows collection machine imports this module but never spends quota.
    import fcntl
except ImportError:  # pragma: no cover - exercised by blocking the module in tests
    fcntl = None


class QuotaExceeded(ValueError):
    pass


class QuotaRecheckFailed(QuotaExceeded):
    """The lowered daily limit could not be verified for this batch."""


class DailyQuota:
    def __init__(
        self, path="data/api_football_quota.json", reserve=10, *, now=None, daily_cap=None
    ):
        if type(reserve) is not int or reserve < 0:
            raise ValueError("--reserve 须为非负整数且小于 limit_day")
        cap = (
            daily_cap if daily_cap is not None else (os.environ.get("ZUCAI_APIF_DAILY_CAP") or None)
        )
        if isinstance(cap, str) and cap.isascii() and cap.isdecimal():
            cap = int(cap)
        if cap is not None and (type(cap) is not int or cap < 1):
            raise ValueError("ZUCAI_APIF_DAILY_CAP 须为正整数")
        self.daily_cap = cap
        self.path = Path(path)
        self.reserve = reserve
        self.now = now or (lambda: datetime.now(UTC))
        self.remaining = None
        self._locked = False
        self._mutex = RLock()

    @contextmanager
    def locked(self):
        with self._mutex:
            if self._locked:
                yield
                return
            if fcntl is None:
                # Never spend the paid quota without the cross-process lock.
                raise RuntimeError("API-Football 日配额锁只支持 Linux 运行器，本机不能发起请求")
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.with_suffix(self.path.suffix + ".lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                self._locked = True
                try:
                    yield
                finally:
                    self._locked = False
                    fcntl.flock(lock, fcntl.LOCK_UN)

    def _read(self, at=None):
        today = (at or self.now()).astimezone(UTC).date().isoformat()
        try:
            saved = (
                json.loads(self.path.read_bytes())
                if self.path.exists()
                else dict(date_utc=today, used=0, remaining=None)
            )
            q = normalize_quota(saved)
        except (ValueError, TypeError):
            raise ValueError("配额文件损坏，拒绝重新假定完整预算") from None
        if q["date_utc"] > today:
            raise ValueError("配额日期晚于当前 UTC 日期")
        if q["date_utc"] != today:
            q.update(date_utc=today, used=0, remaining=None, current=None)
            q.pop("quota_drop_recheck", None)
        elif (
            "quota_drop_recheck" not in q
            and q["limit_source"] == "header"
            and q["used"] > q["limit_day"]
            and (q["remaining"] or 0) > 0
            and q.get("recovery_status_date_utc") != today
            and q["observed_utc"] is not None
            and utc_stamp(q["observed_utc"]).date().isoformat() == today
        ):
            # An older header reports quota left while local usage already exceeds its limit.
            self._note_drop(q, None, q["limit_day"], q["remaining"], q["observed_utc"], None)
        return q

    @staticmethod
    def _remaining(q):
        return q["remaining"] if q["remaining"] is not None else max(0, q["limit_day"] - q["used"])

    def _write(self, q):
        q = normalize_quota(q)
        _atomic_write(self.path, json.dumps(q, ensure_ascii=False).encode())
        self.remaining = self._remaining(q)

    def describe(self):
        q = self._read()
        return dict(
            plan=q["plan"],
            limit_day=q["limit_day"],
            current=q["current"],
            remaining_quota=self._remaining(q),
            quota_fallback=q["limit_source"] == "fallback",
            local_daily_cap=min(self.daily_cap or q["limit_day"], q["limit_day"]),
        )

    @staticmethod
    def provider_limit_reached(q):
        return q["limit_source"] != "fallback" and q["used"] >= q["limit_day"]

    def recovery_status_due(self, q):
        return (
            not self.drop_blocked(q)
            and self.provider_limit_reached(q)
            and q.get("recovery_status_date_utc") != q["date_utc"]
            and (self.daily_cap is None or q["used"] < self.daily_cap)
        )

    @staticmethod
    def drop_blocked(q):
        return q.get("quota_drop_recheck", {}).get("active", False)

    @staticmethod
    def _raise_drop_block(q):
        if not DailyQuota.drop_blocked(q):
            return
        events = q["quota_drop_recheck"]["events"]
        if events and events[-1]["outcome"] == "status_failed":
            raise QuotaRecheckFailed("API-Football 配额复核失败，已停止本班")
        raise QuotaExceeded("API-Football 接口额度下降，已停止采集")

    def check_drop_block(self):
        self._raise_drop_block(self._read())

    def drop_recheck_due(self, q, run_id):
        state = q.get("quota_drop_recheck")
        return bool(
            state
            and state["active"]
            and len(state["events"]) < MAX_DROP_RECHECKS
            and all(event["run_id"] != run_id for event in state["events"])
            and (self.daily_cap is None or q["used"] < self.daily_cap)
        )

    def recheck_count(self, run_id):
        events = self._read().get("quota_drop_recheck", {}).get("events", [])
        return sum(event["run_id"] == run_id for event in events)

    @staticmethod
    def _note_drop(q, previous, new, remaining, detected, raw_sha256):
        state = q.setdefault("quota_drop_recheck", {"date_utc": q["date_utc"], "events": []})
        state["active"] = True
        state["incident"] = {
            "detected_utc": detected,
            "previous_limit_day": previous,
            "header_limit_day": new,
            "header_remaining": remaining,
            "local_used": q["used"],
            "header_sha256": raw_sha256,
        }

    def before_request(
        self, *, recovery_status=False, recheck_run_id=None, charge=1, remaining_after=0
    ):
        if (
            type(charge) is not int
            or charge < 1
            or (type(remaining_after) is not int or remaining_after < 0)
        ):
            raise ValueError("请求扣费及预留须为有效整数")
        if (recovery_status or recheck_run_id is not None) and (charge != 1 or remaining_after):
            raise ValueError("配额核对仍按单次请求")
        with self.locked():
            at = self.now().astimezone(UTC)
            q = self._read(at)
            remaining = self._remaining(q)
            if recheck_run_id is not None:
                if not self.drop_recheck_due(q, recheck_run_id):
                    raise QuotaExceeded("API-Football 本班不可再次复核配额")
                state = q["quota_drop_recheck"]
                state["events"].append(
                    {
                        **state["incident"],
                        "run_id": recheck_run_id,
                        "at_utc": at.isoformat(),
                        "outcome": "checking",
                        "plan": None,
                        "limit_day": None,
                        "current": None,
                        "status_sha256": None,
                        "failure_reason": None,
                    }
                )
            elif recovery_status:
                if not self.recovery_status_due(q):
                    raise QuotaExceeded("API-Football 本次不可查询恢复配额")
                q["recovery_status_date_utc"] = q["date_utc"]
            else:
                self._raise_drop_block(q)
                if self.reserve >= q["limit_day"] and not self.provider_limit_reached(q):
                    raise ValueError("--reserve 须小于 limit_day")
                cap = min(self.daily_cap or q["limit_day"], q["limit_day"])
                minimum = max(self.reserve, remaining_after)
                if remaining - charge < minimum or q["used"] + charge > cap:
                    self.remaining = remaining
                    if remaining_after:
                        raise QuotaExceeded(
                            f"剩余配额 {remaining}，本次扣费 {charge}，须预留 {minimum}；"
                            f"本地日上限 {cap}，已用 {q['used']}，已停止"
                        )
                    raise QuotaExceeded(
                        f"API-Football 剩余配额 {remaining} <= reserve {self.reserve}，"
                        f"或本地日请求已达 {cap}；已停止，已完成部分保留"
                    )
            q["used"] += charge
            q["remaining"] = max(0, remaining - charge)
            self._write(q)

    def _observe_headers(self, q, headers, at):
        seen = {k.lower(): v for k, v in headers.items()}
        for field, header in (("limit_day", "limit"), ("remaining", "remaining")):
            value = self._daily_header(seen, header)
            if value is not None:
                if field == "limit_day":
                    if value != q["limit_day"]:
                        q.update(
                            current=None,
                            plan=None,
                            status_free=None,
                            status_checked_utc=None,
                            status_evidence=[],
                        )
                    q["limit_source"] = "header"
                q[field] = value
        if "x-ratelimit-requests-limit" in seen and "x-ratelimit-requests-remaining" not in seen:
            q["remaining"] = min(self._remaining(q), max(0, q["limit_day"] - q["used"]))
        if any(k in seen for k in ("x-ratelimit-requests-limit", "x-ratelimit-requests-remaining")):
            q["observed_utc"] = at.isoformat()

    @staticmethod
    def _daily_header(headers, name):
        value = headers.get("x-ratelimit-requests-" + name)
        if value is not None:
            if not isinstance(value, str) or not value.isascii() or not value.isdecimal():
                raise ValueError("API-Football 每日配额响应头无效")
            return int(value)

    def validate_recovery_headers(self, headers):
        seen = {k.lower(): v for k, v in headers.items()}
        limit = self._daily_header(seen, "limit")
        remaining = self._daily_header(seen, "remaining")
        if limit is not None and (limit == 0 or remaining is not None and remaining > limit):
            raise ValueError("API-Football 每日配额响应头无效")

    def observe(self, headers, *, raw_sha256=None, drop_only=False):
        with self.locked():
            at = self.now().astimezone(UTC)
            q = self._read(at)
            previous = q["limit_day"]
            seen = {key.lower(): value for key, value in headers.items()}
            limit = self._daily_header(seen, "limit")
            dropped = limit is not None and limit < previous and q["used"] >= limit
            if drop_only and not dropped:
                return False
            self._observe_headers(q, headers, at)
            if dropped and not self.drop_blocked(q):
                self._note_drop(
                    q,
                    previous,
                    limit,
                    self._daily_header(seen, "remaining"),
                    q["observed_utc"],
                    raw_sha256,
                )
            self._write(q)
            return dropped

    def observe_status(
        self, doc, headers, *, recovery=False, recheck_run_id=None, status_sha256=None
    ):
        """Headers win; /status fills plan/current and a missing daily-limit header."""
        with self.locked():
            at = self.now().astimezone(UTC)
            q = self._read(at)
            try:
                if recheck_run_id is not None and not self._pending_recheck(q, recheck_run_id):
                    return False  # UTC rolled over while the provider response was in flight.
                if recovery:
                    self._observe_headers(q, headers, at)
                response = doc["response"]
                subscription = response["subscription"]
                plan = subscription["plan"]
                current = response["requests"]["current"]
                limit = response["requests"]["limit_day"]
                if (
                    type(limit) is not int
                    or limit < 1
                    or type(current) is not int
                    or not 0 <= current <= limit
                    or recovery
                    and plan is None
                ):
                    raise ValueError
                # A current counter belongs to its own limit; never combine different plans.
                if "x-ratelimit-requests-limit" in headers and limit != q["limit_day"]:
                    raise ValueError
                if (
                    recovery
                    and "x-ratelimit-requests-remaining" in headers
                    and q["remaining"] > limit
                ):
                    raise ValueError
                if plan != q["plan"] or limit != q["limit_day"]:
                    q.update(status_free=None, status_checked_utc=None, status_evidence=[])
                if "x-ratelimit-requests-limit" not in headers:
                    q.update(limit_day=limit, limit_source="status")
                q.update(plan=plan, current=current, observed_utc=at.isoformat())
                try:
                    expiry = datetime.fromisoformat(subscription.get("end"))
                    if expiry.utcoffset() is not None:
                        q.update(
                            subscription_expires_utc=expiry.astimezone(UTC).isoformat(),
                            subscription_observed_utc=q["observed_utc"],
                        )
                except (TypeError, ValueError, OverflowError):
                    pass  # A missing optional expiry does not invalidate the quota observation.
                status_remaining = max(0, q["limit_day"] - current)
                # The body supplies remaining when there is no daily remaining header.
                q["remaining"] = (
                    min(q["remaining"], status_remaining)
                    if "x-ratelimit-requests-remaining" in headers
                    else status_remaining
                )
                if recheck_run_id is not None:
                    restored = limit > q["used"]
                    q["quota_drop_recheck"]["active"] = not restored
                    self._pending_recheck(q, recheck_run_id).update(
                        at_utc=at.isoformat(),
                        outcome="restored" if restored else "confirmed_drop",
                        plan=plan,
                        limit_day=limit,
                        current=current,
                        status_sha256=status_sha256,
                    )
                self._write(q)
                if recheck_run_id is not None:
                    return restored
            except (ValueError, TypeError, KeyError):
                raise ValueError("API-Football status 配额结构无效") from None

    @staticmethod
    def _pending_recheck(q, run_id):
        events = q.get("quota_drop_recheck", {}).get("events", [])
        if events and events[-1]["run_id"] == run_id and events[-1]["outcome"] == "checking":
            return events[-1]
        return None

    def fail_drop_recheck(self, run_id, reason, status_sha256):
        with self.locked():
            at = self.now().astimezone(UTC)
            q = self._read(at)
            if event := self._pending_recheck(q, run_id):
                event.update(
                    at_utc=at.isoformat(),
                    outcome="status_failed",
                    failure_reason=reason,
                    status_sha256=status_sha256,
                )
                self._write(q)

    def record_status_billing(self, free, evidence):
        with self.locked():
            q = self._read()
            q.update(
                status_free=free,
                status_evidence=evidence,
                status_checked_utc=self.now().astimezone(UTC).isoformat(),
            )
            self._write(q)
