"""Cutoff-scoped score, team-stat, event and coach views for T142."""

import json
import logging
import re
import sqlite3
from bisect import bisect_left, insort
from collections import defaultdict, deque
from copy import copy
from dataclasses import dataclass, replace
from functools import cached_property, lru_cache
from itertools import pairwise
from math import isfinite
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.orm import Session, aliased

from zucai.cross_day_decisions import load_decisions
from zucai.models import (
    Match,
    MatchEvent,
    MatchLineup,
    MatchRound,
    MatchShootout,
    MatchStat,
    Result,
    Team,
)
from zucai.predict import availability
from zucai.predict.base import availability_sources, utc
from zucai.predict.goal_pricing import awarded_results
from zucai.predict.goal_pricing import new_teams as newcomers
from zucai.predict.goal_pricing.absence_history import (
    OPTIMISTIC_REFERENCE,
    TARGET_MODES,
    AbsenceHistory,
)
from zucai.predict.goal_pricing.learned_competitions import learn_only, without
from zucai.predict.goal_pricing.model import (
    FULL_METRIC_PROFILE,
    LEGACY_METRIC_PROFILE,
    TEAM_BLANK_METRICS,
    coach_name_key,
    earned_feature_names,
    same_coach,
)
from zucai.predict.goal_pricing.promotion_playoffs import PromotionPlayoffs
from zucai.predict.pooled import SOURCES, _known_training_history, source_eligible_history
from zucai.predict.seasons import season_bounds, season_for
from zucai.predict.training_sources import actual_result_leagues
from zucai.result_source_identity import load_result_identities
from zucai.result_source_links import load_result_links
from zucai.source_result_quarantine import exclude_pending_fd_overlaps, pending_fd_identity_overlaps
from zucai.sources.fd_apif_counterpart import read_archive_training_claims
from zucai.stats_audit import AUDIT_FILE, iter_audit
from zucai.stats_link import SOURCE_PRIORITY
from zucai.stats_match_identity import earlier_edition, matches_provider_fixture

CONSERVATIVE = "conservative"
THREE_HOURS = "three_hours"
POLICIES = (CONSERVATIVE, THREE_HOURS)
_SIDES = ("home", "away")
# One training pass already visits 32,462 league-days and 46,935 revision keys.
# Keep a pass of each, including room for the next 90,000 domestic matches.
_HISTORY_CACHE_ENTRIES = 150_000
_RED_CARDS = ("red card", "second yellow card", "yellow red card")
_SOURCE_RANK = {source: rank for rank, source in enumerate(SOURCES)}
_7_DAYS = pd.Timedelta(days=7)
_14_DAYS = pd.Timedelta(days=14)
_3_HOURS = pd.Timedelta(hours=3)
_FIXTURE_FIELDS = (
    "match_id",
    "member_ids",
    "source",
    "league",
    "kickoff_utc",
    "home_id",
    "away_id",
    "home",
    "away",
)


def _check_policy(policy):
    if policy not in POLICIES:
        raise ValueError("未知的进球定价技术资料可知时间口径")


def effective_technical_time(kickoff, captured, available, basis, *, policy=CONSERVATIVE):
    """A later capture may carry a historical assumed clock; exactly seven days does not."""
    _check_policy(policy)
    kickoff, captured = utc(kickoff), utc(captured)
    if basis not in ("backfilled", "captured"):
        return None
    if basis == "backfilled" or captured - kickoff > _7_DAYS:
        return (
            kickoff + _3_HOURS
            if policy == THREE_HOURS
            else kickoff.normalize() + pd.Timedelta(days=7 - kickoff.weekday(), hours=12)
        )
    return max(captured, utc(available)) if available is not None else None


def _dated(kickoff, known):
    """A fact stored more than seven days late counts as known like back-filled statistics."""
    return effective_technical_time(kickoff, known, known, "captured")


@dataclass(frozen=True, slots=True)
class _Observation:
    captured: pd.Timestamp
    version: int
    provider: str
    fixture_id: str
    key: str
    side: str
    value: object
    conservative: pd.Timestamp | None
    three_hours: pd.Timestamp | None
    snapshot: tuple | None = None
    missing_reason: str | None = None


def _read_seasons(session):
    """Keep only unambiguous seasons. Frozen databases may predate the table or column."""
    schema = inspect(session.connection())
    table = MatchRound.__tablename__
    if not schema.has_table(table) or not any(
        c["name"] == "season" for c in schema.get_columns(table)
    ):
        return {}
    # A match can have two providers. Ignore blanks and fall back to dates on disagreement.
    query = (
        select(MatchRound.match_id, func.min(MatchRound.season))
        .where(MatchRound.season.is_not(None))
        .group_by(MatchRound.match_id)
        .having(func.min(MatchRound.season) == func.max(MatchRound.season))
    )
    return dict(session.execute(query).all())


def _read_fixtures(session):
    matches, seasons = {}, _read_seasons(session)
    query = select(
        Match.match_id,
        Match.source,
        Match.league,
        Match.home_team_id,
        Match.away_team_id,
        Match.kickoff_utc,
        Match.counterpart_id,
        Match.result_checked_utc,
        Match.status,
    )
    for row in session.execute(query):
        matches[row.match_id] = dict(
            match_id=row.match_id,
            source=row.source,
            league=row.league,
            home_id=row.home_team_id,
            away_id=row.away_team_id,
            kickoff_utc=utc(row.kickoff_utc),
            counterpart_id=row.counterpart_id,
            result_checked_utc=row.result_checked_utc,
            status=row.status,
            season=seasons.get(row.match_id),
        )
    return matches


def _read_shootouts(session, links):
    if not inspect(session.connection()).has_table("match_shootouts"):
        return {}
    # Only a current, dated proof for this exact pair can release a linked score.
    verified = {}
    for left, right, seen in links:
        if seen is not None:
            pair = frozenset((left, right))
            verified[pair] = min(seen, verified.get(pair, seen))
    scores = defaultdict(dict)
    for row in session.execute(
        select(
            MatchShootout.match_id,
            MatchShootout.provider,
            MatchShootout.provider_match_id,
            MatchShootout.home_penalties,
            MatchShootout.away_penalties,
            MatchShootout.captured_utc,
            MatchShootout.via,
        )
    ):
        known = utc(row.captured_utc)
        if row.via == "result_link":
            proof = verified.get(frozenset((row.match_id, row.provider_match_id)))
            if proof is None:
                continue
            known = max(known, proof)
        scores[row.match_id][row.provider] = (row.home_penalties, row.away_penalties, known)

    agreed = {}
    for match_id, providers in scores.items():
        if len({score[:2] for score in providers.values()}) != 1:
            logging.getLogger(__name__).warning("%s 两个来源的点球数不一致，忽略点球胜负", match_id)
            continue
        agreed[match_id] = providers.get("apif") or providers["fdorg"]
    return agreed


