"""Post-digest collection of API-Football transfers, squads and coach careers."""

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from zucai.db import get_engine
from zucai.injuries_identity import KICKOFF_TOLERANCE
from zucai.league_registry import provider_entries
from zucai.match_rounds import session_seasons
from zucai.models import ApifFixtureIndex, Match
from zucai.sources.apif_aliases import binding_scope_allows, validate_approvals
from zucai.sources.apif_ingest import _Teams
from zucai.sources.apif_quota import QuotaExceeded
from zucai.sources.apif_stats import instant
from zucai.sources.football_data import CONFIG_ROOT, read_json
from zucai.sources.sporttery import BEIJING
from zucai.stats_client import PEOPLE_ENDPOINTS, StatsStopped
from zucai.stats_direct import direct_teams, technical_season
from zucai.stats_failures import add_issue, reason_code
from zucai.stats_people_store import ingest_people_pages, migrate_people, people_page_count
from zucai.stats_schedule import fixture_season_region
from zucai.stats_storage import read_audit, write_audit
from zucai.stats_tail import TailPaused

AUDIT = "state/audit/stats_ingest_audit.csv"
MAX_PAGES = 5
UNSUPPORTED = re.compile(
    r"not (?:supported|available|allowed|included)|(?:do not|don't|does not|doesn't) have access",
    re.I,
)


@dataclass(frozen=True)
class TeamScope:
    provider_id: int
    national: bool
    last_kickoff: datetime
    upcoming: bool


def _approved_team(lookup, aliases, league, provider_id, kickoff):
    key = str(provider_id)
    entry = aliases.get(league, {}).get(key, {})
    if (
        entry.get("status") not in {"approved", "auto_verified"}
        or (league, key) in lookup.collisions
        or not binding_scope_allows(entry, league, kickoff_utc=kickoff.isoformat())
    ):
        return None
    team = lookup.one(entry["canonical"])
    bound = lookup.one(f"apif:{league}:team:{key}")
    if team and not team.name.startswith(("apif:", "fd:", "fdorg:")) and bound in (None, team):
        return team.id
    return None


def people_teams(session, now, *, aliases=None):
    """Use known supplier fixture and team IDs, including placeholder teams."""
    approved = (
        aliases
        if aliases is not None
        else read_json(CONFIG_ROOT / "team_aliases/api_football.json")
    )
    validate_approvals(approved, require_metadata=True)
    lookup = _Teams(session, approved)
    provider = direct_teams(session)
    routes = provider_entries("apif")
    league_ids = defaultdict(set)
    national_leagues = set()
    history_only = set()
    for code, entry in routes.items():
        league = entry["config"]["league"]
        league_ids[league].add(int(code))
        if entry.get("history_only"):
            history_only.add(league)
        if entry.get("identity_national") or entry["mode"] == "nations":
            national_leagues.add(league)
    earliest = min(
        datetime(now.year, 1, 1, tzinfo=UTC),
        datetime(now.year - (now.month < 7), 7, 1, tzinfo=UTC),
    )
    # The linked index supplies IDs even when the preferred match is from a different feed.
    query = (
        select(Match, ApifFixtureIndex)
        .outerjoin(ApifFixtureIndex, Match.match_id == ApifFixtureIndex.match_id)
        .where(Match.kickoff_utc >= earliest)
        .execution_options(yield_per=512)
    )
    observations = defaultdict(set)
    seasons = session_seasons(session)
    for game, index in session.execute(query):
        if game.status == "cancelled" or game.league in history_only:
            continue
        kickoff = instant(game.kickoff_utc)
        if index and (
            index.league == game.league
            and index.home_team_id == game.home_team_id
            and index.away_team_id == game.away_team_id
            and abs(instant(index.kickoff_utc) - kickoff) <= KICKOFF_TOLERANCE
        ):
            ids = (index.home_provider_id, index.away_provider_id)
            league_id, season = index.provider_league_id, index.season
        elif game.source == "apif":
            ids = tuple(
                provider.provider_id(tid, game.league)
                for tid in (game.home_team_id, game.away_team_id)
            )
            routes = league_ids[game.league]
            league_id = next(iter(routes)) if len(routes) == 1 else None
            season = (
                technical_season(kickoff, league_id, seasons.get(game.match_id))
                if league_id is not None
                else None
            )
        else:
            continue
        if fixture_season_region(kickoff, now, league_id, season) != "current":
            continue
        for provider_id in ids:
            if provider_id is not None:
                observations[provider_id].add((game.league, kickoff, game.status == "scheduled"))

    teams, bindings = [], {}
    for provider_id, entries in observations.items():
        upcoming = any(
            scheduled and now < kickoff <= now + timedelta(days=7)
            for _, kickoff, scheduled in entries
        )
        latest = max((kickoff for _, kickoff, _ in entries if kickoff <= now), default=earliest)
        teams.append(
            TeamScope(
                provider_id,
                any(league in national_leagues for league, _, _ in entries),
                latest,
                upcoming,
            )
        )
        try:
            owners = {
                _approved_team(lookup, approved, league, provider_id, kickoff)
                for league, kickoff, _ in entries
            }
        except ValueError:
            continue  # An ambiguous project binding does not forbid caching the provider page.
        if None not in owners and len(owners) == 1:
            bindings[provider_id] = owners.pop()
    teams.sort(
        key=lambda team: (not team.upcoming, -team.last_kickoff.timestamp(), team.provider_id)
    )
    return teams, bindings


