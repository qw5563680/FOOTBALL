"""Report technical collection progress from verified queues and saved observations."""

from datetime import UTC, datetime, timedelta
from math import ceil

from sqlalchemy import select

from zucai.db import get_engine, session_scope
from zucai.models import Match, MatchEvent, MatchLineup, MatchStat
from zucai.sources.apif_stats import instant
from zucai.sources.football_data import LEAGUES_PATH, read_json
from zucai.sources.sporttery import BEIJING
from zucai.stats_direct import direct_league_id, technical_competitions, technical_season
from zucai.stats_link import CALENDAR_LEAGUES
from zucai.stats_match_identity import verified_match_groups
from zucai.stats_schedule import match_units, unsupported
from zucai.stats_scope import DETAILS, catalogue_same_calendar_year
from zucai.stats_tail import STOP_LABELS

_LABELS = dict(statistics="球队统计", events="比赛事件", lineups="首发", players="球员")


def _region(kickoff, now, league_id, season):
    is_calendar = league_id in CALENDAR_LEAGUES or (
        league_id is not None and catalogue_same_calendar_year(league_id, season)
    )
    if is_calendar:
        boundary = datetime(now.year, 1, 1, tzinfo=UTC)
    else:
        boundary = datetime(now.year - (now.month < 7), 7, 1, tzinfo=UTC)
    return "current" if kickoff >= boundary else "history"


def _stored_observations(session, now, leagues):
    for model in (MatchStat, MatchEvent, MatchLineup):
        query = (
            select(
                model.match_id,
                model.provider,
                model.provider_fixture_id,
                model.endpoint,
                Match.league,
                Match.kickoff_utc,
            )
            .join(Match, Match.match_id == model.match_id)
            .where(
                Match.status == "finished",
                Match.kickoff_utc < now,
                Match.league.in_(leagues),
                model.captured_utc <= now,
            )
            .distinct()
        )
        if model is MatchStat:
            query = query.where(model.value.is_not(None))
        if model is MatchLineup:
            query = query.where(
                model.captured_before_kickoff.is_(False), model.player_id.is_not(None)
            )
        for match_id, provider, fixture, endpoint, league, kickoff in session.execute(query):
            endpoint = "statistics" if endpoint in {"csv", "statistics"} else endpoint
            if endpoint in DETAILS:
                yield match_id, provider, fixture, endpoint, league, instant(kickoff)


def progress(database, selection, cursor, now):
    now = instant(now)
    fields = dict.fromkeys(DETAILS, 0)
    report = {
        "observed_utc": now.isoformat(),
        "current": dict(fixtures=0, collected=dict(fields), pending=0),
        "history": dict(fixtures=0, collected=dict(fields), pending=0),
    }
    queued = [
        (row, context)
        for row, context in match_units(database, selection, now, daily=True)
        if row["phase"] == "history"
    ]
    queued_fixtures = {row["fixture_id"]: row for row, _ in queued}
    competitions = technical_competitions()
    leagues = {competitions[key]["league"] for key in selection["leagues"]}
    fd = read_json(LEAGUES_PATH)
    leagues.update(fd[key]["league"] for key in selection["fd_codes"])
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            groups = verified_match_groups(session, as_of=now)
            stored = list(_stored_observations(session, now, leagues))
    finally:
        engine.dispose()

    def physical(match_id):
        return groups.get(match_id, frozenset({match_id}))

    fixtures = {key: set() for key in ("current", "history")}
    collected = {key: {endpoint: set() for endpoint in DETAILS} for key in fixtures}
    stocked_apif = set()
    for match_id, provider, fixture, endpoint, league, kickoff in stored:
        original = queued_fixtures.get(fixture) if provider == "apif" else None
        if original is not None:
            identity = physical(original["match_id"])
            region = _region(
                instant(original["kickoff_utc"]), now, original["league_id"], original["season"]
            )
            stocked_apif.add((fixture, endpoint))
        else:
            identity = physical(match_id)
            league_id = direct_league_id(league)
            season = technical_season(kickoff, league_id) if league_id is not None else None
            region = _region(kickoff, now, league_id, season)
        fixtures[region].add(identity)
        collected[region][endpoint].add(identity)
    for row, context in queued:
        region = _region(instant(row["kickoff_utc"]), now, row["league_id"], row["season"])
        fixtures[region].add(physical(row["match_id"]))
        old = cursor["records"].get(row["key"], {})
        if (
            old.get("outcome") in {"ok", "unsupported", "missed"}
            or unsupported(row, cursor, context)
            or (not old and (row["fixture_id"], row["endpoint"]) in stocked_apif)
        ):
            continue
        report[region]["pending"] += 1
    for region in report.keys() & fixtures.keys():
        report[region]["fixtures"] = len(fixtures[region])
        report[region]["collected"] = {
            endpoint: len(matches) for endpoint, matches in collected[region].items()
        }
    return report


def _snapshot_time(value, at):
    if not isinstance(value, dict):
        return None
    try:
        stamp = instant(value.get("observed_utc"))
    except (TypeError, ValueError):
        return None
    return stamp if stamp <= at else None


def progress_line(summary, tail_report, at):
    """Render only archived snapshots that already existed at the report cutoff."""
    at = instant(at)
    tail = tail_report if _snapshot_time(tail_report, at) is not None else {}
    summaries = (summary, tail.get("stats_progress"))
    available = [(stamp, item) for item in summaries if (stamp := _snapshot_time(item, at))]
    if not available:
        return None
    snapshot = max(available, key=lambda pair: pair[0])[1]
    current, history = snapshot.get("current"), snapshot.get("history")
    if not isinstance(current, dict) or not isinstance(history, dict):
        return None
    finished = current.get("pending") == 0
    group = history if current.get("pending") == 0 and history.get("fixtures", 0) else current
    if not isinstance(group.get("collected"), dict) or any(
        type(group.get(field)) is not int or group[field] < 0 for field in ("pending", "fixtures")
    ):
        return None
    counts = group["collected"]
    if any(type(counts.get(endpoint)) is not int or counts[endpoint] < 0 for endpoint in DETAILS):
        return None
    prefix = "本赛季可请求项已采完；" if finished else ""
    period = "更早历史" if group is history else "本赛季"
    columns = "、".join(f"{label} {counts[endpoint]:,} 场" for endpoint, label in _LABELS.items())
    line = f"技术数据补采：{prefix}{period} {group['fixtures']:,} 场里，{columns}"
    yesterday = (at.astimezone(BEIJING).date() - timedelta(days=1)).isoformat()
    per_day = tail.get("requests_by_beijing_day")
    requests = per_day.get(yesterday) if isinstance(per_day, dict) else None
    if type(requests) is int and requests >= 0:
        line += f"；昨天补采 {requests:,} 次"
        if requests and group["pending"]:
            line += f"，按这个速度约 {ceil(group['pending'] / requests)} 天采完"
    stop = STOP_LABELS.get(tail.get("tail_stop"))
    if stop:
        line += f"；上一次补采提前结束（{stop}）"
    elif tail.get("tail_status") in {"partial", "failed", "failure", "cancelled"}:
        line += "；上一次补采未完成"
    return line + "。"