def _read_results(session, fixtures, links):
    frame = _read_scores(session, fixtures, links)
    if frame.empty:
        return frame
    # Bound by the effective score clock, including any later identity verification.
    scores = _read_shootouts(session, links)
    columns = ("home_penalties", "away_penalties", "penalties_available_utc")
    for name in columns:
        frame[name] = None
    if scores:
        mask = frame.match_id.isin(scores) & frame.available_utc.notna()
        for index, match_id, available in frame.loc[
            mask, ["match_id", "available_utc"]
        ].itertuples():
            home, away, known = scores[match_id]
            frame.at[index, "home_penalties"] = home
            frame.at[index, "away_penalties"] = away
            frame.at[index, "penalties_available_utc"] = max(available, known)
    return frame


def _read_scores(session, fixtures, links):
    fields = (
        "home_goals",
        "away_goals",
        "ht_home_goals",
        "ht_away_goals",
        "available_utc",
        "available_source",
    )
    rows = session.execute(
        select(Result.match_id, *(getattr(Result, key) for key in fields))
        .join(Match, Match.match_id == Result.match_id)
        .where(Match.status == "finished")
        .order_by(Match.kickoff_utc, Match.match_id)
    )
    frame = pd.DataFrame(
        {**fixtures[row.match_id], **{key: getattr(row, key) for key in fields}} for row in rows
    )
    if frame.empty:
        return frame
    frame = frame.drop(columns=["status", "season"])  # Only the schedule reads them.
    for name in ("kickoff_utc", "available_utc"):
        frame[name] = pd.to_datetime(frame[name], utc=True, format="ISO8601")
    for name in ("ht_home_goals", "ht_away_goals"):
        frame[name] = frame[name].astype("Int64")
    frame["available_source"] = availability_sources(frame)

    needs_proof = frame.league.isin(actual_result_leagues()) & frame.source.isin(("apif", "fdorg"))
    if not needs_proof.any():
        return frame
    identities = load_result_identities(session)
    aliases = dict(session.execute(select(Team.id, Team.aliases)).all())

    def provider_identity_verified(row):
        pattern = re.compile(rf"{re.escape(row.source)}:{re.escape(row.league)}:team:[1-9][0-9]*")
        return all(
            sum(bool(pattern.fullmatch(alias)) for alias in aliases.get(team, ())) == 1
            for team in (row.home_id, row.away_id)
        )

    frame["identity_verified_utc"] = frame.match_id.map(identities)
    frame["provider_identity_verified"] = False
    frame.loc[needs_proof, "provider_identity_verified"] = [
        provider_identity_verified(row) for row in frame.loc[needs_proof].itertuples()
    ]
    frame.attrs["pending_fd_identity_overlaps"] = pending_fd_identity_overlaps(
        session, frame, identities, links
    )
    frame.attrs["cross_day_decisions"] = load_decisions(session)
    return source_eligible_history(frame)


def _read_awarded(session):
    """The approved list, and what the archive says about its matches."""
    entries = awarded_results.read_awarded_results()
    if not entries:
        return (), {}
    home, away = aliased(Team), aliased(Team)
    query = select(
        Match.match_id, Match.status, home.name, away.name, Result.home_goals, Result.away_goals
    )
    query = query.join(home, home.id == Match.home_team_id)
    query = query.join(away, away.id == Match.away_team_id)
    query = query.outerjoin(Result, Result.match_id == Match.match_id)
    query = query.where(Match.match_id.in_([entry.match_id for entry in entries]))
    return entries, {
        key: (status, tuple(score), {"home": left, "away": right})
        for key, status, left, right, *score in session.execute(query)
    }


def _set_apart(fixtures, team_names, entries):
    """Give a wrongly booked side an id of nobody, so that nothing counts for the club named.

    The opponent did play that day. For the opponent the match stays what it was.
    """
    if not entries:
        return
    stranger = min(0, min(team_names, default=0))
    for entry in entries:
        if entry.reason is not None:
            continue
        for side, name in entry.wrong:
            stranger -= 1
            team_names[stranger] = f"{name}（记错了队）"
            fixtures[entry.match_id][f"{side}_id"] = stranger


def _read_links(session, fixtures):
    # Keep each proof's original time, as verified_match_groups does on the live path.
    timed = [(left, right, utc(seen)) for left, right, seen in load_result_links(session)]
    dated_pairs = {frozenset((left, right)) for left, right, _ in timed}
    verified_fd = {
        frozenset((apif, fd))
        for apif, fd, failure in read_archive_training_claims(session)
        if failure is None
    }
    needs_dated = actual_result_leagues()
    legacy = set()
    for left, match in fixtures.items():
        right = match["counterpart_id"]
        if right not in fixtures or frozenset((left, right)) in dated_pairs:
            continue
        other = fixtures[right]
        sources = {match["source"], other["source"]}
        old_pair = sources in ({"jc", "fd"}, {"jc", "fdorg"}) or (
            sources == {"apif", "fd"} and frozenset((left, right)) in verified_fd
        )
        if (
            old_pair
            and (sources == {"jc", "fd"} or match["league"] not in needs_dated)
            and all(match[key] == other[key] for key in ("league", "home_id", "away_id"))
            and abs(match["kickoff_utc"] - other["kickoff_utc"]) <= _3_HOURS
        ):
            legacy.add(tuple(sorted((left, right))))
    return [(left, right, None) for left, right in sorted(legacy)] + timed


def _date_links(fixtures, links):
    """Date late same-match proofs. Without its proof a provider row lends no statistics."""
    dated = []
    for left, right, known in links:
        if known is not None:
            kickoff = max(fixtures[left]["kickoff_utc"], fixtures[right]["kickoff_utc"])
            known = _dated(kickoff, known)
        dated.append((left, right, known))
    return dated


def _date_results(fixtures, results):
    """Date late results and late rulings on one match booked twice. Count them by league."""
    if results.empty:
        return results, {}
    results = results.copy()
    late = results.available_utc - results.kickoff_utc > _7_DAYS
    # T126 already gives lottery rows with a football-data counterpart a clock of their own.
    late &= ~(results.source.eq("jc") & results.counterpart_id.str.startswith("fd:", na=False))
    rows = results.loc[late]
    results.loc[late, "available_utc"] = [
        _dated(row.kickoff_utc, row.available_utc) for row in rows.itertuples()
    ]
    if "penalties_available_utc" in results:
        # A shootout belongs to its match. It cannot stay hidden for months after the score.
        known = results.penalties_available_utc.notna()
        results.loc[known, "penalties_available_utc"] = [
            max(row.available_utc, _dated(row.kickoff_utc, row.penalties_available_utc))
            for row in results.loc[known].itertuples()
        ]
    for row in results.attrs.get("cross_day_decisions", ()):
        kickoff = max(fixtures[key]["kickoff_utc"] for key in row["match_ids"])
        known = utc(row["effective_utc"])
        dated = _dated(kickoff, known)
        if dated != known:
            row["effective_utc"] = dated.isoformat()
    return results, rows.league.value_counts().to_dict()


def _groups(fixtures, links, cutoff):
    groups = {}
    for left, right, known in links:
        if (
            known is not None
            and known >= cutoff
            or fixtures[left]["kickoff_utc"] >= cutoff
            or fixtures[right]["kickoff_utc"] >= cutoff
        ):
            continue
        joined = groups.get(left, (left,)) + groups.get(right, (right,))
        members = tuple(sorted(set(joined)))
        if len({fixtures[key]["source"] for key in members}) != len(members):
            raise ValueError("进球定价同场证据含同来源的多个比赛")
        for key in members:
            groups[key] = members
    return groups


