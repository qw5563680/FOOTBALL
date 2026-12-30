"""Deterministic technical-data units, persisted retries, and snapshot coverage."""

import logging
import os
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from itertools import groupby, zip_longest
from pathlib import Path

from sqlalchemy import func, select, tuple_

from zucai.db import get_engine, session_scope
from zucai.league_registry import provider_config, provider_entries
from zucai.match_rounds import session_seasons
from zucai.models import ApifFixtureIndex, Match, Odds
from zucai.sources.api_football import APIF_INDEX_LEAGUE_IDS
from zucai.sources.apif_stats import instant
from zucai.sources.football_data import LEAGUES_PATH, read_json
from zucai.sources.sporttery import BEIJING
from zucai.stats_client import DETAILS
from zucai.stats_cursor import EMPTY_CIRCUIT_LIMIT as _EMPTY_CIRCUIT_LIMIT
from zucai.stats_cursor import cursor_files as cursor_files
from zucai.stats_cursor import empty_cursor as empty_cursor
from zucai.stats_cursor import load_cursor as load_cursor
from zucai.stats_cursor import save_cursor as save_cursor
from zucai.stats_direct import (
    direct_context,
    direct_league_id,
    direct_teams,
    technical_competitions,
)
from zucai.stats_direct import technical_season as _technical_season
from zucai.stats_failures import REASON_CODES, archive_failure_code, reason_label
from zucai.stats_link import CALENDAR_LEAGUES, provider_season
from zucai.stats_match_identity import (
    earlier_edition,
    linked_completed_matches,
    matches_provider_fixture,
    verified_match_groups,
)
from zucai.stats_scope import (
    TECHNICAL_LEAGUES,
    catalogue_same_calendar_year,
    catalogue_season_started,
    in_newest_started_season,
    unsupported_reason,
)

FD_CODES = ("E0", "E1", "SP1", "I1", "D1", "F1", "F2", "N1", "P1")
ORDER = ("index", "fd", *DETAILS, "injuries")
RECENT_WINDOW = timedelta(days=3)
EMPTY_CIRCUIT_REASON = "实测为空"
_OBSERVED_DENIAL = "T30 实测 unsupported；待人工复核"
_BATCH_EXCLUSIONS = {_OBSERVED_DENIAL, EMPTY_CIRCUIT_REASON, "目录标注不提供"}
_ERROR_REVIEW_LIMIT = 3
_ERROR_REVIEW_INTERVAL = timedelta(days=7)
_ERROR_REVIEW_MIGRATED = "fixture_error_review_migrated"
_LEGACY_RESPONSE_REJECTIONS = {
    "端点响应结构或所属联赛季不符；保留原件待核",
    "技术行解析或身份校验拒绝，详见审计",
    "批量回答的比赛编号、状态、开球或主客联赛季与已存记录不符",
}
LOG = logging.getLogger(__name__)


def _daily_reason_text(record):
    codes = record.get("reason_codes")
    if not isinstance(codes, list):
        return ""
    return "、".join(
        reason_label(code)
        for code in dict.fromkeys(
            code for code in codes if isinstance(code, str) and code in REASON_CODES
        )
    )


def daily_summary_lines(injuries, statistics):
    """Format the same per-stage evidence in the run summary and the digest."""
    lines = []
    if isinstance(injuries, dict):
        planned, ingested = injuries.get("planned"), injuries.get("ingested")
        if type(planned) is int and type(ingested) is int and 0 <= ingested <= planned:
            line = f"伤停：已采 {ingested}/{planned}"
            reasons = _daily_reason_text(injuries)
            if reasons:
                line += f"（{reasons}）"
            day = injuries.get("date_beijing")
            if isinstance(day, str):
                try:
                    line += f"，北京日期 {date.fromisoformat(day).isoformat()}"
                except ValueError:
                    pass  # Older or incomplete summaries may lack a usable date.
            lines.append(line + "。")
    if isinstance(statistics, dict):
        requests = statistics.get("requests")
        if type(requests) is int and requests >= 0:
            reasons = _daily_reason_text(statistics)
            line = f"本班请求 {requests} 次"
            if reasons:
                status = (
                    "撞上限" if "REQUEST_LIMIT_REACHED" in statistics["reason_codes"] else "不完整"
                )
                line = f"{status}（{reasons}），{line}"
            lines.append(f"统计：{line}。")
    return lines