@dataclass(frozen=True)
class Attempt:
    captured: datetime
    outcome: str
    failures: int

    def due(self, now, team, endpoint):
        if self.outcome == "error":
            days = min(2 ** min(self.failures - 1, 3), 7)
        elif self.outcome == "empty" and team.national and endpoint == "transfers":
            days = 30
        else:
            days = 7
        return now >= self.captured + timedelta(days=days)


def _history(audit, now):
    first, seen, attempts = None, set(), defaultdict(dict)
    for row in read_audit(audit):
        key = row["record_key"].split(":")
        if row["endpoint"] not in PEOPLE_ENDPOINTS or len(key) < 3 or key[0] != "team":
            continue
        outcome = row["outcome"]
        if outcome == "deferred" and row["reason"] == "RATE_LIMITED":
            outcome = "error"  # The request failed, even though the entire pass had to stop.
        if outcome == "error" and row["reason"] == "AUTHORIZATION_DENIED":
            outcome = "unsupported"  # Keep the existing seven-day permission retry.
        if key[2] != "capture" or outcome not in {
            "ok",
            "empty",
            "partial",
            "error",
            "unsupported",
        }:
            continue
        captured = instant(row["captured_utc"])
        if captured > now:
            continue
        pair = (int(key[1]), row["endpoint"])
        attempts[pair].setdefault(captured, outcome)
        if outcome in {"ok", "empty", "partial"}:
            detail = json.loads(row["detail"])
            observed = instant(detail.get("first_page_captured_utc") or row["captured_utc"])
            first = min(first, observed) if first else observed
            seen.add(pair)
    latest = {}
    for pair, observations in attempts.items():
        failures = 0
        for _, outcome in sorted(observations.items()):
            failures = failures + 1 if outcome == "error" else 0
        captured = max(observations)
        latest[pair] = Attempt(captured, outcome, failures)
    return first, latest, seen


def _archived_page(source, path, page, location):
    metadata = source.store.load_metadata(path)
    return dict(
        raw=path.read_bytes(),
        page=page,
        captured_utc=metadata["fetched_at_utc"],
        raw_sha256=metadata["sha256"],
        raw_location=location(path),
    )


def _pages(source, endpoint, provider_id, location, checkpoint, pages, requests_by_day):
    total = 1
    for page in range(1, MAX_PAGES + 1):
        checkpoint(source.now())
        previous = len(source.pages)
        before = source.request_count
        day = source.now().astimezone(BEIJING).date().isoformat()
        try:
            source.fetch_people_tail(endpoint, team_id=provider_id, page=page)
        finally:
            if source.request_count > before:
                requests_by_day[day] += source.request_count - before
            if len(source.pages) > previous:
                pages.append(_archived_page(source, source.pages[-1], page, location))
        if len(source.pages) == previous:
            raise ValueError("球队资料响应缺少已存的安全原件")
        observed = people_page_count(
            pages[-1]["raw"], endpoint=endpoint, provider_team_id=provider_id, page=page
        )
        if page == 1:
            total = observed
        elif observed != total:
            raise ValueError("分页总数在采集中发生变化")
        if page >= total:
            break
    return total


def _receipt(team, endpoint, at, outcome, pages, *, requests, reason="", rejected=()):
    key = f"team:{team.provider_id}:capture:{at.isoformat()}"
    first = pages[0] if pages else {}
    common = dict(
        endpoint=endpoint,
        provider_fixture_id="",
        captured_utc=at.isoformat(),
        raw_sha256=first.get("raw_sha256", ""),
        raw_location=first.get("raw_location", ""),
    )
    detail = dict(national=team.national, pages=len(pages), requests=requests)
    if pages:
        detail["first_page_captured_utc"] = first["captured_utc"]
    notes = [dict(common, record_key=key, outcome=outcome, reason=reason, detail=detail)]
    for page in pages[1:]:
        notes.append(
            dict(
                common,
                record_key=f"{key}:page:{page['page']}",
                outcome="page",
                raw_sha256=page["raw_sha256"],
                raw_location=page["raw_location"],
            )
        )
    for n, row in enumerate(rejected, 1):
        notes.append(
            dict(
                common,
                record_key=f"{key}:rejected:{n}",
                outcome="rejected",
                reason="单行解析拒绝",
                detail=row,
            )
        )
    return notes


