"""Post-digest half statistics. One latest observation per API-Football fixture."""

import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import NamedTuple

from sqlalchemy import func, select

from zucai.db import get_engine, session_scope
from zucai.league_registry import provider_entries
from zucai.models import Match, MatchStat
from zucai.sources.apif_stats import (
    STAT_TYPES,
    envelope,
    fixture_identity,
    instant,
    parse_half_statistics,
)
from zucai.sources.sporttery import BEIJING
from zucai.stats_archive import validate_asset
from zucai.stats_client import StatsStopped
from zucai.stats_failures import add_issue
from zucai.stats_match_identity import linked_completed_matches
from zucai.stats_schedule import _detail_fixtures
from zucai.stats_scope import TECHNICAL_LEAGUES
from zucai.stats_tail import TailPaused

COLLECT_HALVES = True
HALVES_RESERVE = 2500
MAX_CONSECUTIVE_ERRORS = 20
DIRECTORY = "state/half_statistics"
MATURE = timedelta(days=14)
RETRY = timedelta(days=7)
OUTCOMES = ("ok", "none", "refused", "error")
# Count a mismatch on each side separately.
MAX_MISMATCHED = 3
# How rows were refused while a single such item cost the whole match.
OLD_REFUSAL = " 上下半场相加不等于全场"
SIDES = (("home", "1h"), ("home", "2h"), ("away", "1h"), ("away", "2h"))