def archive_failure_line(label, failure, when="这一班"):
    reason = reason_label(archive_failure_code(failure))
    return f"技术统计采集：{label} {when}技术数据一行没存上（原因：{reason}），下一班重试。"


def rejected_rows_line(label, report):
    return (
        f"技术统计采集：{label} 存上 {report['inserted']} 行、"
        f"挡在库外 {report['rejected_rows']} 行。"
    )


def write_daily_summary(report, *, fd_only=False):
    lines = daily_summary_lines(report.get("daily_injuries"), report.get("daily_statistics"))
    if report.get("mode") == "daily":
        label = "FD" if fd_only else "API-Football"
        if report.get("archive_failed"):
            lines.append(archive_failure_line(label, report))
        if report.get("rejected_rows"):
            lines.append(rejected_rows_line(label, report))
    if not lines:
        return
    for line in lines:
        LOG.info("%s", line)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        try:
            with Path(path).open("a", encoding="utf-8") as stream:
                stream.write(
                    "\n### 每日技术批次分项\n\n" + "\n".join(f"- {line}" for line in lines) + "\n"
                )
        except OSError:
            LOG.warning("每日技术批次分项摘要写入失败")


def plan(codes, seasons, endpoints, now):
    chosen = (endpoints or ",".join(ORDER)).split(",")
    if len(set(chosen)) != len(chosen) or not set(chosen) <= set(ORDER):
        raise ValueError("endpoints 仅限 index,fd,statistics,events,lineups,players,injuries")
    requested = codes.split(",") if codes else []
    if len(set(requested)) != len(requested):
        raise ValueError("leagues 不得重复")
    api = technical_competitions()
    fd = read_json(LEAGUES_PATH)
    if any(
        code not in FD_CODES and (not code.isdecimal() or int(code) not in TECHNICAL_LEAGUES)
        for code in requested
    ):
        raise ValueError("技术数据 leagues 超出允许范围")
    league_ids = (
        sorted({int(code) for code in requested if code.isdecimal()})
        if requested
        else sorted(TECHNICAL_LEAGUES)
    )
    fd_codes = [
        code
        for code in FD_CODES
        if not requested
        or code in requested
        or any(fd[code]["league"] == api[lid]["league"] for lid in league_ids)
    ]
    years = []
    for part in (seasons or f"2022-{now.year}").split(","):
        pair = part.split("-")
        if len(pair) not in (1, 2) or any(not v.isdecimal() for v in pair):
            raise ValueError("seasons 须为 2022 起的年份或年份范围")
        first, last = int(pair[0]), int(pair[-1])
        if not 2022 <= first <= last <= now.year + (league_ids == [98]):
            raise ValueError("seasons 超出已开始赛季范围")
        years.extend(range(first, last + 1))
    if len(set(years)) != len(years):
        raise ValueError("seasons 不得重复")
    selection = dict(
        leagues=league_ids,
        fd_codes=fd_codes,
        seasons=sorted(years),
        endpoints=[key for key in ORDER if key in chosen],
    )
    if not seasons and league_ids:
        as_of = instant(now)
        # The technical client accepts labels through the next calendar year.
        next_year = years[-1] + 1
        league_seasons = {
            str(league_id): [*years, next_year]
            for league_id in league_ids
            if catalogue_season_started(league_id, next_year, as_of)
            or (league_id == 98 and provider_season(as_of, league_id) == next_year)
        }
        if league_seasons:
            selection["league_seasons"] = league_seasons
    return selection


def _seasons(selection, league_id):
    return selection.get("league_seasons", {}).get(str(league_id), selection["seasons"])


def unit(endpoint, league_id, season, fixture_id="", *, league, phase="history", **extra):
    provider = "fd" if endpoint == "fd" else "apif"
    return dict(
        key=f"{provider}:{league_id}:{season}:{endpoint}:{fixture_id}:{phase}",
        provider=provider,
        endpoint=endpoint,
        league_id=league_id,
        league=league,
        season=season,
        fixture_id=str(fixture_id),
        phase=phase,
        **extra,
    )