def _explicitly_unsupported(pages, endpoint, provider_id, http_status):
    """Keep a seven-day pause for an explicit endpoint refusal, not a timeout."""
    if http_status == 501:
        return True
    if not pages:
        return False
    try:
        body = json.loads(pages[-1]["raw"])
    except (ValueError, UnicodeError):
        return False
    if not isinstance(body, dict) or body.get("get") != endpoint:
        return False
    parameters, errors = body.get("parameters"), body.get("errors")
    return (
        isinstance(parameters, dict)
        and str(parameters.get("team")) == str(provider_id)
        and isinstance(errors, dict)
        and any(
            isinstance(errors.get(key), str) and UNSUPPORTED.search(errors[key])
            for key in ("plan", "access")
        )
    )


def collect_people(
    database, source, now, location, report, *, checkpoint, requests_by_day, save_completed=None
):
    """Use the same paced source, request count and stop rules as the fixture tail."""
    audit = database.parent / AUDIT
    initial, history, seen = _history(audit, now)
    engine = get_engine(database)
    notes, counts = [], Counter()
    stop = None
    try:
        migrate_people(engine)
        # Each checkpoint commits the current transaction. The next write starts a new one.
        with Session(engine, expire_on_commit=False) as session:

            def flush_completed():
                session.commit()
                write_audit(audit, notes)
                notes.clear()

            teams, bindings = people_teams(session, now)
            report["people"] = counts
            counts["teams_in_scope"] = len(teams)
            try:
                for team in teams:
                    for endpoint in PEOPLE_ENDPOINTS:
                        prior = history.get((team.provider_id, endpoint))
                        if prior and not prior.due(now, team, endpoint):
                            continue
                        start = source.request_count
                        pages = []
                        try:
                            total = _pages(
                                source,
                                endpoint,
                                team.provider_id,
                                location,
                                checkpoint,
                                pages,
                                requests_by_day,
                            )
                            captured = min(instant(page["captured_utc"]) for page in pages)
                            result = ingest_people_pages(
                                session,
                                pages,
                                endpoint=endpoint,
                                provider_team_id=team.provider_id,
                                initial_capture_utc=initial or captured,
                                bootstrap=(team.provider_id, endpoint) not in seen,
                                team_ids=bindings,
                            )
                            initial = min(initial, captured) if initial else captured
                            outcome = result["outcome"]
                            reason = (
                                f"共 {total} 页，本次上限 {MAX_PAGES} 页"
                                if total > MAX_PAGES
                                else ""
                            )
                            if outcome == "partial":
                                add_issue(report, "apif", endpoint, "RESPONSE_INVALID")
                            if result["rejected"]:
                                add_issue(report, "apif", endpoint, "INGEST_REJECTED")
                            counts[outcome] += 1
                            counts["inserted"] += result["inserted"]
                            counts["rejected"] += len(result["rejected"])
                            notes.extend(
                                _receipt(
                                    team,
                                    endpoint,
                                    source.now(),
                                    outcome,
                                    pages,
                                    requests=source.request_count - start,
                                    reason=reason,
                                    rejected=result["rejected"],
                                )
                            )
                        except TailPaused:
                            if pages:
                                notes.extend(
                                    _receipt(
                                        team,
                                        endpoint,
                                        source.now(),
                                        "deferred",
                                        pages,
                                        requests=source.request_count - start,
                                        reason="补采停止，分页待续",
                                    )
                                )
                            raise
                        except (StatsStopped, QuotaExceeded) as exc:
                            if source.request_count > start:
                                notes.extend(
                                    _receipt(
                                        team,
                                        endpoint,
                                        source.now(),
                                        "deferred",
                                        pages,
                                        requests=source.request_count - start,
                                        reason=reason_code(exc),
                                    )
                                )
                            raise
                        except (ValueError, TypeError, KeyError) as exc:
                            code = reason_code(exc)
                            unsupported = _explicitly_unsupported(
                                pages, endpoint, team.provider_id, source.last_http
                            )
                            if unsupported:
                                code = "UNSUPPORTED_SCOPE"
                            elif source.last_http in (401, 403):
                                code = "AUTHORIZATION_DENIED"
                            if code == "COLLECTION_FAILED":
                                code = "RESPONSE_INVALID"
                            add_issue(report, "apif", endpoint, code)
                            outcome = "unsupported" if unsupported else "error"
                            counts[outcome] += 1
                            notes.extend(
                                _receipt(
                                    team,
                                    endpoint,
                                    source.now(),
                                    outcome,
                                    pages,
                                    requests=source.request_count - start,
                                    reason=code,
                                )
                            )
                        finally:
                            counts["requests"] += source.request_count - start
                        if save_completed is not None:
                            save_completed(flush_completed)
            except (TailPaused, StatsStopped, QuotaExceeded) as exc:
                stop = exc
            # Normal completion and budget stops both preserve the completed endpoints.
            flush_completed()
    finally:
        engine.dispose()
    if stop is not None:
        raise stop
    return counts