class HalfRow(NamedTuple):
    fixture: int
    league: int
    season: int
    home: int
    away: int
    kickoff: str
    outcome: str
    attempts: int
    captured: str
    sha256: str | None
    location: str | None
    home_first: list
    home_second: list
    away_first: list
    away_second: list
    reason: str

    @property
    def month(self):
        return self.kickoff[:7]

    @property
    def scope(self):
        return self.league, self.season

    @property
    def mature(self):
        return self.attempts >= 2 or instant(self.captured) - instant(self.kickoff) >= MATURE

    def due(self, now):
        if self.outcome == "ok" or now < instant(self.captured) + RETRY:
            return False
        if self.outcome == "error":
            return self.attempts < 3
        return not self.mature

    def validate(self):
        if any(type(n) is not int or n <= 0 for n in self[:5]) or self.home == self.away:
            raise ValueError("半场统计比赛身份无效")
        if (
            self.outcome not in OUTCOMES
            or type(self.attempts) is not int
            or not 1 <= self.attempts <= 3
            or not isinstance(self.reason, str)
        ):
            raise ValueError("半场统计结果、次数或说明无效")
        for stamp in (self.kickoff, self.captured):
            if not isinstance(stamp, str) or not re.match(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T", stamp):
                raise ValueError("半场统计时间格式无效")
            if datetime.fromisoformat(stamp).utcoffset() != timedelta(0):
                raise ValueError("半场统计时间必须是 UTC")
        # A disconnect or unsafe response has no archive. Never invent a digest for it.
        if not (self.outcome == "error" and self.sha256 is None and self.location is None):
            if (
                not isinstance(self.sha256, str)
                or not re.fullmatch("[0-9a-f]{64}", self.sha256)
                or not isinstance(self.location, str)
                or not self.location.strip()
            ):
                raise ValueError("半场统计原件哈希或位置无效")
        size = len(STAT_TYPES) if self.outcome == "ok" else 0
        for vector in self[11:15]:
            if not isinstance(vector, list) or len(vector) != size:
                raise ValueError("半场统计项数无效")
            for value in vector:
                if (
                    value is not None
                    and type(value) is not int
                    and not (
                        type(value) is float and math.isfinite(value) and not value.is_integer()
                    )
                ):
                    raise ValueError("半场统计数值无效")


def read_halves(folder):
    rows = {}
    if folder.is_symlink():
        raise ValueError("半场统计目录不允许符号链接")
    for path in sorted(folder.glob("*")):
        if path.is_symlink() or not path.is_file():
            raise ValueError("半场统计文件路径无效")
        if path.name == "packages.json":
            continue
        if not re.fullmatch(r"[0-9]{4}-(?:0[1-9]|1[0-2])\.jsonl", path.name):
            raise ValueError("半场统计文件名无效")
        previous = 0
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                values = json.loads(line)
                if not isinstance(values, list) or len(values) != len(HalfRow._fields):
                    raise ValueError("半场统计列数无效")
                row = HalfRow(*values)
                row.validate()
                if row.month != path.stem or row.fixture in rows or row.fixture <= previous:
                    raise ValueError("半场统计月份不符、比赛重复或顺序错误")
                rows[row.fixture] = row
                previous = row.fixture
    return rows


def _encode(value):
    return (
        json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()


def _check_package(package):
    validate_asset(package)
    validate_asset(package.get("checksum_asset"))


class HalfStore:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.rows = read_halves(self.folder)
        self.changed = set()
        self.catalog = self.folder / "packages.json"
        self.packages = json.loads(self.catalog.read_bytes()) if self.catalog.exists() else []
        if not isinstance(self.packages, list):
            raise ValueError("半场统计原件包清单无效")
        for package in self.packages:
            _check_package(package)

    def record(self, row):
        row.validate()
        previous = self.rows.get(row.fixture)
        if row == previous:
            return
        if previous:
            self.changed.add(previous.month)
        self.changed.add(row.month)
        self.rows[row.fixture] = row

    def write(self, package, install):
        """Install the affected UTC months and their package list in one transaction."""
        months = defaultdict(list)
        for row in self.rows.values():
            if row.month in self.changed:
                months[row.month].append(row)
        changes = {
            self.folder / f"{month}.jsonl": b"".join(_encode(r) for r in sorted(months[month]))
            or None
            for month in self.changed
        }
        if package is not None:
            _check_package(package)
            changes[self.catalog] = _encode([*self.packages, package])
        if changes:
            install(changes)
            if package is not None:
                self.packages.append(package)
            self.changed.clear()


def _number(value):
    return int(value) if value is not None and value.is_integer() else value


def _parse(raw, fixture, captured):
    empty = ([], [], [], [])
    try:
        document = json.loads(raw)
        teams = envelope(document, "fixtures/statistics", {})
    except (ValueError, TypeError):
        return "error", empty, "响应不是有效 JSON 或回答不完整"
    if teams and (len(teams) != 2 or any(not isinstance(t.get("statistics"), list) for t in teams)):
        return "error", empty, "全场统计不完整"
    fields = [t.get(field) for t in teams for field in ("statistics_1h", "statistics_2h")]
    if any(field is not None for field in fields) and not all(
        isinstance(field, list) for field in fields
    ):
        return "error", empty, "半场统计不完整"
    mismatched = []
    try:
        parsed = parse_half_statistics(
            document, fixture=fixture, captured_utc=captured, mismatched=mismatched
        )
    except ValueError as exc:
        return "refused", empty, str(exc)
    except (KeyError, TypeError, AttributeError, OverflowError):
        return "error", empty, "半场统计结构不完整"
    names = "、".join(mismatched)
    if len(mismatched) > MAX_MISMATCHED:
        return "refused", empty, f"上下半场相加不等于全场的有 {len(mismatched)} 项：{names}"
    if not mismatched and not any(row["value"] is not None for row in parsed):
        return "none", empty, ""
    values = {(r["side"], r["period_basis"], r["stat_key"]): r["value"] for r in parsed}
    vectors = [
        [_number(values.get((side, half, key))) for key, _ in STAT_TYPES.values()]
        for side, half in SIDES
    ]
    return "ok", vectors, f"上下半场相加不等于全场，空着：{names}" if names else ""


def reread(store, read):
    """Recheck only legacy sum refusals, without changing their acquisition receipts."""
    counts = Counter()
    for row in list(store.rows.values()):
        if row.outcome != "refused" or not row.reason.endswith(OLD_REFUSAL):
            continue
        try:
            original = read(row.location)
        except OSError:
            original = None
        if original is None or hashlib.sha256(original[0]).hexdigest() != row.sha256:
            counts["unread"] += 1
            continue
        fixture = {
            "fixture": {"id": row.fixture, "date": row.kickoff, "status": {"short": "FT"}},
            "league": {"id": row.league, "season": row.season},
            "teams": {"home": {"id": row.home}, "away": {"id": row.away}},
        }
        outcome, vectors, reason = _parse(original[0], fixture, row.captured)
        store.record(
            row._replace(
                outcome=outcome,
                home_first=vectors[0],
                home_second=vectors[1],
                away_first=vectors[2],
                away_second=vectors[3],
                reason=reason,
            )
        )
        counts[outcome] += 1
    return dict(counts)


def observation(fixture, attempts, captured, sha256, location, *, raw=None, error=""):
    identity = fixture_identity(fixture)
    if error:
        outcome, vectors, reason = "error", ([], [], [], []), error
    else:
        outcome, vectors, reason = _parse(raw, fixture, captured)
    return HalfRow(
        int(identity["provider_fixture_id"]),
        identity["provider_league_id"],
        identity["season"],
        identity["home_provider_id"],
        identity["away_provider_id"],
        identity["kickoff_utc"].isoformat(),
        outcome,
        attempts,
        instant(captured).isoformat(),
        sha256,
        location,
        *vectors,
        reason,
    )


def eligible_fixtures(database, selection, now, *, through_id=None):
    """Use the same match identities as the detail queue, including proven linked results."""
    if through_id == 0:
        return []
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            full = (MatchStat.provider == "apif", MatchStat.endpoint == "statistics")
            # A later answer supersedes an earlier one whose way of ending was unknown.
            latest = (
                select(
                    MatchStat.provider_fixture_id.label("fixture"),
                    func.max(MatchStat.captured_utc).label("captured"),
                )
                .where(*full)
                .group_by(MatchStat.provider_fixture_id)
                .subquery()
            )
            valid = (
                select(MatchStat.provider_fixture_id)
                .join(
                    latest,
                    (MatchStat.provider_fixture_id == latest.c.fixture)
                    & (MatchStat.captured_utc == latest.c.captured),
                )
                .where(*full)
                .group_by(MatchStat.provider_fixture_id)
                .having(
                    func.min(MatchStat.period_basis) == "90",
                    func.max(MatchStat.period_basis) == "90",
                    func.count(MatchStat.value) > 0,
                )
            )
            if through_id is not None:
                # New full-time observations first become candidates on the next run.
                valid = valid.having(
                    func.min(MatchStat.id).filter(MatchStat.value.is_not(None)) <= through_id
                )
            eligible = set(session.scalars(valid))
            if not eligible:
                return []
            games = {match.match_id: match for match in session.scalars(select(Match))}
            linked = linked_completed_matches(session, games, as_of=now)
            # Domestic history (T197-2) waits for the owner's own decision on these requests.
            waiting = {
                int(code)
                for code, entry in provider_entries("apif").items()
                if entry.get("history_only")
            }
            chosen = dict(
                selection,
                leagues=sorted(TECHNICAL_LEAGUES.intersection(selection["leagues"]) - waiting),
            )
            fixtures = []
            for item in _detail_fixtures(session, games, chosen, linked):
                if (
                    item.fixture_id not in eligible
                    or item.season < 2024
                    or not item.finished
                    or item.kickoff >= now
                    or not item.context
                ):
                    continue
                context = item.context
                identity = fixture_identity(context)
                if (
                    identity["provider_fixture_id"] != item.fixture_id
                    or identity["provider_league_id"] != item.league_id
                    or identity["season"] != item.season
                ):
                    continue
                if item.direct and identity["status"] == "UNKNOWN":
                    context = dict(
                        context, fixture=dict(context["fixture"], status={"short": "FT"})
                    )
                elif identity["status"] != "FT":
                    continue
                fixtures.append(context)
            return sorted(
                fixtures,
                key=lambda f: (-instant(f["fixture"]["date"]).timestamp(), f["fixture"]["id"]),
            )
    finally:
        engine.dispose()


def _scope(fixture):
    return fixture["league"]["id"], fixture["league"]["season"]


def _stopped(counts):
    return counts["none"] >= 10 and counts.total() == counts["none"]


def _vote(counts, row, delta):
    if row.outcome == "ok" or row.mature:
        counts[row.scope][row.outcome] += delta


def _fetch(source, fixture, attempts, location):
    """Retain safe HTTP error bodies. A local stop before charging is not an attempt."""
    pages, before = len(source.pages), source.request_count
    error = ""
    stop = None
    try:
        source.fetch_half_statistics(fixture["fixture"]["id"])
    except TailPaused:
        raise
    except ValueError as exc:
        if source.request_count == before:
            raise
        if isinstance(exc, StatsStopped):
            stop = exc
        error = (
            f"HTTP {source.last_http}"
            if source.last_http and source.last_http != 200
            else "请求失败或响应无法安全归档"
        )
    if len(source.pages) == pages:
        return observation(
            fixture, attempts, source.now(), None, None, error=error or "缺少原件"
        ), stop
    path = source.pages[-1]
    meta = source.store.load_metadata(path)
    known = (fixture, attempts, meta["fetched_at_utc"], meta["sha256"], location(path))
    try:
        row = observation(*known, raw=path.read_bytes(), error=error)
        row.validate()
    except Exception as exc:
        # One answer nobody foresaw must not hold up every fixture behind it.
        row = observation(*known, error=f"程序没认出这份回答：{type(exc).__name__}")
    return row, stop


def collect_halves(store, fixtures, source, location, report, requests_by_day):
    """Yield after each completed fixture so publication failures escape the phase guard."""
    votes = defaultdict(Counter)
    for row in store.rows.values():
        _vote(votes, row, 1)
    scopes = {_scope(fixture) for fixture in fixtures}
    stopped = {key for key in scopes if _stopped(votes[key])}
    now = source.now()
    queue = [
        f
        for f in fixtures
        if _scope(f) not in stopped
        and ((prior := store.rows.get(f["fixture"]["id"])) is None or prior.due(now))
    ]
    pending = Counter(map(_scope, queue))
    counts = report["half_statistics"] = dict.fromkeys(("requests", *OUTCOMES), 0)
    counts["stopped_seasons"] = [list(key) for key in sorted(stopped)]
    counts["remaining"] = len(queue)
    consecutive_errors = 0
    for fixture in queue:
        scope = _scope(fixture)
        if scope in stopped:
            continue
        if source.quota.describe()["remaining_quota"] <= HALVES_RESERVE:
            raise TailPaused("halves_reserve")
        previous = store.rows.get(fixture["fixture"]["id"])
        before = source.request_count
        try:
            row, stop = _fetch(source, fixture, previous.attempts + 1 if previous else 1, location)
        finally:
            if charged := source.request_count - before:
                day = source.now().astimezone(BEIJING).date().isoformat()
                requests_by_day[day] += charged
                counts["requests"] += charged
        store.record(row)
        counts[row.outcome] += 1
        pending[scope] -= 1
        counts["remaining"] -= 1
        if previous:
            _vote(votes, previous, -1)
        _vote(votes, row, 1)
        if _stopped(votes[scope]):
            stopped.add(scope)
            counts["stopped_seasons"].append(list(scope))
            counts["remaining"] -= pending[scope]
        consecutive_errors = consecutive_errors + 1 if row.outcome == "error" else 0
        reached_limit = consecutive_errors == MAX_CONSECUTIVE_ERRORS
        if reached_limit:
            counts.update(stop_reason="consecutive_errors", consecutive_errors=consecutive_errors)
            add_issue(report, "apif", "statistics_half", "COLLECTION_FAILED")
        if stop:
            raise stop
        yield row
        if reached_limit:
            # Finish normally so the caller publishes the pending months and raw package.
            return