def scope_key(row):
    return f"{row['league_id']}:{row['season']}:{row['endpoint']}"


def resume_units(items, cursor, enabled, *, daily=False, fixture_ordered=False):
    """Continue unfinished observations first without changing endpoint priority."""
    if fixture_ordered:
        yield from items
        return
    for _, group in groupby(items, key=lambda pair: pair[0]["endpoint"]):
        pairs = list(group)
        if enabled and daily:
            fresh, retries, complete = [], [], []
            for pair in pairs:
                old = cursor["records"].get(pair[0]["key"], {})
                if old.get("outcome") in {"ok", "unsupported", "missed"}:
                    complete.append(pair)
                    continue
                (retries if old.get("attempts", 0) else fresh).append(pair)
            retries.sort(
                key=lambda pair: cursor["records"][pair[0]["key"]].get("last_attempt_utc", "")
            )
            # Fresh fixtures arrive newest first. Interleave retained attempts so
            # a large history or a permanently empty page cannot monopolize a batch.
            for pair in zip_longest(fresh, retries):
                yield from (value for value in pair if value is not None)
            yield from complete
            continue
        if enabled:

            def pending(pair):
                old = cursor["records"].get(pair[0]["key"])
                return old is not None and old["outcome"] not in {"ok", "unsupported", "missed"}

            pairs.sort(key=lambda pair: not pending(pair))
        yield from pairs


def _error_review_unit(row):
    return (
        row.get("endpoint") in DETAILS
        and row.get("provider") == "apif"
        and row.get("phase") == "history"
        and bool(row.get("fixture_id"))
    )


def _has_error_receipt(entry):
    sha = entry.get("raw_sha256")
    location = entry.get("raw_location")
    return (
        isinstance(location, str)
        and bool(location)
        and isinstance(sha, str)
        and re.fullmatch(r"[0-9a-f]{64}", sha) is not None
    )


def _response_error_count(entry, cursor):
    if "response_errors" in entry:
        return entry["response_errors"]
    if cursor.get(_ERROR_REVIEW_MIGRATED):
        return 0
    # For the three established legacy cohorts, the retained answer and rejection
    # reason document the old counter. Attempts without that evidence cannot seed it.
    reason = entry.get("reason")
    if (
        entry.get("outcome") == "error"
        and isinstance(reason, str)
        and reason in _LEGACY_RESPONSE_REJECTIONS
        and entry.get("received") is True
        and entry.get("last_attempt_utc")
        and _error_review_unit(entry["unit"])
        and _has_error_receipt(entry)
    ):
        return entry["attempts"]
    return 0


def migrate_review_errors(cursor):
    """Materialize the counters supported by legacy retained replies before a tail run."""
    if not cursor.get(_ERROR_REVIEW_MIGRATED):
        for entry in cursor["records"].values():
            if "response_errors" not in entry and (count := _response_error_count(entry, cursor)):
                entry["response_errors"] = count
                entry["last_response_error_utc"] = entry["last_attempt_utc"]
        cursor[_ERROR_REVIEW_MIGRATED] = True


def _awaiting_error_review(entry, cursor):
    return (
        entry.get("outcome") == "error"
        and _response_error_count(entry, cursor) >= _ERROR_REVIEW_LIMIT
    )


def is_error_review(row, cursor):
    """Return whether a fixture is held for review, including when its retry is due."""
    return _error_review_unit(row) and _awaiting_error_review(
        cursor["records"].get(row["key"], {}), cursor
    )


def empty_reply(entry):
    """A period-only decision is not an empty endpoint observation."""
    return (
        entry.get("batch_empty", False)
        and entry.get("outcome") == "empty"
        and bool(entry.get("last_empty_utc"))
        and not entry.get("unit", {}).get("period_recheck")
    )


def due(row, cursor, now, *, daily=False, review_errors=False, retry_batch_empty=False):
    old = cursor["records"].get(row["key"], {})
    if row["phase"] == "pregame" and old.get("attempts", 0) > 0:
        return False
    if old.get("batch_empty") and not (retry_batch_empty and empty_reply(old)):
        return False
    if old.get("outcome") in {"ok", "unsupported", "missed"}:
        return False
    if review_errors and _error_review_unit(row) and _awaiting_error_review(old, cursor):
        return now >= instant(old["last_attempt_utc"]) + _ERROR_REVIEW_INTERVAL
    if old.get("empty_attempts", 0):
        if daily and row["phase"] == "history" and not old.get("batch_empty"):
            return now > instant(old["last_empty_utc"])
        if old["empty_attempts"] >= 3:
            return False
        if now < instant(old["last_empty_utc"]) + timedelta(days=7):
            return False
    return True


