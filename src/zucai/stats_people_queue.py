"""Post-digest collection of API-Football transfers, squads and coach careers."""

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from zucai.db import get_engine, session_scope
from zucai.league_registry import provider_entries
from zucai.models import ApifFixtureIndex, Match
from zucai.sources.apif_aliases import binding_scope_allows, validate_approvals
from zucai.sources.apif_ingest import _Teams
from zucai.sources.apif_quota import QuotaExceeded
from zucai.sources.apif_stats import instant
from zucai.sources.football_data import CONFIG_ROOT, read_json
from zucai.sources.sporttery import BEIJING
from zucai.stats_client import PEOPLE_ENDPOINTS, StatsStopped
from zucai.stats_direct import direct_teams
from zucai.stats_failures import add_issue, reason_code
from zucai.stats_people_store import ingest_people_pages, migrate_people, people_page_count
from zucai.stats_storage import read_audit, write_audit
from zucai.stats_tail import TailPaused

SEASON_START = datetime(2026, 7, 1, tzinfo=UTC)
AUDIT = "state/audit/stats_ingest_audit.csv"
MAX_PAGES = 5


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
    national_leagues = {
        entry["config"]["league"]
        for entry in provider_entries("apif").values()
        if entry.get("identity_national") or entry["mode"] == "nations"
    }
    # The linked index supplies IDs even when the preferred match is from a different feed.
    indexed = {row.match_id: row for row in session.scalars(select(ApifFixtureIndex))}
    observations = defaultdict(set)
    for game in session.scalars(select(Match).where(Match.kickoff_utc >= SEASON_START)):
        if game.status == "cancelled":
            continue
        kickoff = instant(game.kickoff_utc)
        index = indexed.get(game.match_id)
        if index and (
            index.league == game.league
            and index.home_team_id == game.home_team_id
            and index.away_team_id == game.away_team_id
            and instant(index.kickoff_utc) == kickoff
        ):
            ids = (index.home_provider_id, index.away_provider_id)
        elif game.source == "apif":
            ids = tuple(
                provider.provider_id(tid, game.league)
                for tid in (game.home_team_id, game.away_team_id)
            )
        else:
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
        latest = max((kickoff for _, kickoff, _ in entries if kickoff <= now), default=SEASON_START)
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


def _history(audit, now):
    first, latest, seen = None, {}, set()
    for row in read_audit(audit):
        key = row["record_key"].split(":")
        if row["endpoint"] not in PEOPLE_ENDPOINTS or len(key) < 3 or key[0] != "team":
            continue
        if key[2] != "capture" or row["outcome"] not in {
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
        if pair not in latest or captured > latest[pair][0]:
            latest[pair] = (captured, row["outcome"])
        if row["outcome"] in {"ok", "empty", "partial"}:
            detail = json.loads(row["detail"])
            observed = instant(detail.get("first_page_captured_utc") or row["captured_utc"])
            first = min(first, observed) if first else observed
            seen.add(pair)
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


def collect_people(database, source, now, location, report, *, checkpoint, requests_by_day):
    """Use the same paced source, request count and stop rules as the fixture tail."""
    audit = database.parent / AUDIT
    initial, history, seen = _history(audit, now)
    engine = get_engine(database)
    notes, counts = [], Counter()
    stop = None
    try:
        migrate_people(engine)
        with session_scope(engine) as session:
            teams, bindings = people_teams(session, now)
            report["people"] = counts
            counts["teams_in_scope"] = len(teams)
            try:
                for team in teams:
                    for endpoint in PEOPLE_ENDPOINTS:
                        prior = history.get((team.provider_id, endpoint))
                        if prior:
                            days = (
                                30
                                if (
                                    team.national
                                    and endpoint == "transfers"
                                    and prior[1] == "empty"
                                )
                                else 7
                            )
                            if now < prior[0] + timedelta(days=days):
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
                            if source.last_http in (401, 403):
                                code = "AUTHORIZATION_DENIED"
                            if code == "COLLECTION_FAILED":
                                code = "RESPONSE_INVALID"
                            add_issue(report, "apif", endpoint, code)
                            counts["error"] += 1
                            notes.extend(
                                _receipt(
                                    team,
                                    endpoint,
                                    source.now(),
                                    "error",
                                    pages,
                                    requests=source.request_count - start,
                                    reason=code,
                                )
                            )
                        finally:
                            counts["requests"] += source.request_count - start
            except (TailPaused, StatsStopped, QuotaExceeded) as exc:
                stop = exc
    finally:
        # A budget stop is normal. Completed pages commit before the caller re-raises it
        # or adopts the batch only after the raw archive and row shards have been verified.
        engine.dispose()
        write_audit(audit, notes)
    if stop is not None:
        raise stop
    return counts
