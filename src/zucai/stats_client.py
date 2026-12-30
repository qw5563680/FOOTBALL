"""T32-only request pacing; normal collection and /status keep their existing policy."""

import time
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from zucai.sources.api_common import LocalValidationError
from zucai.sources.api_football import API, ApiFootball
from zucai.sources.apif_quota import QuotaExceeded
from zucai.sources.apif_stats import instant
from zucai.stats_scope import (
    DETAILS,
    INJURY_INDEX_SEASONS,
    LEGACY_DETAIL_LEAGUES,
    LEGACY_INJURY_LEAGUES,
    TECHNICAL_LEAGUES,
    unsupported_reason,
)

# Existing experimental/prematch readers retain their old scopes.
ALLOWED_LEAGUES = LEGACY_DETAIL_LEAGUES
INJURY_LEAGUES = LEGACY_INJURY_LEAGUES
PEOPLE_ENDPOINTS = ("coachs", "transfers", "players/squads")
PEOPLE_PROBE_LIMIT = 38


BATCH_RESERVE = 1000


class StatsStopped(ValueError):
    """Stop this batch, preserving completed observations and charged requests."""


class LineupWindowMissed(ValueError):
    """Do not charge a request after a wait has passed the pregame window."""


class MinutePacer:
    def __init__(self, now, sleep, *, minimum_seconds=1):
        self.now, self.sleep = now, sleep
        self.minimum = timedelta(seconds=minimum_seconds)
        self.last = None
        self.next_minute = None
        self.preflight = None

    def wait(self):
        now = self.now()
        due = max(
            self.last + self.minimum if self.last else now,
            self.next_minute or now,
        )
        if due > now:
            self.sleep((due - now).total_seconds())
        self.last = self.now()
        if self.preflight is not None:
            self.preflight(self.last)
            # Preflight may list Release assets before a checkpoint's first request.
            self.last = self.now()

    def observe(self, headers):
        for key in ("x-ratelimit-limit", "x-ratelimit-remaining"):
            if key in headers and (
                not isinstance(headers[key], str)
                or not headers[key].isascii()
                or not headers[key].isdecimal()
            ):
                raise ValueError("技术数据分钟配额头无效")
        if "x-ratelimit-remaining" in headers and int(headers["x-ratelimit-remaining"]) <= 20:
            self.next_minute = self.now().replace(second=0, microsecond=0) + timedelta(minutes=1)