def _observe_empty_scope(cursor, row, now, response_empty):
    if row["endpoint"] not in DETAILS or row["phase"] != "history" or not row["fixture_id"]:
        return False
    circuits = cursor.setdefault("empty_circuits", {})
    key = scope_key(row)
    if circuits.get(key, {}).get("tripped_utc"):
        return False
    if not response_empty:
        circuits.pop(key, None)
        return False
    streak = circuits.setdefault(key, {"fixture_ids": []})
    if row["fixture_id"] in streak["fixture_ids"]:
        return False
    streak["fixture_ids"].append(row["fixture_id"])
    if len(streak["fixture_ids"]) == _EMPTY_CIRCUIT_LIMIT:
        streak["tripped_utc"] = now.isoformat()
        return True
    return False


def _record_response_error(entry, old, now, count, *, counted):
    if entry["outcome"] != "error":
        entry.pop("response_errors", None)
        entry.pop("last_response_error_utc", None)
        return
    entry["response_errors"] = count + int(counted)
    if counted:
        entry["last_response_error_utc"] = now.isoformat()
    elif count:
        entry["last_response_error_utc"] = old.get(
            "last_response_error_utc", old["last_attempt_utc"]
        )
        # Keep the last verified error and original, even if this attempt never
        # got an answer. The attempt timestamp still schedules the next retry.
        for key in ("reason", "raw_sha256", "raw_location", "http"):
            if key in old:
                entry[key] = old[key]
            else:
                entry.pop(key, None)


def record(
    cursor,
    row,
    outcome,
    now,
    *,
    requested=False,
    received=False,
    reason="",
    response_empty=None,
    batched=False,
    review_errors=False,
    response_error=False,
    **extra,
):
    old = cursor["records"].get(row["key"], {})
    entry = {
        **old,
        "unit": row,
        "outcome": outcome,
        "reason": reason,
        "attempts": old.get("attempts", 0) + int(requested),
        "received": old.get("received", False) or received,
        "rejected_rows": old.get("rejected_rows", 0),
        **extra,
    }
    if requested:
        entry["last_attempt_utc"] = now.isoformat()
        if batched:
            entry["batch_attempts"] = old.get("batch_attempts", 0) + 1
    if batched and outcome == "error" and old.get("batch_empty"):
        entry["batch_empty"] = False
    if outcome == "empty":
        entry.update(
            empty_attempts=old.get("empty_attempts", 0) + 1, last_empty_utc=now.isoformat()
        )
    if _error_review_unit(row) and (
        review_errors or "response_errors" in old or _response_error_count(old, cursor)
    ):
        count = _response_error_count(old, cursor)
        counted = (
            review_errors
            and response_error
            and requested
            and received
            and extra.get("http") in (None, 200)
            and _has_error_receipt(extra)
        )
        _record_response_error(entry, old, now, count, counted=counted)
    entry.pop("circuit_opened", None)
    if (
        requested
        and received
        and response_empty is not None
        and _observe_empty_scope(cursor, row, now, response_empty)
    ):
        entry["circuit_opened"] = True
    cursor["records"][row["key"]] = entry
    return entry


def requeue_batch_exclusions(cursor):
    """Reverse only the old single-request shortcuts, preserving all evidence."""
    changed = 0
    denials = cursor["unsupported"]
    for entry in cursor["records"].values():
        if entry["outcome"] != "unsupported" or entry.get("reason") not in _BATCH_EXCLUSIONS:
            continue
        row = entry["unit"]
        if row["endpoint"] not in DETAILS:
            continue
        if denials and unsupported(row, cursor, permission_only=True):
            continue
        entry["outcome"] = "pending"
        entry["reason"] = ""
        changed += 1
    return changed


