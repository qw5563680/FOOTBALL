"""Durable UTC daily request budget; reserve before dispatch, including failed GETs."""

import json
import os
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock

from zucai.apif_budget import normalize_quota
from zucai.sources.base import _atomic_write

try:  # POSIX only. The Windows collection machine imports this module but never spends quota.
    import fcntl
except ImportError:  # pragma: no cover - exercised by blocking the module in tests
    fcntl = None


class QuotaExceeded(ValueError):
    pass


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

    def _read(self):
        today = self.now().astimezone(UTC).date().isoformat()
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
            self.provider_limit_reached(q)
            and q.get("recovery_status_date_utc") != q["date_utc"]
            and (self.daily_cap is None or q["used"] < self.daily_cap)
        )

    def before_request(self, *, recovery_status=False):
        with self.locked():
            q = self._read()
            remaining = self._remaining(q)
            if recovery_status:
                if not self.recovery_status_due(q):
                    raise QuotaExceeded("API-Football 本次不可查询恢复配额")
                q["recovery_status_date_utc"] = q["date_utc"]
            else:
                if self.reserve >= q["limit_day"] and not self.provider_limit_reached(q):
                    raise ValueError("--reserve 须小于 limit_day")
                cap = min(self.daily_cap or q["limit_day"], q["limit_day"])
                if remaining <= self.reserve or q["used"] >= cap:
                    self.remaining = remaining
                    raise QuotaExceeded(
                        f"API-Football 剩余配额 {remaining} <= reserve {self.reserve}，"
                        f"或本地日请求已达 {cap}；已停止，已完成部分保留"
                    )
            q["used"] += 1
            q["remaining"] = max(0, remaining - 1)
            self._write(q)

    def _observe_headers(self, q, headers):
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
            q["observed_utc"] = self.now().astimezone(UTC).isoformat()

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

    def observe(self, headers):
        with self.locked():
            q = self._read()
            self._observe_headers(q, headers)
            self._write(q)

    def observe_status(self, doc, headers, *, recovery=False):
        """Headers win; /status fills plan/current and a missing daily-limit header."""
        with self.locked():
            q = self._read()
            try:
                if recovery:
                    self._observe_headers(q, headers)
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
                q.update(
                    plan=plan, current=current, observed_utc=self.now().astimezone(UTC).isoformat()
                )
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
                self._write(q)
            except (ValueError, TypeError, KeyError):
                raise ValueError("API-Football status 配额结构无效") from None

    def record_status_billing(self, free, evidence):
        with self.locked():
            q = self._read()
            q.update(
                status_free=free,
                status_evidence=evidence,
                status_checked_utc=self.now().astimezone(UTC).isoformat(),
            )
            self._write(q)