def _same_match(row):
    return row["home_id"], row["away_id"], row["kickoff_utc"]


def _stat_value(row):
    if (
        row.value is None
        or not isfinite(row.value)
        or (row.value < 0 and row.stat_key != "goals_prevented")
    ):
        return None
    return row.stat_key, float(row.value)


def _full_stat_value(row):
    return _stat_value(row) or (row.stat_key, None)


def _event_value(row):
    return row.event_type, row.detail or "", row.elapsed, row.extra, row.player_id, row.assist_id


def _coach_cards(session):
    """The provider also books coaches: no player number, and eleven stay on the pitch."""
    tables = inspect(session.connection())
    if not all(tables.has_table(model.__tablename__) for model in (MatchEvent, MatchLineup)):
        return frozenset()
    cards = {}
    query = select(
        MatchEvent.provider_fixture_id,
        MatchEvent.side,
        MatchEvent.record_key,
        MatchEvent.version,
        MatchEvent.value,
    ).where(
        MatchEvent.event_type == "Card",
        MatchEvent.player_id.is_(None),
        func.lower(MatchEvent.detail).in_(_RED_CARDS),
    )
    for *card, value in session.execute(query):
        player = value.get("player") if isinstance(value, dict) else None
        name = coach_name_key(player.get("name")) if isinstance(player, dict) else ""
        if name:
            cards[tuple(card)] = name
    names = defaultdict(set)
    query = select(MatchLineup.provider_fixture_id, MatchLineup.side, MatchLineup.value).where(
        MatchLineup.role == "team",
        MatchLineup.provider_fixture_id.in_({fixture for fixture, *_ in cards}),
    )
    for fixture, side, value in session.execute(query):
        coach = value.get("coach") if isinstance(value, dict) else None
        if isinstance(coach, dict):
            names[fixture, side].add(coach_name_key(coach.get("name")))
    return frozenset(card for card, name in cards.items() if name in names[card[:2]])


def _coach_value(row):
    coach = row.value.get("coach") if isinstance(row.value, dict) else None
    coach_id = coach.get("id") if isinstance(coach, dict) else None
    return coach_id if type(coach_id) is int and coach_id > 0 else None


def _full_coach_value(row):
    coach = _coach_value(row)
    if coach is not None:
        return coach, coach_name_key(row.value["coach"].get("name"))


def _read_observations(
    session,
    fixtures,
    model,
    columns,
    decode,
    *conditions,
    stat_provenance=False,
    require_regular_time=True,
):
    by_match = defaultdict(list)
    if not inspect(session.connection()).has_table(model.__tablename__):
        return by_match
    query = select(
        model.match_id,
        model.team_id,
        model.side,
        model.captured_utc,
        model.available_utc,
        model.availability_basis,
        model.version,
        model.provider,
        model.provider_fixture_id,
        model.record_key,
        *columns,
    ).where(*conditions)
    if require_regular_time:
        query = query.where(model.eligible_90.is_(True), model.extra_time_included.is_(False))
    # Every row of a page repeats its texts and clocks: keep one object of each.
    texts, clocks = {}, {}
    for row in session.execute(query.execution_options(yield_per=4096)):
        match = fixtures[row.match_id]
        if row.team_id != match[f"{row.side}_id"]:
            continue
        kickoff, captured = match["kickoff_utc"], clocks.get(row.captured_utc)
        if captured is None:
            captured = clocks[row.captured_utc] = utc(row.captured_utc)
        if model is MatchLineup:
            if earlier_edition(captured, kickoff, include_boundary=True):
                continue
        elif captured <= kickoff:
            continue
        value = decode(row)
        if value is None:
            continue
        assumption = kickoff, captured, row.available_utc, row.availability_basis
        known = clocks.get(assumption)
        if known is None:
            known = clocks[assumption] = tuple(
                effective_technical_time(*assumption, policy=policy) for policy in POLICIES
            )
        provider, fixture_id, key, side = (
            texts.setdefault(text, text)
            for text in (row.provider, row.provider_fixture_id, row.record_key, row.side)
        )
        value = texts.setdefault(value, value)
        snapshot = None
        if stat_provenance:
            snapshot = (
                row.match_id,
                provider,
                fixture_id,
                side,
                row.endpoint,
                captured,
                row.raw_sha256,
            )
            snapshot = texts.setdefault(snapshot, snapshot)
        by_match[row.match_id].append(
            _Observation(
                captured=captured,
                version=row.version,
                provider=provider,
                fixture_id=fixture_id,
                key=key,
                side=side,
                value=value,
                conservative=known[0],
                three_hours=known[1],
                snapshot=snapshot,
                missing_reason=row.missing_reason if stat_provenance else None,
            )
        )
    return by_match


def _latest(by_match, members, cutoff, policy, *, nonnegative=False):
    selected = {}
    for key in members:
        for item in by_match.get(key, ()):
            known = getattr(item, policy)
            if known is None or known >= cutoff or (nonnegative and item.value[1] < 0):
                continue
            if item.provider == "apif" and not matches_provider_fixture(members, item.fixture_id):
                continue
            logical_key = item.provider, item.fixture_id, item.key
            previous = selected.get(logical_key)
            if previous is None or (item.version, item.captured) > (
                previous[0].version,
                previous[0].captured,
            ):
                selected[logical_key] = (item, known)
    return tuple(selected[key] for key in sorted(selected))


def _stat_tier(provider, statistics):
    if not statistics:
        return "none"
    if provider == "fd":
        return "fd"
    return "xg" if "expected_goals" in statistics else "api"


def _select_provider(rows):
    providers = defaultdict(set)
    for item, _ in rows:
        providers[item.provider].add(item.fixture_id)
    for provider in ("apif", "fd"):
        if len(providers[provider]) == 1:
            return tuple((item, known) for item, known in rows if item.provider == provider)
    return ()


def _events_by_side(rows):
    sides = {}
    has_play = False
    for side in _SIDES:
        penalties = own_goals = 0
        red_minutes = []
        unknown_red_time = False
        for item, _ in rows:
            if item.side != side:
                continue
            kind, detail, elapsed, extra = item.value[:4]
            if kind == "Card" and elapsed is not None and elapsed < 0:
                continue  # Outside play, including pages containing only these cards.
            has_play = True
            detail = detail.casefold()
            penalties += kind == "Goal" and detail == "penalty"
            own_goals += kind == "Goal" and detail == "own goal"
            if kind == "Card" and detail in _RED_CARDS:
                if elapsed is None:
                    unknown_red_time = True
                else:
                    red_minutes.append(elapsed + (extra or 0))
        sides[side] = dict(
            penalties=penalties,
            own_goals=own_goals,
            red_minutes=tuple(sorted(red_minutes)),
            red_fraction=None if unknown_red_time else (90 - min((90, *red_minutes))) / 90,
        )
    return sides if has_play else {side: {} for side in _SIDES}