def requeue_rejected_rows(cursor, rejected_rows):
    """Reopen history entries marked ok despite rows rejected on the last capture."""
    changed = 0
    for entry in cursor["records"].values():
        row = entry["unit"]
        if entry["outcome"] != "ok" or not _error_review_unit(row):
            continue
        if (row["fixture_id"], row["endpoint"]) in rejected_rows:
            entry["outcome"] = "pending"
            entry["reason"] = ""
            changed += 1
    return changed


def requeue_moved_fixtures(cursor, kickoffs):
    """Start again where every attempt so far saw an earlier edition of the match."""
    changed = 0
    for key, entry in cursor["records"].items():
        row, last = entry["unit"], entry.get("last_attempt_utc")
        if row["endpoint"] not in DETAILS or not last:
            continue
        if row.get("phase") == "pregame" and entry["outcome"] == "missed":
            continue
        kickoff = kickoffs.get(row.get("match_id"))
        if kickoff and earlier_edition(last, kickoff):
            cursor["records"][key] = dict(
                unit=row,
                outcome="pending",
                reason="KICKOFF_MOVED",
                attempts=0,
                received=False,
                rejected_rows=0,
            )
            changed += 1
    return changed


def unsupported(row, cursor, context=None, *, permission_only=False):
    if scope_key(row) in cursor["unsupported"]:
        return cursor["unsupported"][scope_key(row)]
    wildcard = f"{row['league_id']}:{row['season']}:*"
    if wildcard in cursor["unsupported"]:
        return cursor["unsupported"][wildcard]
    if permission_only and row["endpoint"] in DETAILS:
        return None
    reason = unsupported_reason(
        row["league_id"],
        row["season"],
        row["endpoint"],
        round_name=(context or {}).get("league", {}).get("round"),
    )
    if reason == _OBSERVED_DENIAL:
        return reason
    if cursor.get("empty_circuits", {}).get(scope_key(row), {}).get("tripped_utc"):
        return EMPTY_CIRCUIT_REASON
    return reason


def index_units(selection):
    leagues = provider_config("apif")
    if "index" in selection["endpoints"]:
        for lid in selection["leagues"]:
            if lid in APIF_INDEX_LEAGUE_IDS:
                for season in selection["seasons"]:
                    yield unit("index", lid, season, league=leagues[str(lid)]["league"])


def fd_units(selection):
    leagues = read_json(LEAGUES_PATH)
    if "fd" in selection["endpoints"]:
        for code in selection["fd_codes"]:
            for season in selection["seasons"]:
                yield unit(
                    "fd",
                    code,
                    season,
                    league=leagues[code]["league"],
                    div=code,
                    fd_season=f"{season % 100:02}{(season + 1) % 100:02}",
                )


@dataclass(frozen=True)
class _DetailFixture:
    fixture_id: str
    league_id: int
    season: int
    league: str
    match: Match
    context: dict | None
    direct: bool = False
    linked_finished: bool = False

    @property
    def kickoff(self):
        return instant(self.match.kickoff_utc)

    @property
    def finished(self):
        return self.match.status == "finished" or self.linked_finished

    def observation(self, endpoint, *, phase="history", **extra):
        if self.linked_finished and phase == "history":
            extra["linked_finished"] = True
        return (
            unit(
                endpoint,
                self.league_id,
                self.season,
                self.fixture_id,
                league=self.league,
                phase=phase,
                match_id=self.match.match_id,
                kickoff_utc=self.match.kickoff_utc,
                **extra,
            ),
            self.context,
        )