class StatsClient(ApiFootball):
    def __init__(
        self,
        *,
        max_requests=7000,
        daily_reserve=300,
        now=None,
        sleep=None,
        people_probe=False,
        **kwargs,
    ):
        if type(max_requests) is not int or not 1 <= max_requests <= 7000:
            raise ValueError("max_requests 必须为 1–7000")
        if type(daily_reserve) is not int or daily_reserve < 300:
            raise ValueError("日常预留至少 300")
        if people_probe:
            from zucai.cloud_probe import require_probe_actions

            require_probe_actions()
        super().__init__(**kwargs)
        self.now = now or (lambda: datetime.now(UTC))
        self.quota.now = self.now
        self.limiter = MinutePacer(
            self.now, sleep or time.sleep, minimum_seconds=6.1 if people_probe else 1
        )
        self.max_requests = min(max_requests, PEOPLE_PROBE_LIMIT) if people_probe else max_requests
        self.daily_reserve = daily_reserve
        self.people_probe = people_probe
        self.batch_preflight = None
        self._quota_recheck_in_progress = False
        self.stopped = None
        self.last_http = None
        self.session.hooks.setdefault("response", []).append(self._observe_response)

    def fetch_finished_fixtures(self, fixture_ids, *, confirmed_charge):
        """Request one reviewed bundle, keeping the normal pacer and durable quota lock."""
        from zucai.fixture_batch import batch_parameters

        if self.people_probe or type(confirmed_charge) is not int or not 1 <= confirmed_charge < 20:
            raise ValueError("批量技术数据只接受已核实的扣费")
        params = batch_parameters(fixture_ids)
        if self.stopped or self.request_count >= self.max_requests:
            raise StatsStopped(self.stopped or "已达 max_requests，本批停止")
        self.last_http = None
        previous = self.limiter.preflight

        def preflight(now):
            if previous is not None:
                previous(now)
            if self.batch_preflight is not None:
                self.batch_preflight(now)

        self.limiter.preflight = preflight
        try:
            return self._request(
                API + "/fixtures?" + urlencode(params),
                name="stats-fixture-batch",
                charge=confirmed_charge,
                remaining_after=BATCH_RESERVE,
            )
        except QuotaExceeded as exc:
            raise StatsStopped(str(exc)) from exc
        finally:
            self.limiter.preflight = previous
            if self.stopped:
                raise StatsStopped(self.stopped)

    def fetch_people(self, endpoint, *, team_id):
        if not self.people_probe or endpoint not in PEOPLE_ENDPOINTS or type(team_id) is not int:
            raise ValueError("教练、转会及球队名单仅允许在 people probe 中请求")
        if team_id < 1:
            raise ValueError("people probe 球队编号须为正整数")
        if self.stopped or self.request_count >= self.max_requests:
            raise StatsStopped(self.stopped or "已达 people probe 请求上限")
        return self._request(
            API + "/" + endpoint + "?" + urlencode({"team": team_id}),
            name="people-" + endpoint.replace("/", "-"),
        )

    def fetch_people_tail(self, endpoint, *, team_id, page=1):
        """The tail installs its own cutoff and reserve check before each HTTP request."""
        if self.people_probe or self.batch_preflight is None or endpoint not in PEOPLE_ENDPOINTS:
            raise ValueError("球队资料采集只允许在日报后的技术补采中请求")
        if type(team_id) is not int or team_id < 1 or type(page) is not int or not 1 <= page <= 5:
            raise ValueError("球队资料请求编号或页码无效")
        params = {"team": team_id}
        if page != 1:
            params["page"] = page
        return self._fetch_tail(endpoint, params, "people-" + endpoint.replace("/", "-"))

    def fetch_half_statistics(self, fixture_id):
        from zucai.stats_halves import HALVES_RESERVE

        if self.people_probe or self.batch_preflight is None:
            raise ValueError("半场统计只允许在日报后的技术补采中请求")
        if type(fixture_id) is not int or fixture_id < 1:
            raise ValueError("半场统计比赛编号无效")
        return self._fetch_tail(
            "fixtures/statistics",
            {"fixture": fixture_id, "half": "true"},
            "stats-statistics-half",
            remaining_after=HALVES_RESERVE,
        )

    def _fetch_tail(self, endpoint, params, name, *, remaining_after=0):
        self.last_http = None
        previous = self.limiter.preflight

        def preflight(now):
            if previous is not None:
                previous(now)
            self.batch_preflight(now)

        self.limiter.preflight = preflight
        try:
            with self.quota.locked():
                self.quota.check_drop_block()
                if self.stopped or self.request_count >= self.max_requests:
                    raise StatsStopped(self.stopped or "已达 max_requests，本批停止")
                return self._request(
                    API + "/" + endpoint + "?" + urlencode(params),
                    name=name,
                    remaining_after=remaining_after,
                )
        except QuotaExceeded as exc:
            raise StatsStopped(str(exc)) from exc
        finally:
            self.limiter.preflight = previous
            if self.stopped:
                raise StatsStopped(self.stopped)

    def _observe_response(self, response, *args, **kwargs):
        # Observe transport status even when HTML/unsafe JSON cannot be archived.
        # The inherited adapter still owns safe raw persistence and daily quota headers.
        if not self._quota_recheck_in_progress:
            self.last_http = response.status_code
        try:
            self.limiter.observe({k.lower(): v for k, v in response.headers.items()})
        except ValueError:
            if not self._quota_recheck_in_progress:
                self.stopped = "技术数据分钟配额头无效，本批停止"
        if not self._quota_recheck_in_progress and response.status_code == 429:
            self.stopped = "HTTP 429，立即停止本批"

    def _can_recheck_quota_drop(self):
        return (
            super()._can_recheck_quota_drop()
            and self.stopped is None
            and self.request_count < self.max_requests
        )

    def recheck_quota_drop(self):
        # The status endpoint has no lineup window; the following data request still does.
        preflight = self.limiter.preflight
        self.limiter.preflight = None
        self._quota_recheck_in_progress = True
        try:
            return super().recheck_quota_drop()
        finally:
            self._quota_recheck_in_progress = False
            self.limiter.preflight = preflight

    def fetch(
        self,
        endpoint,
        *,
        league_id,
        season,
        fixture_id=None,
        kickoff_utc=None,
        injury_index=False,
        pregame=False,
    ):
        if (
            type(league_id) is not int
            or league_id not in TECHNICAL_LEAGUES
            or type(season) is not int
            or not 2022 <= season <= self.now().year + 1
        ):
            raise ValueError("技术请求联赛季超出允许范围")
        pregame = pregame or kickoff_utc is not None
        if pregame and endpoint != "lineups":
            raise ValueError("赛前窗口仅用于 lineups")
        if injury_index:
            if (
                endpoint != "fixtures"
                or fixture_id is not None
                or season not in INJURY_INDEX_SEASONS.get(league_id, ())
                or season > self.now().year
                or self.batch_preflight is None
            ):
                raise LocalValidationError("伤停对照索引仅用于已批准范围的日报后补采")
            params, resource = {"league": str(league_id), "season": str(season)}, endpoint
        elif endpoint == "fixtures":
            params = self.index_scope(league_id=league_id, season=season)
            resource = endpoint
        elif endpoint == "injuries":
            if reason := unsupported_reason(league_id, season, endpoint):
                raise ValueError(reason)
            params, resource = {"league": str(league_id), "season": str(season)}, endpoint
        elif (
            endpoint in DETAILS
            and str(fixture_id).isascii()
            and str(fixture_id).isdecimal()
            and int(fixture_id) > 0
        ):
            # The scheduler already applies established T30 exclusions to the old detail routes.
            if (
                not pregame
                and league_id not in ALLOWED_LEAGUES
                and (reason := unsupported_reason(league_id, season, endpoint))
            ):
                raise ValueError(reason)
            params, resource = {"fixture": str(fixture_id)}, "fixtures/" + endpoint
        else:
            raise ValueError("技术请求端点或 fixture ID 超出允许范围")
        if self.stopped:
            raise StatsStopped(self.stopped)
        if self.request_count >= self.max_requests:
            raise StatsStopped("已达 max_requests，本批停止")
        self.last_http = None
        inherited_preflight = self.limiter.preflight
        batch_preflight = self.batch_preflight if endpoint in DETAILS or injury_index else None
        kickoff = instant(kickoff_utc) if kickoff_utc is not None else None

        def preflight(now):
            if inherited_preflight is not None:
                inherited_preflight(now)
            if batch_preflight is not None:
                batch_preflight(now)
            if kickoff is not None and not 30 <= (kickoff - now).total_seconds() / 60 <= 60:
                raise LineupWindowMissed("请求前已不在开球前 60–30 分钟窗口")

        self.limiter.preflight = preflight
        try:
            with self.quota.locked():
                self.recheck_quota_drop()
                self.quota.check_drop_block()
                if self.request_count >= self.max_requests:
                    raise StatsStopped("已达 max_requests，本批停止")
                remaining = self.quota.describe()["remaining_quota"]
                if remaining <= self.quota.reserve + self.daily_reserve:
                    raise StatsStopped("剩余配额不足 reserve + 日常预留 300，本批停止")
                return self._request(
                    API + "/" + resource + "?" + urlencode(params), name="stats-" + endpoint
                )
        except QuotaExceeded as exc:
            raise StatsStopped(str(exc)) from exc
        finally:
            self.limiter.preflight = inherited_preflight
            if self.stopped:
                raise StatsStopped(self.stopped)