def _read_event_pages(root):
    pages = defaultdict(list)
    members = {}
    if root is None:
        return pages
    for row in iter_audit(root / AUDIT_FILE):
        if row["endpoint"] != "events" or row["outcome"] != "ingested" or row["record_key"]:
            continue
        try:
            detail = json.loads(row["detail"])
            captured = utc(row["captured_utc"])
        except ValueError:
            continue
        if not isinstance(detail, dict):
            continue
        keys = detail.get("record_keys")
        if (
            detail.get("rejected") != 0
            or not isinstance(keys, list)
            or not all(isinstance(key, str) for key in keys)
        ):
            continue
        keys = frozenset(keys)
        pages[row["provider_fixture_id"]].append((captured, members.setdefault(keys, keys)))
    return dict(pages)


def _whole_event_page(rows, pages, cutoff):
    """Keep current membership, including rows unchanged by the complete response."""
    if not rows:
        return rows, None
    latest_row = max(item.captured for item, _ in rows)
    snapshots = [(stamp, keys) for stamp, keys in pages if latest_row <= stamp < cutoff]
    if not snapshots:
        return rows, None
    stamp = max(stamp for stamp, _ in snapshots)
    choices = {keys for observed, keys in snapshots if observed == stamp}
    if len(choices) != 1:
        return (), stamp
    (keys,) = choices
    # An unavailable new or corrected row makes the full page unfit for use.
    if keys - {item.key for item, _ in rows}:
        return (), stamp
    return tuple((item, seen) for item, seen in rows if item.key in keys), stamp


@lru_cache(maxsize=_HISTORY_CACHE_ENTRIES)
def _season_start(kickoff_day, league, *, legacy):
    season = season_for(kickoff_day, league, legacy=legacy)
    return season_bounds(season, league, legacy=legacy)[0]


class _Schedule:
    """Materialize prior appearances as they became available, in chronological query order."""

    def __init__(self, rows, *, full_profile=False):
        self.full_profile = full_profile
        self._played_queue = iter(sorted(rows, key=lambda row: row["available_utc"]))
        self._played_next = next(self._played_queue, None)
        coaches = []
        for row in rows:
            for side in _SIDES:
                coach = row.get(f"{side}_coach_id")
                if coach is not None:
                    known = max(row["available_utc"], row[f"{side}_coach_available_utc"])
                    name = row.get(f"{side}_coach_name_key", "") if full_profile else ""
                    coaches.append((known, row["kickoff_utc"], row[f"{side}_id"], (coach, name)))
        self._coach_queue = iter(sorted(coaches))
        self._coach_next = next(self._coach_queue, None)
        self._played = defaultdict(list)
        self._coaches = defaultdict(list)

    def advance(self, cutoff):
        while self._played_next is not None and self._played_next["available_utc"] < cutoff:
            row = self._played_next
            for side in _SIDES:
                insort(self._played[row[f"{side}_id"]], row["kickoff_utc"])
            self._played_next = next(self._played_queue, None)
        while self._coach_next is not None and self._coach_next[0] < cutoff:
            _, kickoff, team, coach = self._coach_next
            insort(self._coaches[team], (kickoff, coach))
            self._coach_next = next(self._coach_queue, None)

    def context(self, row, side):
        kickoff = row["kickoff_utc"]
        team = row[f"{side}_id"]
        played = self._played.get(team, ())
        start = _season_start(kickoff.normalize(), row["league"], legacy=not self.full_profile)
        coaches = self._coaches.get(team, ())
        new = False
        if coaches:
            since, latest = coaches[-1]
            for date, coach in reversed(coaches[:-1]):
                if not same_coach(coach, latest):
                    # Match with the newly observed coach is its first appearance.
                    new = len(played) - bisect_left(played, since) < 5
                    break
                since, latest = date, coach
        context = dict(
            rest_days=(kickoff - played[-1]).total_seconds() / 86400 if played else None,
            recent14=len(played) - bisect_left(played, kickoff - _14_DAYS),
            season_games=len(played) - bisect_left(played, start),
            new_coach_first_five=new,
        )
        if self.full_profile:
            state = "unknown" if len(coaches) < 2 else "changed" if new else "unchanged"
            context.update(
                coach_state=state,
                new_coach_first_five=None if state == "unknown" else new,
            )
        return context


def _met_again(rows):
    """Where the same two teams stand again, in either order, within the hours looked at below."""
    days, found = defaultdict(list), set()
    for index, row in enumerate(rows):
        teams = frozenset((row["home_id"], row["away_id"]))
        days[teams].append((row["kickoff_utc"].value, index))
    for meetings in days.values():
        meetings.sort()
        for (earlier, left), (later, right) in pairwise(meetings):
            if later - earlier <= 2 * _3_HOURS.value:
                found.update((left, right))
    return found


def _full_training_rows(rows):
    """Resolve same-score observations only after both scores are known at the fold."""
    # Nearly every match stands alone: only these can share a group or be taken out below.
    doubled = _met_again(rows)
    groups = defaultdict(list)
    for row in (rows[index] for index in sorted(doubled)):
        groups[row["home_id"], row["away_id"], row["kickoff_utc"]].append(row)
    excluded = set()
    previous = defaultdict(deque)
    for home, away, kickoff in groups:
        reverse = previous.get((away, home))
        if reverse:
            while reverse and kickoff - reverse[0] > 2 * _3_HOURS:
                reverse.popleft()
            for other in reverse:
                excluded.update(((away, home, other), (home, away, kickoff)))
        previous[home, away].append(kickoff)

    selected = [row for index, row in enumerate(rows) if index not in doubled]
    for key, group in groups.items():
        if key in excluded:
            continue
        if len(group) == 1:
            selected.append(group[0])
            continue
        if len({(row["home_goals"], row["away_goals"]) for row in group}) > 1:
            continue
        best = min(group, key=lambda row: (SOURCE_PRIORITY.get(row["source"], 99), row["match_id"]))
        best["result_equivalents"] = tuple(
            (row["match_id"], row["league"], row["available_utc"])
            for row in group
            if row is not best
        )
        best["member_ids"] = tuple(sorted({item for row in group for item in row["member_ids"]}))
        selected.append(best)
    return sorted(selected, key=lambda row: (row["kickoff_utc"], row["match_id"]))