def _detail_fixtures(session, games, selection, linked_finished):
    allowed = set(selection["leagues"])
    index = ApifFixtureIndex
    direct_ids = select(func.substr(Match.match_id, 6)).where(Match.source == "apif")
    linked = select(index.provider_fixture_id).where(index.provider_fixture_id.in_(direct_ids))
    indexed = set(session.scalars(linked.execution_options(yield_per=1024)))
    scopes = [(code, season) for code in allowed for season in _seasons(selection, code)]
    query = select(index).where(tuple_(index.provider_league_id, index.season).in_(scopes))
    for row in session.scalars(query.execution_options(yield_per=512)):
        yield _DetailFixture(
            row.provider_fixture_id,
            row.provider_league_id,
            row.season,
            row.league,
            games[row.match_id],
            row.evidence.get("fixture"),
            linked_finished=row.match_id in linked_finished,
        )
    teams = None
    ambiguous_season = Counter()
    seasons = session_seasons(session)
    for game in games.values():
        linked = game.match_id in linked_finished
        if game.source != "apif" or (game.status != "finished" and not linked):
            continue
        key = game.match_id.removeprefix("apif:")
        if (
            key in indexed
            or not key.isascii()
            or not key.isdecimal()
            or key.startswith("0")
            or game.match_id != f"apif:{key}"
        ):
            continue
        league_id = direct_league_id(game.league)
        if league_id not in allowed:
            continue
        season = _technical_season(instant(game.kickoff_utc), league_id, seasons.get(game.match_id))
        if season is None:
            ambiguous_season[game.league] += 1
            continue
        if season not in _seasons(selection, league_id):
            continue
        if teams is None:
            teams = direct_teams(session)
        yield _DetailFixture(
            key,
            league_id,
            season,
            game.league,
            game,
            direct_context(session, game, teams=teams, linked_finished=linked),
            direct=True,
            linked_finished=linked,
        )
    if ambiguous_season:
        LOG.info(
            "直连技术赛程有 %s 场未能从已存证据唯一确定供应商赛季，涉及 %s",
            ambiguous_season.total(),
            dict(sorted(ambiguous_season.items())),
        )


def pregame_links(games, sales, groups, indexes):
    """Resolve only the same direct, counterpart and uniquely proven fixture links."""
    targets = defaultdict(set)
    for key in sales:
        if key not in games:
            continue
        targets[key].add(key)
        if peer := games[key].counterpart_id:
            targets[peer].add(key)
    claims = defaultdict(set)
    for match, fixture in indexes:
        if members := groups.get(match):
            claims[members].add(fixture)
    resolved = defaultdict(set)
    for key, fixture in indexes:
        if key not in games:
            continue
        resolved[fixture].update(targets.get(key, ()))
        if games[key].counterpart_id in sales:
            resolved[fixture].add(games[key].counterpart_id)
        members = groups.get(key)
        if members and claims[members] == {fixture} and matches_provider_fixture(members, fixture):
            resolved[fixture].update(members & sales)
    return resolved


def _pregame_matches(session, games, fixtures, now):
    sales = set(session.scalars(select(Odds.match_id).where(Odds.pool == "had", Odds.line == 0)))
    sale_jc_ids = {match_id for match_id in sales if games[match_id].source == "jc"}
    query = select(ApifFixtureIndex.match_id, ApifFixtureIndex.provider_fixture_id)
    links = pregame_links(
        games, sale_jc_ids, verified_match_groups(session, as_of=now), session.execute(query).all()
    )
    yesterday = now.astimezone(BEIJING).date() - timedelta(days=1)
    for fixture in fixtures:
        if fixture.direct or fixture.linked_finished or not links.get(fixture.fixture_id):
            continue
        game = fixture.match
        minutes = (fixture.kickoff - now).total_seconds() / 60
        if 30 <= minutes <= 60 and game.status == "scheduled":
            yield fixture.observation("lineups", phase="pregame")
        elif minutes < 30 and fixture.kickoff.astimezone(BEIJING).date() >= yesterday:
            yield fixture.observation("lineups", phase="pregame", missed=True)


def fixture_season_region(kickoff, now, league_id, season):
    if in_newest_started_season(league_id, season, kickoff, now):
        return "current"
    is_calendar = league_id in CALENDAR_LEAGUES or (
        league_id is not None and catalogue_same_calendar_year(league_id, season)
    )
    if is_calendar:
        boundary = datetime(now.year, 1, 1, tzinfo=UTC)
    else:
        boundary = datetime(now.year - (now.month < 7), 7, 1, tzinfo=UTC)
    return "current" if kickoff >= boundary else "history"


def _batch_priority(item, now, routes):
    route = routes[str(item.league_id)]
    if route.get("identity_national") or route["mode"] == "nations":
        cohort = 2
    else:
        club_cup = route.get("identity_confederation") or route["config"].get("api_type") == "Cup"
        cohort = 1 if club_cup else 0
    history = fixture_season_region(item.kickoff, now, item.league_id, item.season) == "history"
    return (
        history,
        -item.season if history else 0,
        cohort,
        -item.kickoff.timestamp(),
        item.fixture_id,
    )