class HistoryCorpus:
    """One offline archive scan with independent training and target-time views."""

    def __init__(
        self, session, *, with_absences=False, absence_root=None, date_late=False, new_teams=False
    ):
        fixtures = _read_fixtures(session)
        team_names = dict(session.execute(select(Team.id, Team.name)).all())
        entries, stored = _read_awarded(session)
        listed = awarded_results.bind(entries, stored)
        _set_apart(fixtures, team_names, listed)
        for fixture in fixtures.values():
            for side in _SIDES:
                fixture[side] = team_names[fixture[f"{side}_id"]]
        # Matches keep the names the lottery printed. Only the ids below decide whose past counts.
        self.new_teams = newcomers.read_new_teams(session, absence_root) if new_teams else {}
        self.new_team_matches = newcomers.borrow_histories(fixtures, self.new_teams)
        self._fixtures = fixtures
        self._links = _read_links(session, fixtures)
        self._links += newcomers.proven_pairs(self.new_teams, fixtures, self._links)
        self._results = _read_results(session, fixtures, self._links)
        self.dated_late = None
        if date_late:
            links, self._links = self._links, _date_links(fixtures, self._links)
            self._results, leagues = _date_results(fixtures, self._results)
            proofs = sum(old != new for old, new in zip(links, self._links, strict=True))
            self.dated_late = dict(results=leagues, proofs=proofs)
        usable = set(self._results.match_id) if entries and not self._results.empty else set()
        self.awarded = awarded_results.bind(entries, stored, usable)
        unread = awarded_results.unread_pages(listed)
        self._playoffs = PromotionPlayoffs.read(session)
        self._statistics = _read_observations(
            session,
            fixtures,
            MatchStat,
            (MatchStat.stat_key, MatchStat.value),
            _stat_value,
            MatchStat.endpoint.in_(("csv", "statistics")),
            MatchStat.match_id.not_in(unread),
        )
        bind = session.get_bind()

        def load_full_statistics():
            def read(reader):
                return _read_observations(
                    reader,
                    fixtures,
                    MatchStat,
                    (
                        MatchStat.stat_key,
                        MatchStat.value,
                        MatchStat.endpoint,
                        MatchStat.raw_sha256,
                        MatchStat.missing_reason,
                    ),
                    _full_stat_value,
                    MatchStat.provider == "apif",
                    MatchStat.endpoint == "statistics",
                    MatchStat.match_id.not_in(unread),
                    stat_provenance=True,
                )

            if session.in_transaction():
                return read(session)
            with Session(bind) as reader:
                return read(reader)

        self._full_statistics_loader = load_full_statistics
        coach_cards = _coach_cards(session)

        def event_value(row):
            kind, detail, *when = _event_value(row)
            # The row stays: a complete page is unfit for use when one of its rows is gone.
            card = row.provider_fixture_id, row.side, row.record_key, row.version
            return kind, "" if card in coach_cards else detail, *when

        self._events = _read_observations(
            session,
            fixtures,
            MatchEvent,
            (
                MatchEvent.event_type,
                MatchEvent.detail,
                MatchEvent.elapsed,
                MatchEvent.extra,
                MatchEvent.player_id,
                MatchEvent.assist_id,
            ),
            event_value,
            MatchEvent.endpoint == "events",
            MatchEvent.match_id.not_in(unread),
        )
        self._coaches = _read_observations(
            session,
            fixtures,
            MatchLineup,
            (MatchLineup.value,),
            _coach_value,
            MatchLineup.endpoint == "lineups",
            MatchLineup.role == "team",
        )

        def load_full_coaches():
            def read(reader):
                return _read_observations(
                    reader,
                    fixtures,
                    MatchLineup,
                    (MatchLineup.value,),
                    _full_coach_value,
                    MatchLineup.endpoint == "lineups",
                    MatchLineup.role == "team",
                    require_regular_time=False,
                )

            if session.in_transaction():
                return read(session)
            with Session(bind) as reader:
                return read(reader)

        self._full_coaches_loader = load_full_coaches
        self._event_page_loader = lambda: _read_event_pages(absence_root)
        self._absences = AbsenceHistory.read(session, root=absence_root) if with_absences else None

    @cached_property
    def _split_results(self):
        """The rows that stand alone, each with its clock, the frame of all others, and its notes.

        A link, an open identity question, a ruling or a football-data counterpart
        makes a row depend on the cutoff. Any other row only waits for its own score.
        """
        results, tied = self._results, {entry.match_id for entry in self.awarded}
        if results.empty:
            return [], results, {}
        # pandas copies these long lists at every step: hand them over where they are read.
        notes = {key: value for key, value in results.attrs.items() if isinstance(value, list)}
        overlaps = notes.get("pending_fd_identity_overlaps", ())
        tied.update(key for left, right, _ in self._links for key in (left, right))
        tied.update(row[key] for row in overlaps for key in ("match_id", "fd_candidate_id"))
        results = results.copy(deep=False)
        results.attrs = {key: value for key, value in results.attrs.items() if key not in notes}
        dependent = results.match_id.isin(tied)
        dependent |= results.source.eq("jc") & results.counterpart_id.notna()
        alone = results[~dependent & (results.available_utc > results.kickoff_utc)]
        rows = [self._shared(row) for row in alone.to_dict("records")]
        for row in rows:
            row["member_ids"] = (row["match_id"],)
        return [(row["available_utc"].value, row) for row in rows], results[dependent], notes

    def _shared(self, row):
        """Point at the texts and clocks of the fixture table: do not keep a second copy."""
        fixture = self._fixtures.get(row["match_id"], row)
        for field in ("match_id", "source", "league", "kickoff_utc", "home", "away"):
            if fixture.get(field) == row[field]:
                row[field] = fixture[field]
        return row

    def _eligible_results(self, cutoff, source=None):
        source = self._results if source is None else source
        if source.empty:
            return source
        # T126 may be absent during development. The formal replay is gated upstream.
        restore = getattr(availability, "restore_fd_counterpart_availability", None)
        if restore is not None:
            source = restore(source, cutoff)
        return _known_training_history(source, cutoff)

    def _known_results(self, cutoff):
        """Results to learn from and to score. A ruling is not one of them."""
        rows, awarded = self._published_results(cutoff)
        if not awarded:
            return rows
        entries = {_same_match(row): entry for row, entry in awarded}
        learned = []
        for row in rows:
            entry = entries.get(_same_match(row))
            row = row if entry is None else entry.learned(row)
            if row is not None:
                learned.append(row)
        return learned

    def _published_awards(self, cutoff):
        return self._published_results(cutoff, awards_only=True)[1]

    def official_results(self, cutoff, rows):
        """Standings and cup progress count a ruling, even for a match nobody finished."""
        awarded = self._published_awards(utc(cutoff))
        if not awarded:
            return rows
        listed = {_same_match(row) for row, _ in awarded}
        return [
            *(row for row in rows if _same_match(row) not in listed),
            *(entry.official(row) for row, entry in awarded),
        ]

    def _calendar(self, rows, cutoff, policy, metric_profile):
        """A match without a usable score teaches no strength, but both teams did play that day."""
        full_profile = metric_profile == FULL_METRIC_PROFILE
        abandoned = [
            row
            for row, entry in self._published_awards(cutoff)
            if entry.kind in ("abandoned", "unknown_90")
        ]
        if not full_profile:
            abandoned = without(abandoned, learn_only())
        for row in abandoned:
            self._add_technical(
                row,
                cutoff,
                policy,
                extended_technical=full_profile,
                metric_profile=metric_profile,
            )
        return _Schedule([*rows, *abandoned] if abandoned else rows, full_profile=full_profile)

    def _published_results(self, cutoff, *, awards_only=False):
        """Select one visible result per group and pair it with any visible ruling."""
        entries = {e.match_id: e for e in self.awarded if e.reason is None and e.score is not None}
        if awards_only and not entries:
            return [], []
        alone, rest, notes = self._split_results
        at = utc(cutoff).value
        selected = [] if awards_only else [dict(row) for clock, row in alone if clock < at]
        visible = self._eligible_results(cutoff, rest)
        if visible.empty and not selected:
            return [], []
        groups = _groups(self._fixtures, self._links, cutoff)
        if notes.get("pending_fd_identity_overlaps"):
            representatives = {key: groups.get(key, (key,))[0] for key in visible.match_id}
            visible.attrs = notes
            visible = exclude_pending_fd_overlaps(visible, groups=representatives, as_of=cutoff)
            visible.attrs = {}
        if awards_only:
            members = {member for key in entries for member in groups.get(key, (key,))}
            visible = visible[visible.match_id.isin(members)]
        available = defaultdict(list)
        rulings = {}
        for row in visible.to_dict("records"):
            self._shared(row)
            members = groups.get(row["match_id"], (row["match_id"],))
            # A link can predate the listed source's score. The link alone proves no ruling.
            if row["match_id"] in entries:
                rulings[members] = entries[row["match_id"]]
            row["member_ids"] = members
            if len(members) == 1:
                selected.append(row)
            else:
                available[members].append(row)
        for rows in available.values():
            if (
                not any(row["source"] in ("jc", "fd") for row in rows)
                and len({(row["home_goals"], row["away_goals"]) for row in rows}) > 1
            ):
                # Same cutoff conflict policy as the formal reader for paired API labels.
                continue
            best = min(rows, key=lambda row: (_SOURCE_RANK.get(row["source"], 99), row["match_id"]))
            selected.append(best)
        if not awards_only:
            self._playoffs.mark(selected)
        selected.sort(key=lambda row: (row["kickoff_utc"], row["match_id"]))
        if not rulings:
            return selected, []
        return selected, [
            (row, rulings[row["member_ids"]]) for row in selected if row["member_ids"] in rulings
        ]

    @cached_property
    def _full_statistics(self):
        return self._full_statistics_loader()

    @cached_property
    def _full_coaches(self):
        return self._full_coaches_loader()

    @cached_property
    def _event_pages(self):
        return self._event_page_loader()

    def event_page(self, members, cutoff):
        """The whole page the team statistics read, with the players' numbers."""
        events = _select_provider(_latest(self._events, members, cutoff, CONSERVATIVE))
        if events:
            pages = self._event_pages.get(events[0][0].fixture_id, ())
            events, _ = _whole_event_page(events, pages, cutoff)
        return tuple(item for item, _ in events)

    def event_clocks(self, members):
        """Every moment from which event_page can answer differently for these matches."""
        items = [item for member in members for item in self._events.get(member, ())]
        clocks = {item.conservative for item in items if item.conservative is not None}
        for fixture_id in {item.fixture_id for item in items}:
            clocks.update(stamp for stamp, _ in self._event_pages.get(fixture_id, ()))
        return clocks

    def _full_team_stats(self, members, cutoff, policy, numeric):
        latest = _latest(self._full_statistics, members, cutoff, policy)
        nonempty = {}
        for member in members:
            for item in self._full_statistics.get(member, ()):
                known = getattr(item, policy)
                if (
                    item.provider == "apif"
                    and known is not None
                    and known < cutoff
                    and matches_provider_fixture(members, item.fixture_id)
                    and item.value[1] is not None
                    and item.missing_reason != "partial_null_retained"
                ):
                    nonempty[item.snapshot] = min(nonempty.get(item.snapshot, known), known)
        selected = {
            (item.provider, item.fixture_id, item.key): (item, seen) for item, seen in numeric
        }
        api = _select_provider(tuple(pair for pair in latest if pair[0].provider == "apif"))
        census = {
            key: dict.fromkeys(("original", "zeroed", "missing"), 0) for key in TEAM_BLANK_METRICS
        }
        census_times = []
        sides = {item.side for item, _ in api}
        by_side_key = {(item.side, item.value[0]): (item, seen) for item, seen in api}
        for side in sides:
            for key in TEAM_BLANK_METRICS:
                pair = by_side_key.get((side, key))
                state = "missing"
                if pair is not None:
                    item, seen = pair
                    value = item.value[1]
                    if value is not None and item.missing_reason != "partial_null_retained":
                        state = "original"
                    elif (
                        value is None
                        and item.missing_reason == "null"
                        and item.snapshot in nonempty
                    ):
                        value, state = 0.0, "zeroed"
                        seen = max(seen, nonempty[item.snapshot])
                    logical = item.provider, item.fixture_id, item.key
                    selected.pop(logical, None)
                    if value is not None:
                        selected[logical] = (replace(item, value=(key, value)), seen)
                census[key][state] += 1
        census_times.extend(seen for _, seen in api)
        return tuple(selected.values()), census, max(census_times, default=None)

    @cached_property
    def _kept_technical(self):
        return {}

    def _technical(self, members, cutoff, policy, **options):
        """_add_technical for a row of these matches. Every reading shares it: never write to it.

        It can change only when one of their records becomes known. Most matches have
        long passed the last one, so a later cutoff finds the same.
        """
        key = members, policy, tuple(options.values())
        since, until, fields = self._kept_technical.get(key, (0, 0, None))
        at = cutoff.value
        if fields is None or not since < at <= until:
            clocks = self._technical_clocks(members, policy, options["metric_profile"])
            index = bisect_left(clocks, at)
            since = clocks[index - 1] if index else pd.Timestamp.min.value
            until = clocks[index] if index < len(clocks) else pd.Timestamp.max.value
            fields = {"member_ids": members}
            self._add_technical(fields, cutoff, policy, **options)
            del fields["member_ids"]
            self._kept_technical[key] = since, until, fields
        return fields

    def _technical_clocks(self, members, policy, metric_profile):
        """When each record of these matches becomes known, in order."""
        observed = [self._statistics, self._events]
        if metric_profile == FULL_METRIC_PROFILE:
            observed += [self._full_statistics, self._full_coaches]
        else:
            observed.append(self._coaches)
        items = [item for pages in observed for key in members for item in pages.get(key, ())]
        clocks = {getattr(item, policy) for item in items} - {None}
        if metric_profile == FULL_METRIC_PROFILE:
            fixtures = {event.fixture_id for key in members for event in self._events.get(key, ())}
            pages = (page for key in fixtures for page in self._event_pages.get(key, ()))
            clocks.update(stamp for stamp, _ in pages)
        return sorted(clock.value for clock in clocks)

    def _add_technical(
        self, row, cutoff, policy, *, extended_technical=False, metric_profile=LEGACY_METRIC_PROFILE
    ):
        members = row["member_ids"]
        numeric = _latest(
            self._statistics,
            members,
            cutoff,
            policy,
            nonnegative=not extended_technical,
        )
        if metric_profile == FULL_METRIC_PROFILE:
            converted, census, census_time = self._full_team_stats(members, cutoff, policy, numeric)
            stats = _select_provider(converted)
            row["team_blank_counts"] = census
            row["team_blank_available_utc"] = census_time
        else:
            stats = _select_provider(numeric)
        events = _select_provider(_latest(self._events, members, cutoff, policy))
        full_profile = metric_profile == FULL_METRIC_PROFILE
        coach_rows = self._full_coaches if full_profile else self._coaches
        coaches = _select_provider(_latest(coach_rows, members, cutoff, policy))
        event_page_seen = None
        if full_profile and events:
            fixture_id = events[0][0].fixture_id
            events, event_page_seen = _whole_event_page(
                events, self._event_pages.get(fixture_id, ()), cutoff
            )
        stat_provider = stats[0][0].provider if stats else None
        events_by_side = _events_by_side(events)
        statistics = {side: {} for side in _SIDES}
        for item, _ in stats:
            stat, value = item.value
            statistics[item.side][stat] = value
        tiers = []
        for side in _SIDES:
            tier = _stat_tier(stat_provider, statistics[side])
            tiers.append(tier)
            coach = max(
                ((item, seen) for item, seen in coaches if item.side == side),
                key=lambda pair: (pair[0].captured, pair[0].version),
                default=None,
            )
            row[f"{side}_stats"] = statistics[side]
            row[f"{side}_stat_tier"] = tier
            row[f"{side}_events"] = events_by_side[side]
            identity = coach[0].value if coach is not None else None
            if full_profile:
                identity, row[f"{side}_coach_name_key"] = identity or (None, "")
            row[f"{side}_coach_id"] = identity
            row[f"{side}_coach_available_utc"] = coach[1] if coach is not None else None
        row["stat_tier"] = max(tiers, key=("none", "fd", "api", "xg").index)
        technical_clocks = [seen for _, seen in (*stats, *events)]
        if event_page_seen is not None:
            technical_clocks.append(event_page_seen)
        row["technical_available_utc"] = max(
            (*technical_clocks, *(seen for _, seen in coaches)), default=None
        )
        if extended_technical:
            row["earned_technical_available_utc"] = max(technical_clocks, default=None)

    @cached_property
    def _technical_links(self):
        indexed = defaultdict(list)
        for link in self._links:
            for match_id in link[:2]:
                indexed[match_id].append(link)
        return indexed

    @cached_property
    def first_full_team_technical_utc(self):
        first = min(
            (
                item.conservative
                for observations in self._full_statistics.values()
                for item in observations
                if item.conservative is not None
            ),
            default=None,
        )
        legacy = self.first_team_technical_utc
        return min(first, legacy) if first is not None and legacy is not None else first or legacy

    @cached_property
    def first_team_technical_utc(self):
        """Earliest conservative team-stat evidence, before identity/result checks."""
        return min(
            (
                item.conservative
                for observations in self._statistics.values()
                for item in observations
                if item.conservative is not None
            ),
            default=None,
        )

    def technical_revisions(self, row, *, metric_profile=LEGACY_METRIC_PROFILE):
        """Return team-stat versions at their conservative availability cutoffs."""
        match_id = row["match_id"]
        earned_feature_names(extended=True, metric_profile=metric_profile)
        return self._cached_technical_revisions(
            match_id,
            tuple(row.get("member_ids", (match_id,))),
            metric_profile,
            tuple(row.get("result_equivalents", ()))
            if metric_profile == FULL_METRIC_PROFILE
            else (),
        )

    @cached_property
    def _cached_technical_revisions(self):
        return lru_cache(maxsize=_HISTORY_CACHE_ENTRIES)(self._technical_revisions)

    def _technical_revisions(
        self, match_id, members, metric_profile=LEGACY_METRIC_PROFILE, equivalents=()
    ):
        available = {
            item.conservative
            for evidence in (self._statistics, self._events)
            for member in members
            for item in evidence.get(member, ())
            if item.conservative is not None
        }
        if metric_profile == FULL_METRIC_PROFILE:
            available.update(
                item.conservative
                for member in members
                for item in self._full_statistics.get(member, ())
                if item.conservative is not None
            )
            fixture_ids = {
                event.fixture_id for member in members for event in self._events.get(member, ())
            }
            available.update(
                stamp for fixture in fixture_ids for stamp, _ in self._event_pages.get(fixture, ())
            )
        links = tuple(
            link
            for left in members
            for link in self._technical_links.get(left, ())
            if link[0] == left and link[1] in members
        )
        available.update(known for _, _, known in equivalents)
        for left, right, known in links:
            available.update(self._fixtures[key]["kickoff_utc"] for key in (left, right))
            if known is not None:
                available.add(known)

        revisions = []
        for known in sorted(available):
            cutoff = known + pd.Timedelta(nanoseconds=1)
            groups = _groups(self._fixtures, links, cutoff)
            group = groups.get(match_id, (match_id,))
            for other, _, observed in equivalents:
                if observed < cutoff:
                    group = tuple(sorted(set(group).union(groups.get(other, (other,)))))
            version = {"member_ids": group}
            self._add_technical(
                version,
                cutoff,
                CONSERVATIVE,
                extended_technical=True,
                metric_profile=metric_profile,
            )
            if not revisions and version["stat_tier"] == "none":
                continue
            # Coach rows are used by the long-term model, not by earned form.
            version = {
                key: value
                for key, value in version.items()
                if key.endswith(("_stats", "_stat_tier", "_events")) or key == "stat_tier"
            }
            if not revisions or revisions[-1][1] != version:
                revisions.append((known.value, version))
        return tuple(revisions)

    def view(
        self,
        as_of,
        *,
        policy=CONSERVATIVE,
        with_schedule=True,
        extended_technical=False,
        metric_profile=LEGACY_METRIC_PROFILE,
        left_out=frozenset(),
    ):
        """One representative label per verified component, known strictly before as_of.

        Only the full version reads the competitions registered with history_only. It does
        without the leagues in left_out.
        """
        _check_policy(policy)
        earned_feature_names(extended=extended_technical, metric_profile=metric_profile)
        cutoff = utc(as_of)
        full_profile = metric_profile == FULL_METRIC_PROFILE
        rows = without(self._known_results(cutoff), left_out if full_profile else learn_only())
        if full_profile:
            rows = _full_training_rows(rows)
        options = dict(extended_technical=extended_technical, metric_profile=metric_profile)
        observed = [self._statistics, self._events]
        observed += [self._full_statistics, self._full_coaches] if full_profile else [self._coaches]
        # Most rows have no technical page and no list; those share one read-only blank.
        blank, unknown = {"member_ids": ()}, {}
        self._add_technical(blank, cutoff, policy, **options)
        del blank["member_ids"]
        for row in rows:
            if any(member in pages for member in row["member_ids"] for pages in observed):
                row.update(self._technical(row["member_ids"], cutoff, policy, **options))
            else:
                row.update(blank)
            if self._absences is not None:
                archive = self._absence_reader(metric_profile)
                cells = archive.cells(row, cutoff, mode="training")
                if cells["home_absence"]["source"] is None:
                    cells = unknown.setdefault(cells["home_absence"]["reason"], cells)
                row.update(cells)
        if not with_schedule:
            return rows
        schedule = self._calendar(rows, cutoff, policy, metric_profile)
        for row in rows:
            schedule.advance(row["kickoff_utc"])
            for side in _SIDES:
                row[f"{side}_context"] = schedule.context(row, side)
        return rows

    def matches(self, since, as_of, *, policy=CONSERVATIVE):
        """Select scored fixtures for a replay horizon without using their labels in targets."""
        _check_policy(policy)
        lower, upper = utc(since), utc(as_of)
        rows = without(self._known_results(upper), learn_only())
        rows = [row for row in rows if row["kickoff_utc"] >= lower]
        for row in rows:
            self._add_technical(row, upper, policy)
        return rows

    def fixture(self, match_id):
        """Return the verified schedule identity without any result or observed statistics."""
        row = self._fixtures.get(match_id)
        return {key: row[key] for key in _FIXTURE_FIELDS if key in row} if row else None

    def truncated(self, as_of, *, policy=CONSERVATIVE, inclusive_absences=False):
        """Drop records outside the policy's visible archive before recomputing a fit.

        The immutable database stays untouched. A retained assumed observation
        follows its effective cutoff clock, regardless of its archived fetch time.
        """
        _check_policy(policy)
        cutoff = utc(as_of)
        cropped = object.__new__(HistoryCorpus)
        cropped._fixtures = {
            key: dict(row) for key, row in self._fixtures.items() if row["kickoff_utc"] < cutoff
        }
        cropped._results = self._eligible_results(cutoff).copy(deep=True)
        cropped.awarded = self.awarded
        cropped._playoffs = self._playoffs
        provenance = cropped._results.attrs
        if provenance.get("pending_fd_identity_overlaps"):
            retained = set(cropped._results.match_id)
            provenance["pending_fd_identity_overlaps"] = [
                row
                for row in provenance["pending_fd_identity_overlaps"]
                if row["match_id"] in retained and row["fd_candidate_id"] in retained
            ]
        if provenance.get("cross_day_decisions"):
            provenance["cross_day_decisions"] = [
                row
                for row in provenance["cross_day_decisions"]
                if utc(row["effective_utc"]) < cutoff
            ]
        cropped._links = [
            (left, right, seen)
            for left, right, seen in self._links
            if left in cropped._fixtures
            and right in cropped._fixtures
            and (seen is None or seen < cutoff)
        ]

        def available_observations(by_match):
            visible = {}
            for key, rows in by_match.items():
                if key not in cropped._fixtures:
                    continue
                selected = [
                    row
                    for row in rows
                    if (seen := getattr(row, policy)) is not None and seen < cutoff
                ]
                if selected:
                    visible[key] = selected
            return visible

        cropped._statistics = available_observations(self._statistics)
        cropped._full_statistics_loader = lambda: available_observations(self._full_statistics)
        cropped._events = available_observations(self._events)
        cropped._coaches = available_observations(self._coaches)
        cropped._full_coaches_loader = lambda: available_observations(self._full_coaches)
        cropped._event_page_loader = lambda: {
            fixture: [page for page in pages if page[0] < cutoff]
            for fixture, pages in self._event_pages.items()
        }
        absence_cutoff = cutoff + pd.Timedelta(nanoseconds=1) if inclusive_absences else cutoff
        cropped._absences = (
            self._absences.truncated(absence_cutoff) if self._absences is not None else None
        )
        return cropped

    def targets(
        self,
        as_of,
        fixtures,
        *,
        policy=CONSERVATIVE,
        history=None,
        absence_mode=None,
        metric_profile=LEGACY_METRIC_PROFILE,
    ):
        """Prepare only pregame identity and context using history known at each cutoff."""
        _check_policy(policy)
        at = utc(as_of)
        full_profile = metric_profile == FULL_METRIC_PROFILE
        known = (
            self.view(
                at,
                policy=policy,
                with_schedule=False,
                extended_technical=full_profile,
                metric_profile=metric_profile,
            )
            if history is None
            else history
        )
        schedule = self._calendar(known, at, policy, metric_profile)
        entries = list(enumerate(fixtures))
        targets = [None] * len(entries)
        for index, row in sorted(entries, key=lambda pair: pair[1]["kickoff_utc"]):
            target = {key: row[key] for key in _FIXTURE_FIELDS if key in row}
            target["kickoff_utc"] = utc(target["kickoff_utc"])
            schedule.advance(min(at, target["kickoff_utc"]))
            for side in _SIDES:
                target[f"{side}_context"] = schedule.context(target, side)
            targets[index] = target
        return (
            self.target_absences(
                at, targets, absence_mode=absence_mode, metric_profile=metric_profile
            )
            if absence_mode is not None
            else targets
        )

    def truncated_absence_receipts(self, as_of):
        """Independently remove unavailable target receipts for the strict replay audit."""
        if self._absences is None:
            raise ValueError("未读取归档伤停名单")
        cropped = copy(self)
        cropped._absences = self._absences.truncated(utc(as_of), actual_only=True)
        return cropped

    def _absence_reader(self, metric_profile):
        if metric_profile == FULL_METRIC_PROFILE and isinstance(self._absences, AbsenceHistory):
            return self._absences.full
        return self._absences

    def target_absences(
        self, as_of, targets, *, absence_mode="strict", metric_profile=LEGACY_METRIC_PROFILE
    ):
        """Attach only real pregame captures, or enforce the narrower audit cutoff."""
        if absence_mode not in TARGET_MODES:
            raise ValueError("未知的进球定价伤停回放口径")
        return self._target_absences(as_of, targets, absence_mode, metric_profile)

    def optimistic_reference_absences(self, as_of, targets):
        """Attach hindsight observations for an explicitly enabled offline reference."""
        return self._target_absences(as_of, targets, OPTIMISTIC_REFERENCE)

    def _target_absences(self, as_of, targets, mode, metric_profile=LEGACY_METRIC_PROFILE):
        if self._absences is None:
            raise ValueError("未读取归档伤停名单")
        cutoff = utc(as_of)
        archive = self._absence_reader(metric_profile)
        return [dict(row, **archive.cells(row, cutoff, mode=mode)) for row in targets]


def load_corpus(database, *, with_absences=False, date_late=False, new_teams=False):
    """Open the existing archive as an immutable read-only SQLite file.

    Only the full version passes date_late. An early week, in the replay or in the training
    rows of a daily run, then reads the old matches that this archive stored months later.
    """
    path = Path(database).resolve(strict=True)
    uri = path.as_uri() + "?mode=ro&immutable=1"
    engine = create_engine("sqlite+pysqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
    try:
        with Session(engine) as session:
            session.connection().exec_driver_sql("PRAGMA query_only=ON")
            return HistoryCorpus(
                session,
                with_absences=with_absences,
                absence_root=path.parent,
                date_late=date_late,
                new_teams=new_teams,
            )
    finally:
        engine.dispose()


def future_rows_used(rows, as_of):
    """Count selected result rows with an effective clock outside the fit cutoff."""
    cutoff = utc(as_of)
    return sum(
        any(
            seen is not None and seen >= cutoff
            for seen in (
                row["available_utc"],
                row.get("technical_available_utc"),
                row.get("team_blank_available_utc"),
                *(row.get(f"{side}_absence", {}).get("available_utc") for side in _SIDES),
            )
        )
        for row in rows
    )