def match_units(
    database, selection, now, *, daily=False, phase=None, current_first=False, batch_order=False
):
    """Yield detail requests in fixture-first daily order or legacy manual order."""
    if phase not in (None, "recent", "tail") or (phase is not None and not daily):
        raise ValueError("技术数据采集阶段无效")
    endpoints = [endpoint for endpoint in DETAILS if endpoint in selection["endpoints"]]
    if not endpoints:
        return
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            games = {match.match_id: match for match in session.scalars(select(Match))}
            linked_finished = linked_completed_matches(session, games, as_of=now)
            fixtures = list(_detail_fixtures(session, games, selection, linked_finished))
            if daily:
                routes = provider_entries("apif") if batch_order else {}

                def legacy_priority(item):
                    return (
                        current_first
                        and fixture_season_region(item.kickoff, now, item.league_id, item.season)
                        == "history",
                        -item.kickoff.timestamp(),
                        item.fixture_id,
                    )

                fixtures.sort(
                    key=(lambda item: _batch_priority(item, now, routes))
                    if batch_order
                    else legacy_priority
                )
                if "lineups" in endpoints and phase != "tail":
                    yield from _pregame_matches(session, games, fixtures, now)
                for fixture in fixtures:
                    if not fixture.finished or fixture.kickoff >= now:
                        continue
                    if (
                        batch_order
                        and fixture.season < 2023
                        and fixture_season_region(
                            fixture.kickoff, now, fixture.league_id, fixture.season
                        )
                        == "history"
                    ):
                        continue
                    recent = fixture.kickoff >= now - RECENT_WINDOW
                    if (phase == "recent" and not recent) or (phase == "tail" and recent):
                        continue
                    yield from (fixture.observation(endpoint) for endpoint in endpoints)
            else:
                fixtures.sort(
                    key=lambda item: (item.league_id, item.season, item.kickoff, item.fixture_id)
                )
                for endpoint in endpoints:
                    for fixture in fixtures:
                        if fixture.finished:
                            yield fixture.observation(endpoint)
    finally:
        engine.dispose()


def injury_units(selection, now=None):
    leagues = technical_competitions()
    if "injuries" in selection["endpoints"]:
        for lid in selection["leagues"]:
            if now is None:
                seasons = _seasons(selection, lid)
            else:
                current = _technical_season(instant(now), lid) or leagues[lid].get("current_season")
                seasons = [current] if current is not None else []
            for season in seasons:
                yield unit("injuries", lid, season, league=leagues[lid]["league"])


def coverage(cursor, now):
    groups = defaultdict(
        lambda: dict(
            expected=0,
            fetched=0,
            valid=0,
            null=0,
            failed=0,
            unsupported=0,
            requests=0,
            null_fields=0,
            missed=0,
            rejected_rows=0,
        )
    )
    for entry in cursor["records"].values():
        row = entry["unit"]
        key = (row["league"], row["season"], row["endpoint"], row["phase"])
        group = groups[key]
        group["expected"] += 1
        group["fetched"] += int(entry.get("received", False))
        batch_attempts = entry.get("batch_attempts", 0)
        group["requests"] += entry["attempts"] - batch_attempts
        if batch_attempts:
            group["batch_observations"] = group.get("batch_observations", 0) + batch_attempts
        group["null_fields"] += entry.get("null_fields", 0)
        group["rejected_rows"] += entry.get("rejected_rows", 0)
        if _error_review_unit(row) and _awaiting_error_review(entry, cursor):
            group["error_review"] = group.get("error_review", 0) + 1
            continue
        for status, field in (
            ("ok", "valid"),
            ("empty", "null"),
            ("error", "failed"),
            ("unsupported", "unsupported"),
            ("missed", "missed"),
        ):
            group[field] += entry["outcome"] == status
    return dict(
        version=1,
        observed_utc=now.astimezone(UTC).isoformat(),
        rows=[
            dict(league=league, season=season, endpoint=endpoint, phase=phase, **values)
            for (league, season, endpoint, phase), values in sorted(groups.items())
        ],
    )
