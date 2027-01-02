"""Cutoff-scoped API-Football player strengths, official XI and absence effects."""

import json
import sqlite3
from array import array
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from functools import cached_property, lru_cache, partial
from math import isfinite
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import and_, create_engine, inspect, or_, select
from sqlalchemy.orm import Session

from zucai.models import Match, MatchEvent, MatchLineup
from zucai.predict.base import utc
from zucai.predict.goal_pricing import awarded_results
from zucai.predict.goal_pricing.absence_history import SIDES, AbsenceHistory
from zucai.predict.goal_pricing.history import (
    CONSERVATIVE,
    _date_links,
    _read_awarded,
    _read_fixtures,
    _read_links,
    effective_technical_time,
)
from zucai.predict.goal_pricing.model import _visible
from zucai.predict.goal_pricing.t263_halves import HalfHistory
from zucai.predict.goal_pricing.t263_referees import RefereeHistory
from zucai.predict.goal_pricing.t263_transfers import TransferHistory, TransfersMissing
from zucai.stats_audit import iter_audit
from zucai.stats_match_identity import earlier_edition, matches_provider_fixture

# Order is part of the coefficient diagnostics. Only these documented inputs
# are read from the nested player record.
_PLAYER_FIELDS = {
    "rating": (),
    "shots": ("shots", "total"),
    "shots_on_target": ("shots", "on"),
    "key_passes": ("passes", "key"),
    "successful_dribbles": ("dribbles", "success"),
    "fouls_drawn": ("fouls", "drawn"),
    "offsides": ("offsides",),
    "tackles": ("tackles", "total"),
    "interceptions": ("tackles", "interceptions"),
    "blocks": ("tackles", "blocks"),
    "duels_won": ("duels", "won"),
    "fouls_committed": ("fouls", "committed"),
    "saves": ("goals", "saves"),
    "goals_prevented": ("goals", "prevented"),
}
PLAYER_FEATURES = tuple(_PLAYER_FIELDS)
_FULL_PLAYER_FIELDS = {
    **_PLAYER_FIELDS,
    "passes": ("passes", "total"),
    "passes_accurate": ("passes", "accuracy"),
    "duels": ("duels", "total"),
    "dribble_attempts": ("dribbles", "attempts"),
    "dribbled_past": ("dribbles", "past"),
    "yellow_cards": ("cards", "yellow"),
    "red_cards": ("cards", "red"),
    "penalties_won": ("penalty", "won"),
    "penalties_committed": ("penalty", "commited"),
    "penalties_missed": ("penalty", "missed"),
    "penalties_saved": ("penalty", "saved"),
    "substitute": ("games", "substitute"),
    "captain": ("games", "captain"),
    "goals": ("goals", "total"),
    "assists": ("goals", "assists"),
    "goals_conceded": ("goals", "conceded"),
    "penalties_scored": ("penalty", "scored"),
}
FULL_PLAYER_FEATURES = tuple(_FULL_PLAYER_FIELDS)
_AVERAGES = ("rating",)
_INDICATORS = ("substitute", "captain")
_UNSCALED = frozenset((*_AVERAGES, *_INDICATORS))
_INDICATOR_COLUMNS = tuple(FULL_PLAYER_FEATURES.index(name) for name in _INDICATORS)
PLAYER_BLANK_METRICS = tuple(
    name for name in FULL_PLAYER_FEATURES if name not in {"rating", "goals_prevented", *_INDICATORS}
)
_KEEPER_COUNTS = ("saves", "penalties_saved")
_KEEPER_METRICS = (*_KEEPER_COUNTS, "goals_prevented")
_BLANK_COLUMNS = tuple(FULL_PLAYER_FEATURES.index(name) for name in PLAYER_BLANK_METRICS)
_KEEPER_BLANK_COLUMNS = tuple(PLAYER_BLANK_METRICS.index(name) for name in _KEEPER_COUNTS)
_BLANK_BITS = {name: 1 << index for index, name in enumerate(PLAYER_BLANK_METRICS)}
_BLANK_BIT_VALUES = np.asarray(list(_BLANK_BITS.values()), dtype=np.int64)
_POSITION = {
    "G": "G",
    "GK": "G",
    "D": "D",
    "DF": "D",
    "M": "M",
    "MF": "M",
    "F": "F",
    "FW": "F",
}
_ZERO = (0.0, 0.0)
_DAY = pd.Timedelta(days=1)
_NANOSECOND = pd.Timedelta(nanoseconds=1)
# Eleven players for ninety minutes make 990. Two of them sent off at kickoff still leave 810.
MIN_SIDE_MINUTES = 800
MOVED_PLAYERS = 6
_OTHER = {"home": "away", "away": "home"}


@lru_cache(maxsize=65536)
def _capture_time(value):
    return utc(value)


@lru_cache(maxsize=65536)
def _historical_time(kickoff, captured, available, basis):
    return effective_technical_time(kickoff, captured, available, basis, policy=CONSERVATIVE)


def _before(when, cutoff):
    return when is not None and when < cutoff


def _path(data, *keys):
    for key in keys:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def _number(raw, *, negative=False):
    if isinstance(raw, bool):
        return np.nan
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return np.nan
    return value if isfinite(value) and (negative or value >= 0) else np.nan


def _scaled_metrics(stats, rating, position, minutes, *, full_metrics):
    values = []
    blanks = 0
    fields = _FULL_PLAYER_FIELDS if full_metrics else _PLAYER_FIELDS
    for feature, keys in fields.items():
        if feature == "rating":
            raw = rating
        elif feature in _KEEPER_METRICS and position != "G":
            raw = None
        else:
            raw = _path(stats, *keys)
            if feature == "goals_prevented" and raw is None:
                raw = _path(stats, "goals", "goals_prevented")
            if feature in _INDICATORS:
                raw = int(raw) if type(raw) is bool else None
            if full_metrics and raw is None:
                blanks |= _BLANK_BITS.get(feature, 0)
        value = _number(raw, negative=(feature == "goals_prevented"))
        if not full_metrics or feature not in _UNSCALED:
            value = value * 90 / minutes
        values.append(value)
    return tuple(values), blanks


def _per90(stats, rating, position, minutes, *, full_metrics=False):
    return _scaled_metrics(stats, rating, position, minutes, full_metrics=full_metrics)[0]


@dataclass(frozen=True, slots=True)
class _Appearance:
    player: int
    minutes: float
    position: str | None
    per90: tuple | array
    starter: bool
    blanks: int = 0


@dataclass(frozen=True, slots=True)
class _Record:
    fixture: str
    captured: pd.Timestamp
    available: pd.Timestamp
    effective: pd.Timestamp | None
    sha256: str
    location: str
    role: str
    player: int | None
    version: int
    pregame: bool
    appearance: _Appearance | None
    lineup_position: str | None = None
    name: str | None = None


@lru_cache(maxsize=4096)
def _shared_text(value):
    # Whole squads repeat the same immutable provenance strings. The cache
    # retains only the most recent values rather than interning every path.
    return value


def _decode(row, *, full_metrics=False):
    if row.role == "start" and (type(row.player_id) is not int or row.player_id <= 0):
        return None
    captured = _capture_time(row.captured_utc)
    if earlier_edition(captured, _capture_time(row.kickoff_utc)):
        return None
    published = _capture_time(row.available_utc) if row.available_utc else None
    available = max(captured, published) if published is not None else captured
    effective = _historical_time(row.kickoff_utc, captured, published, row.availability_basis)
    appearance = None
    if row.role == "player_stats":
        if type(row.player_id) is not int or row.player_id <= 0:
            return None
        # Keep each observation as read; blank encoding is decided after cutoff
        # and latest-version selection, using the visible records of both teams.
        block = _path(row.value, "statistics")
        if not isinstance(block, list) or len(block) != 1:
            return None
        stats = block[0]
        minutes = _number(row.minutes)
        if not 0 < minutes <= 120:
            return None
        position = _POSITION.get(row.position)
        per90, blanks = _scaled_metrics(
            stats, row.rating, position, minutes, full_metrics=full_metrics
        )
        appearance = _Appearance(
            row.player_id,
            minutes,
            position,
            # Keep full-precision doubles without one Python object per metric.
            array("d", per90) if full_metrics else per90,
            _path(stats, "games", "substitute") is False,
            blanks,
        )
    return _Record(
        _shared_text(row.provider_fixture_id) if full_metrics else row.provider_fixture_id,
        captured,
        available,
        effective,
        _shared_text(row.raw_sha256) if full_metrics else row.raw_sha256,
        _shared_text(row.raw_location) if full_metrics else row.raw_location,
        _shared_text(row.role) if full_metrics else row.role,
        row.player_id,
        row.version,
        row.captured_before_kickoff,
        appearance,
        _POSITION.get(row.position) if full_metrics and row.role == "start" else None,
        _shared_text(name)
        if full_metrics and isinstance(name := _path(row.value, "player", "name"), str)
        else None,
    )


def _read_records(session, *, full_metrics=False, unread=(), no_lineups=()):
    records = defaultdict(list)
    if not inspect(session.connection()).has_table(MatchLineup.__tablename__):
        return records
    model = MatchLineup
    fields = (
        "match_id",
        "side",
        "provider_fixture_id",
        "captured_utc",
        "available_utc",
        "availability_basis",
        "raw_sha256",
        "raw_location",
        "role",
        "player_id",
        "version",
        "captured_before_kickoff",
        "minutes",
        "rating",
        "position",
        "value",
    )
    query = (
        select(*(getattr(model, field) for field in fields), Match.kickoff_utc)
        .join(Match, Match.match_id == model.match_id)
        .where(
            model.provider == "apif",
            or_(
                and_(
                    model.endpoint == "players",
                    model.role == "player_stats",
                    model.eligible_90.is_(True),
                    model.extra_time_included.is_(False),
                    model.match_id.not_in(unread),
                ),
                # Pregame lineups are attached to scheduled matches with
                # period_basis=unknown. Their roster does not use a period.
                and_(
                    model.endpoint == "lineups",
                    model.role.in_(("start", "team")),
                    model.match_id.not_in(no_lineups),
                ),
            ),
            or_(
                and_(model.side == "home", model.team_id == Match.home_team_id),
                and_(model.side == "away", model.team_id == Match.away_team_id),
            ),
        )
        .execution_options(yield_per=4096)
    )
    for row in session.execute(query):
        if (record := _decode(row, full_metrics=full_metrics)) is not None:
            records[row.match_id, row.side].append(record)
    return records


def _read_booked(session):
    """Who scored or was carded for each side, and when that was known."""
    booked = defaultdict(list)
    model = MatchEvent
    if not inspect(session.connection()).has_table(model.__tablename__):
        return booked
    query = (
        select(
            model.match_id,
            model.provider_fixture_id,
            model.side,
            model.player_id,
            model.captured_utc,
            model.available_utc,
            model.availability_basis,
            Match.kickoff_utc,
        )
        .join(Match, Match.match_id == model.match_id)
        .where(
            model.provider == "apif",
            model.endpoint == "events",
            # Own goals credit the other club, and missed penalties are not goals.
            or_(
                and_(model.event_type == "Goal", model.detail.in_(("Normal Goal", "Penalty"))),
                and_(
                    model.event_type == "Card",
                    model.detail.in_(
                        ("Yellow Card", "Red Card", "Second Yellow Card", "Yellow Red Card")
                    ),
                ),
            ),
            or_(
                and_(model.side == "home", model.team_id == Match.home_team_id),
                and_(model.side == "away", model.team_id == Match.away_team_id),
            ),
            model.player_id > 0,
        )
    )
    for row in session.execute(query.execution_options(yield_per=4096)):
        captured = _capture_time(row.captured_utc)
        if captured <= _capture_time(row.kickoff_utc):
            # A replay can keep the same fixture id. Match the event filter in history.
            continue
        published = _capture_time(row.available_utc) if row.available_utc else None
        known = _historical_time(row.kickoff_utc, captured, published, row.availability_basis)
        if known is not None:
            booked[row.match_id, row.provider_fixture_id].append(
                (row.side, row.player_id, known, captured)
            )
    return booked


def _swapped_since(page, events, captured):
    """Decide once on the first capture of a run, never from a later partial revision."""
    seen = max((row.effective for _, row in page if row.effective is not None), default=None)
    if seen is None:
        return None
    squads = {side: {row.player for s, row in page if s == side} for side in SIDES}
    since = None
    for side, player, known, collected in events:
        if known > seen and collected > captured:
            continue
        if player in squads[side]:
            return None
        if player in squads[_OTHER[side]]:
            since = max(since or seen, known)
    return since


def _swapped_versions(rows, events):
    """The archive keeps only changes. Backfills can become visible before the original page."""
    pages = defaultdict(list)
    for side, row in rows:
        pages[row.captured].append((side, row))
    written = {}
    turns = {}
    since = None
    for captured, page in sorted(pages.items()):
        # Compare the original labels, including players unchanged in the last response.
        moved = {row.player for side, row in page if written.get(row.player) == _OTHER[side]}
        if not written or len(moved) >= MOVED_PLAYERS:
            since = _swapped_since(page, events, captured)
        if since is not None:
            turns[captured] = since
        written.update((row.player, side) for side, row in page)
    return turns


def _turn_captures(captures, fixture, rows):
    """A receipt may repeat any older page without adding a single starter row."""
    corrected = {side: [] for side in SIDES}
    for side in SIDES:
        for receipt in captures.get((fixture, side), ()):
            # Never use another fixture's roster or a later change to place this receipt.
            clubs = {s: set() for s in SIDES}
            for club, row in rows:
                if row.captured <= receipt.captured and row.player in receipt.starters:
                    clubs[club].add(row.player)
            other = _OTHER[side]
            destination = other if len(clubs[other]) > len(clubs[side]) else side
            corrected[destination].append(receipt)
    for side in SIDES:
        captures[fixture, side] = corrected[side]


def _turn_swapped(records, booked, captures):
    """Test the two roles independently. Team rows, including coaches, keep their side."""
    turned = set()
    for (match, fixture), events in booked.items():
        for role in ("start", "player_stats"):
            rows = [
                (side, row)
                for side in SIDES
                for row in records.get((match, side), ())
                if row.role == role and row.fixture == fixture
            ]
            if not rows:
                continue
            turns = _swapped_versions(rows, events)
            if not turns:
                continue
            for side in SIDES:
                records[match, side] = [
                    row
                    for row in records.get((match, side), ())
                    if row.role != role or row.fixture != fixture
                ]
            corrected = []
            for side, row in rows:
                if (since := turns.get(row.captured)) is not None:
                    side = _OTHER[side]
                    # A late backfill must not reveal the correction before its evidence.
                    if row.effective is not None and row.effective < since:
                        row = replace(row, effective=since)
                records[match, side].append(row)
                corrected.append((side, row))
            if role == "start":
                _turn_captures(captures, fixture, corrected)
            turned.add((match, role))
    return turned


def _blank_census():
    return np.zeros((len(PLAYER_BLANK_METRICS), 3), dtype=np.int64)


def _blank_receipt(counts):
    return {
        metric: dict(original=original, zeroed=zeroed, missing=missing)
        for metric, (original, zeroed, missing) in zip(
            PLAYER_BLANK_METRICS, counts.tolist(), strict=True
        )
    }


def _normalize_blanks(home, away, *, counts=None):
    """Infer a blank's meaning from applicable observations of the same match."""
    players = (*home, *away)
    if not players:
        return home, away
    values = np.asarray([player.per90 for player in players])[:, _BLANK_COLUMNS]
    applicable = np.ones(values.shape, dtype=bool)
    applicable[:, _KEEPER_BLANK_COLUMNS] = np.asarray(
        [player.position == "G" for player in players]
    )[:, None]
    observed = applicable & np.isfinite(values)
    blank_flags = np.asarray([player.blanks for player in players], dtype=np.int64)
    blanks = applicable & ((blank_flags[:, None] & _BLANK_BIT_VALUES) != 0)
    explicit = ((values == 0) & observed).any(axis=0)
    has_values = observed.any(axis=0)
    implicit = has_values & ~explicit & blanks.any(axis=0)
    fields_to_zero = implicit | (~has_values & (implicit.sum() > explicit.sum()))
    zeroed = blanks & fields_to_zero
    if counts is not None:
        counts[:, 0] += observed.sum(axis=0)
        counts[:, 1] += zeroed.sum(axis=0)
        counts[:, 2] += (applicable & ~(observed | zeroed)).sum(axis=0)
    updated = list(players)
    for index in np.flatnonzero(zeroed.any(axis=1)):
        player = players[index]
        per90 = list(player.per90)
        for field in np.flatnonzero(zeroed[index]):
            per90[_BLANK_COLUMNS[field]] = 0.0
        updated[index] = replace(player, per90=tuple(per90))
    return tuple(updated[: len(home)]), tuple(updated[len(home) :])


def _team_vector(players, *, full_metrics=False):
    if len(players) < 11:
        return None
    per90 = np.asarray([player.per90 for player in players])
    minutes = np.asarray([player.minutes / 90 for player in players])
    totals = np.nansum(per90 * minutes[:, None], 0)
    if full_metrics:
        # The fit uses the sum of minute-weighted player contributions.
        # Flags instead count players in either role once per appearance.
        flags = per90[:, _INDICATOR_COLUMNS]
        totals[list(_INDICATOR_COLUMNS)] = np.where(
            np.isfinite(flags).all(axis=0), np.count_nonzero(flags > 0, axis=0), np.nan
        )
    return np.where(np.isfinite(per90).any(axis=0), totals, np.nan)


@dataclass(frozen=True)
class _Ridge:
    weights: np.ndarray
    intercepts: np.ndarray
    n_sides: int
    feature_names: tuple[str, ...] = PLAYER_FEATURES
    observed_counts: tuple[int, ...] | None = None
    blank_counts: dict | None = None

    @property
    def coefficients(self):
        result = {
            "n_sides": self.n_sides,
            "attack": dict(zip(self.feature_names, self.weights[:, 0].tolist(), strict=True)),
            "defense": dict(zip(self.feature_names, self.weights[:, 1].tolist(), strict=True)),
            "attack_intercept": float(self.intercepts[0]),
            "defense_intercept": float(self.intercepts[1]),
        }
        if self.observed_counts is not None:
            result["observed_counts"] = dict(
                zip(self.feature_names, self.observed_counts, strict=True)
            )
        if self.blank_counts is not None:
            result["blank_counts"] = self.blank_counts
        return result


def _fit_ridge(samples, targets, ridge, *, feature_names=PLAYER_FEATURES, blank_counts=None):
    count = len(samples)
    features = len(feature_names)
    full_metrics = feature_names == FULL_PLAYER_FEATURES
    if not count:
        return _Ridge(
            np.zeros((features, 2)),
            np.zeros(2),
            0,
            feature_names,
            (0,) * features if full_metrics else None,
            blank_counts,
        )
    observed = np.isfinite(samples)
    seen_counts = observed.sum(axis=0)
    seen = seen_counts.clip(min=1)
    mean = np.where(observed, samples, 0).sum(axis=0) / seen
    centered = np.where(observed, samples - mean, 0)
    scale = np.sqrt((centered**2).sum(axis=0) / seen)
    scale[scale < 1e-12] = 1
    # Missing columns have no effect on the centered fit. Convert back to
    # per-unit weights before applying individual, per-90 contributions.
    x = centered / scale
    y = np.asarray(targets)
    y_mean = y.mean(axis=0)
    slopes = np.linalg.solve(x.T @ x + count * ridge * np.eye(features), x.T @ (y - y_mean))
    weights = slopes / scale[:, None]
    return _Ridge(
        weights,
        y_mean - mean @ weights,
        count,
        feature_names,
        tuple(seen_counts.tolist()) if full_metrics else None,
        blank_counts,
    )


@dataclass(frozen=True, slots=True)
class _LineupCapture:
    captured: pd.Timestamp
    effective: pd.Timestamp | None
    kickoff: pd.Timestamp | None
    sha256: str
    location: str
    starters: tuple
    bench: tuple = ()


def _read_lineup_captures(path, records, fixtures):
    captures = defaultdict(list)
    shared = {}

    def player_ids(values):
        return tuple(sorted(shared.setdefault(n, n) for n in map(int, values)))

    clocks, kickoffs = defaultdict(list), defaultdict(set)
    for (match, side), rows in records.items():
        for row in rows:
            if row.role != "player_stats":
                clocks[row.fixture, side, row.captured, row.sha256].append(row.effective)
                kickoffs[row.fixture].add(fixtures[match]["kickoff_utc"])
    for row in iter_audit(path):
        if row.get("endpoint") != "lineups" or row.get("outcome") != "ingested":
            continue
        try:
            detail = json.loads(row["detail"])
            captured = utc(row["captured_utc"])
        except (KeyError, TypeError, ValueError):
            continue
        keys = detail.get("valid_keys") if isinstance(detail, dict) else None
        if (
            not isinstance(keys, list)
            or not all(isinstance(key, str) for key in keys)
            or detail.get("rejected")
        ):
            continue
        for side in SIDES:
            if f"{side}:team" not in keys:
                continue
            prefix = f"{side}:start:"
            ids = [key.removeprefix(prefix) for key in keys if key.startswith(prefix)]
            if any(not player.isascii() or not player.isdecimal() for player in ids):
                continue
            prefix = f"{side}:bench:"
            bench = [key.removeprefix(prefix) for key in keys if key.startswith(prefix)]
            fixture, sha256, location = (
                shared.setdefault(row[field], row[field])
                for field in ("provider_fixture_id", "raw_sha256", "raw_location")
            )
            starts = kickoffs[fixture]
            kickoff = next(iter(starts)) if len(starts) == 1 else None
            clocks_for_capture = clocks.get((fixture, side, captured, sha256))
            if clocks_for_capture is not None:
                effective = max(
                    (time for time in clocks_for_capture if time is not None), default=None
                )
            elif kickoff is not None:
                # A receipt for an unchanged roster may have no new row
                # identifying the collection basis. Wait until both clock
                # interpretations permit its use in historical lineups.
                effective = max(
                    _historical_time(kickoff, captured, captured, "captured"),
                    _historical_time(kickoff, captured, None, "backfilled"),
                )
            else:
                effective = None
            captures[fixture, side].append(
                _LineupCapture(
                    captured,
                    effective,
                    kickoff,
                    sha256,
                    location,
                    player_ids(ids),
                    player_ids(player for player in bench if player.isdecimal()),
                )
            )
    return captures


def _lineup_evidence(players, captured, sha256, location):
    return dict(
        player_ids=list(players),
        captured_utc=captured.isoformat(),
        raw_sha256=sha256,
        raw_location=location,
    )


@dataclass(frozen=True, slots=True)
class _Lineup:
    players: tuple
    evidence: dict
    positions: tuple = ()
    bench: tuple = ()


def _lineup_positions(rows, players, captured):
    chosen = {}
    for row in rows:
        if row.role != "start" or row.player not in players or row.captured > captured:
            continue
        old = chosen.get(row.player)
        if old is None or (row.captured, row.version) > (old.captured, old.version):
            chosen[row.player] = row
    return tuple(
        (player, row.lineup_position) for player, row in chosen.items() if row.lineup_position
    )


def _complete_lineup(rows, *, with_positions=False):
    if not rows:
        return None
    newest = max(row.captured for row in rows)
    snapshots = {row.sha256 for row in rows if row.captured == newest}
    if len(snapshots) != 1:
        return None
    selected = [row for row in rows if row.captured == newest and row.role == "start"]
    players = tuple(sorted({row.player for row in selected}))
    if len(players) != 11 or len(selected) != len(players):
        return None
    return _Lineup(
        players,
        _lineup_evidence(players, newest, selected[0].sha256, selected[0].location),
        _lineup_positions(selected, players, newest) if with_positions else (),
    )


def _archived_lineup(rows, captures, cutoff, *, pregame, with_positions=False):
    if not rows:
        return None
    visible = [
        capture
        for capture in captures
        if _before(capture.captured if pregame else capture.effective, cutoff)
    ]
    newest_row = max(row.captured for row in rows)
    newest = max((capture.captured for capture in visible), default=None)
    if newest is None or newest < newest_row:
        return _complete_lineup(rows, with_positions=with_positions)
    latest = {capture for capture in visible if capture.captured == newest}
    if len(latest) != 1:
        return None
    (capture,) = latest
    # Storage retains older versions for unchanged starters. The ingest audit
    # proves the latest whole-page membership; each ID must still have a row
    # from this verified fixture that was observed by that capture.
    proven = {row.player for row in rows if row.role == "start" and row.captured <= newest}
    if len(capture.starters) != 11 or len(set(capture.starters)) != 11:
        return None
    new_rows = [row for row in rows if row.captured == newest]
    if set(capture.starters) - proven or any(row.sha256 != capture.sha256 for row in new_rows):
        return None
    if pregame and not new_rows:
        # The audit alone cannot prove a newer capture was marked pregame.
        # An unchanged roster may still use the earlier verified observation.
        verified = [item for item in visible if item.captured <= newest_row]
        earlier = _archived_lineup(
            rows, verified, cutoff, pregame=True, with_positions=with_positions
        )
        return earlier if earlier and earlier.players == capture.starters else None
    return _Lineup(
        capture.starters,
        _lineup_evidence(capture.starters, newest, capture.sha256, capture.location),
        _lineup_positions(rows, capture.starters, newest) if with_positions else (),
        capture.bench,
    )


class PlayerHistory:
    """One read-only archive scan for both offline replay and online inference."""

    def __init__(
        self,
        records,
        fixtures,
        links,
        absences,
        lineup_captures,
        *,
        full_metrics=False,
        transfers=None,
        referees=RefereeHistory,
        halves=HalfHistory,
    ):
        self._records = records
        self._fixtures = fixtures
        self._source_links = tuple(links)
        self._links = defaultdict(list)
        for left, right, seen in self._source_links:
            self._links[left].append((right, seen))
            self._links[right].append((left, seen))
        self._absences = absences or AbsenceHistory()
        if full_metrics:
            self._absences = self._absences.full
        self._lineup_captures = lineup_captures
        self._read_transfers = transfers
        self._read_referees = referees
        self._read_halves = halves
        self.full_metrics = full_metrics
        self.feature_names = FULL_PLAYER_FEATURES if full_metrics else PLAYER_FEATURES
        self._player_available = self._available_from(players_only=True)
        self.first_player_observation = min(self._player_available.values(), default=None)
        self._squad_available = self._available_from(players_only=False)
        self.cache_token = object()
        self._revision_clocks = {}
        self._match_cache = {}
        self.swapped_pages = ()

    @cached_property
    def transfers(self):
        """Who left and who joined each team. Only versions with this input open the list."""
        if self._read_transfers is None:
            raise TransfersMissing("这份球员历史没有带转会名单")
        return self._read_transfers()

    @cached_property
    def referees(self):
        """Who refereed each match. Without the name files every referee is unknown."""
        return self._read_referees()

    @cached_property
    def halves(self):
        """Each match half by half. Without the monthly files none has been measured."""
        return self._read_halves()

    def _available_from(self, *, players_only):
        available = {}
        for (match, _), rows in self._records.items():
            first = min(
                (
                    row.effective
                    for row in rows
                    if row.effective is not None
                    and (not players_only or row.appearance is not None)
                ),
                default=None,
            )
            if first is not None:
                available[match] = min(first, available.get(match, first))
        # Record the earliest time each counterpart can contribute useful
        # evidence. Actual selection still resolves links at each strict cutoff.
        pending = list(available)
        while pending:
            match = pending.pop()
            for other, seen in self._links.get(match, ()):
                first = max(available[match], seen) if seen is not None else available[match]
                if other not in available or first < available[other]:
                    available[other] = first
                    pending.append(other)
        return available

    def _known(self, rows, cutoff, *, players_only):
        available = self._player_available if players_only else self._squad_available
        return _visible(
            (
                row
                for row in rows
                if ((first := available.get(row["match_id"])) is not None and first < cutoff)
                or (
                    self.full_metrics
                    and any(
                        known < cutoff and _before(available.get(other), cutoff)
                        for other, _, known in row.get("result_equivalents", ())
                    )
                )
            ),
            cutoff,
        )

    def snapshot_rows(self, rows, cutoff):
        """Keep only games that could supply player or past-lineup evidence."""
        return self._known(rows, cutoff, players_only=False)

    @classmethod
    def read(cls, database, *, with_absences=True, full_metrics=False, date_late=False):
        path = Path(database).resolve(strict=True)
        uri = path.as_uri() + "?mode=ro&immutable=1"
        engine = create_engine("sqlite+pysqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
        try:
            with Session(engine) as session:
                session.connection().exec_driver_sql("PRAGMA query_only=ON")
                absences = (
                    AbsenceHistory.read(session, root=path.parent, with_players=True)
                    if with_absences
                    else None
                )
                fixtures = _read_fixtures(session)
                listed = awarded_results.bind(*_read_awarded(session))
                unread = awarded_results.unread_pages(listed)
                no_lineups = {
                    e.match_id
                    for e in listed
                    if e.reason is None and (e.wrong or e.kind == "swapped_pages")
                }
                records = _read_records(
                    session, full_metrics=full_metrics, unread=unread, no_lineups=no_lineups
                )
                # Resolve the original receipt clocks before moving either side.
                captures = _read_lineup_captures(
                    path.parent / "state/audit/stats_ingest_audit.csv", records, fixtures
                )
                turned = _turn_swapped(records, _read_booked(session), captures)
                links = _read_links(session, fixtures)
                history = cls(
                    records,
                    fixtures,
                    _date_links(fixtures, links) if date_late else links,
                    absences,
                    captures,
                    full_metrics=full_metrics,
                    transfers=partial(TransferHistory.read, path),
                    referees=partial(RefereeHistory.read, path),
                    halves=partial(HalfHistory.read, path),
                )
                history.swapped_pages = tuple(sorted(turned))
                return history
        finally:
            engine.dispose()

    def truncated(self, cutoff, *, inclusive_absences=False):
        """Independently remove future observations for replay cutoff audits."""
        at = utc(cutoff)
        records = {
            key: retained
            for key, rows in self._records.items()
            if (
                retained := [
                    row
                    for row in rows
                    if _before(row.effective, at) or (row.pregame and row.available < at)
                ]
            )
        }
        links = [edge for edge in self._source_links if edge[2] is None or edge[2] < at]
        captures = {
            key: retained
            for key, observations in self._lineup_captures.items()
            if (
                retained := [
                    capture
                    for capture in observations
                    if _before(capture.effective, at)
                    or (capture.kickoff is not None and capture.captured < min(capture.kickoff, at))
                ]
            )
        }
        return PlayerHistory(
            records,
            self._fixtures,
            links,
            self._absences.truncated(
                at + _NANOSECOND if inclusive_absences else at, actual_only=not self.full_metrics
            ),
            captures,
            full_metrics=self.full_metrics,
            transfers=lambda: self.transfers.truncated(at),
            referees=lambda: self.referees.truncated(at),
            halves=lambda: self.halves.truncated(at),
        )

    def _members(self, target, cutoff):
        match_id = target["match_id"]
        identity = self._fixtures.get(match_id)
        fields = ("league", "home_id", "away_id")
        if (
            identity is None
            or any(target[field] != identity[field] for field in fields)
            or utc(target["kickoff_utc"]) != identity["kickoff_utc"]
        ):
            return ()
        # A target from the end-of-replay fixture table can contain counterpart
        # links verified after its prediction cutoff. Resolve locally as of cutoff.
        members = {match_id}
        if self.full_metrics:
            members.update(
                other for other, _, known in target.get("result_equivalents", ()) if known < cutoff
            )
        pending = list(members)
        while pending:
            for match, known in self._links.get(pending.pop(), ()):
                if (known is None or known < cutoff) and match not in members:
                    members.add(match)
                    pending.append(match)
        return tuple(sorted(members))

    def _available(self, members, side, cutoff, *, player_stats=False, pregame=False):
        records = [
            row
            for match in members
            for row in self._records.get((match, side), ())
            if (row.role == "player_stats") == player_stats
            and (
                row.pregame and row.available < cutoff
                if pregame
                else _before(row.effective, cutoff)
            )
            and matches_provider_fixture(members, row.fixture)
        ]
        return records if len({row.fixture for row in records}) == 1 else []

    def _latest_players(self, members, side, kickoff, cutoff):
        # Version numbers start over on the opposite side of a corrected page.
        versions = {}
        for row in self._available(members, side, cutoff, player_stats=True):
            if row.captured <= kickoff:
                continue
            old = versions.get(row.player)
            if old is None or (row.captured, row.version) > (old.captured, old.version):
                versions[row.player] = row
        return versions

    def _appearances(self, members, side, kickoff, cutoff):
        versions = self._latest_players(members, side, kickoff, cutoff)
        squad = tuple(versions[player].appearance for player in sorted(versions))
        if self.full_metrics and sum(p.minutes for p in squad) < MIN_SIDE_MINUTES:
            # The page stopped halfway, or lists only some of those who played.
            return ()
        return squad

    def _match_appearances(self, members, kickoff, cutoff, *, counts=None):
        sides = tuple(self._appearances(members, side, kickoff, cutoff) for side in SIDES)
        if not self.full_metrics:
            return sides
        normalized = _normalize_blanks(*sides, counts=counts)
        return tuple(
            self._normalize_flags(members, side, cutoff, squad)
            for side, squad in zip(SIDES, normalized, strict=True)
        )

    def _normalize_flags(self, members, side, cutoff, squad):
        """Check each side independently, after selecting the visible appearances."""
        substitute, captain = _INDICATOR_COLUMNS
        too_many_starters = sum(p.starter for p in squad) > 11
        has_captain = any(p.per90[captain] == 1 for p in squad)
        if not squad or (not too_many_starters and has_captain):
            return squad

        lineup = self._lineup(members, side, cutoff) if too_many_starters else None
        updated = []
        for player in squad:
            # Other cutoffs can see the same player record with a different XI.
            per90 = array("d", player.per90)
            starter = player.starter
            if lineup is not None:
                starter = player.player in lineup.players
                per90[substitute] = 0.0 if starter else 1.0
            elif too_many_starters:
                starter = False
                per90[substitute] = np.nan
            if not has_captain:
                per90[captain] = np.nan
            updated.append(replace(player, per90=per90, starter=starter))
        return tuple(updated)

    def blank_counts(self, rows, cutoff):
        """Recount the full-profile census for the score-visible match cohort without fitting."""
        if not self.full_metrics:
            raise ValueError("球员空值换算统计只适用于完整指标清单")
        at = utc(cutoff)
        counts = _blank_census()
        for row in self._known(rows, at, players_only=True):
            self._match_appearances(
                self._members(row, at), utc(row["kickoff_utc"]), at, counts=counts
            )
        return _blank_receipt(counts)

    def _lineup(self, members, side, cutoff, *, pregame=False):
        rows = self._available(members, side, cutoff, pregame=pregame)
        captures = self._lineup_captures.get((rows[0].fixture, side), ()) if rows else ()
        return _archived_lineup(
            rows, captures, cutoff, pregame=pregame, with_positions=self.full_metrics
        )

    def _match_data(self, members, kickoff, at):
        """Cache immutable full-profile observations between visibility changes."""
        if members not in self._revision_clocks:
            clocks = set()
            for match in members:
                for side in SIDES:
                    for record in self._records.get((match, side), ()):
                        if record.effective is not None:
                            clocks.add(record.effective)
                        if record.role != "player_stats":
                            clocks.update(
                                capture.effective
                                for capture in self._lineup_captures.get((record.fixture, side), ())
                                if capture.effective is not None
                            )
            self._revision_clocks[members] = sorted(clocks)
        key = members, kickoff, bisect_left(self._revision_clocks[members], at)
        if key not in self._match_cache:
            self._match_cache[key] = self._prepare_match(members, kickoff, at)
        return self._match_cache[key]

    def _prepare_match(self, members, kickoff, at):
        census = _blank_census()
        appearances = self._match_appearances(members, kickoff, at, counts=census)
        vectors, teams = [], []
        for side, squad in zip(SIDES, appearances, strict=True):
            vectors.append(_team_vector(squad, full_metrics=True))
            lineup = self._lineup(members, side, at)
            starters = lineup.players if lineup else tuple(p.player for p in squad if p.starter)
            minutes = {p.player: p.minutes for p in squad}
            match = _TeamMatch(
                kickoff,
                minutes if len(minutes) >= 11 else None,
                starters if len(starters) == 11 else (),
                lineup.positions if lineup else (),
            )
            roster = tuple(set(minutes).union(starters)) if minutes or len(starters) == 11 else ()
            teams.append((side, roster, match))
        players = (*appearances[0], *appearances[1])
        return _PlayerMatch(
            census.astype(np.int32),
            vectors,
            teams,
            tuple((p.player, p.position) for p in players),
            np.asarray([p.minutes for p in players]),
            np.asarray([p.per90 for p in players]),
        )

    def fit(self, as_of, month_rows, earned_targets, *, ridge=1.0):
        """Fit attack and prevention weights against actual and earned goals at UTC month start."""
        at = utc(as_of)
        cutoff = at.normalize().replace(day=1)
        if not isfinite(ridge) or ridge <= 0:
            raise ValueError("球员分量回归收缩常数须大于 0")
        samples, targets = [], []
        counts = _blank_census() if self.full_metrics else None
        if self.first_player_observation is None or self.first_player_observation >= cutoff:
            return PlayerFold(
                self,
                cutoff,
                _fit_ridge(
                    samples,
                    targets,
                    ridge,
                    feature_names=self.feature_names,
                    blank_counts=_blank_receipt(counts) if counts is not None else None,
                ),
            )
        rows = list(month_rows)
        earned = np.asarray(earned_targets, dtype=float)
        if earned.shape != (len(rows), 2):
            raise ValueError("球员回归的应得进球与比赛未逐场对应")
        targets_by_match = {
            row["match_id"]: expected for row, expected in zip(rows, earned, strict=True)
        }
        for row in self._known(rows, cutoff, players_only=True):
            expected = targets_by_match[row["match_id"]]
            kickoff = utc(row["kickoff_utc"])
            members = self._members(row, cutoff)
            actual = np.asarray([row[f"{side}_goals"] for side in SIDES], dtype=float)
            # Giving the two outcomes equal weight in squared loss is equivalent
            # to fitting their mean. Prevention is the negative of goals against.
            values = (actual + np.where(np.isfinite(expected), expected, actual)) / 2
            if self.full_metrics:
                match = self._match_data(members, kickoff, cutoff)
                counts += match.blank_counts
                vectors = match.vectors
            else:
                appearances = self._match_appearances(members, kickoff, cutoff, counts=counts)
                vectors = [_team_vector(team) for team in appearances]
            for index, vector in enumerate(vectors):
                if vector is not None and np.isfinite(vector).any():
                    samples.append(vector)
                    targets.append((values[index], -values[1 - index]))
        return PlayerFold(
            self,
            cutoff,
            _fit_ridge(
                samples,
                targets,
                ridge,
                feature_names=self.feature_names,
                blank_counts=_blank_receipt(counts) if counts is not None else None,
            ),
        )


@dataclass(slots=True)
class _Totals:
    weighted: np.ndarray
    minutes: np.ndarray
    positions: Counter


@dataclass(frozen=True, slots=True)
class _TeamMatch:
    kickoff: pd.Timestamp
    minutes: dict | None
    starters: tuple
    starter_positions: tuple = ()


@dataclass(frozen=True, slots=True)
class _PlayerMatch:
    blank_counts: np.ndarray
    vectors: list
    teams: list
    identities: tuple
    minutes: np.ndarray
    per90: np.ndarray


def _weighted_observations(batch):
    values = np.concatenate([game.per90 for game, _ in batch])
    minutes = np.concatenate([game.minutes * decay for game, decay in batch])[:, None]
    observed = np.isfinite(values)
    return minutes, np.where(observed, values, 0) * minutes, observed * minutes


def _add_batch(batch, players, positions):
    """Multiply per-90 data in blocks, preserving the original order of additions."""
    if not batch:
        return
    minutes, weighted, counted = _weighted_observations(batch)
    i = 0
    for game, _ in batch:
        for player, position in game.identities:
            item = players[player]
            item.weighted += weighted[i]
            item.minutes += counted[i]
            if position is not None:
                item.positions[position] += float(minutes[i, 0])
                group = positions[position]
                group.weighted += weighted[i]
                group.minutes += counted[i]
            i += 1
    batch.clear()


def _add_lineup_totals(games, players, positions):
    """Accumulate one month's full history in the same order as _add_batch."""
    index = {}
    for game, _ in games:
        for player, _ in game.identities:
            index.setdefault(player, len(index))
    sums = np.zeros((len(index), len(FULL_PLAYER_FEATURES)))
    counts = np.zeros_like(sums)
    lines = defaultdict(Counter)
    for start in range(0, len(games), 512):
        block = games[start : start + 512]
        minutes, weighted, counted = _weighted_observations(block)
        ids = []
        by_position = defaultdict(list)
        for game, _ in block:
            for player, position in game.identities:
                i = len(ids)
                ids.append(index[player])
                if position is not None:
                    lines[player][position] += float(minutes[i, 0])
                    by_position[position].append(i)
        # Unbuffered adds apply even repeated player indices in input order.
        rows = np.asarray(ids)
        np.add.at(sums, rows, weighted)
        np.add.at(counts, rows, counted)
        for position, indices in by_position.items():
            group = positions[position]
            rows = np.asarray(indices)
            for total, matrix in ((group.weighted, weighted), (group.minutes, counted)):
                # Carry the running total into the first add. A reduction per
                # block followed by one addition would change the grouping.
                data = matrix[rows]
                data[0] = total + data[0]
                np.add.accumulate(data, axis=0, out=data)
                total[:] = data[-1]
    for player, i in index.items():
        players[player] = _Totals(sums[i], counts[i], lines[player])


def _totals(feature_names=PLAYER_FEATURES):
    feature_count = len(feature_names)
    return _Totals(np.zeros(feature_count), np.zeros(feature_count), Counter())


def _add(totals, player, weight):
    weighted_minutes = weight * player.minutes
    observed = np.isfinite(player.per90)
    totals.weighted += np.where(observed, player.per90, 0) * weighted_minutes
    totals.minutes += observed * weighted_minutes
    if player.position is not None:
        totals.positions[player.position] += weighted_minutes


def _position_priors(positions):
    return {
        position: np.divide(
            group.weighted,
            group.minutes,
            out=np.zeros_like(group.weighted),
            where=group.minutes > 0,
        )
        for position, group in positions.items()
    }


def _scores(players, positions, weights, shrinkage_minutes):
    priors = _position_priors(positions)
    no_prior = np.zeros(weights.shape[0])
    scores = {}
    for player, totals in players.items():
        if not totals.minutes.any():
            continue
        position = totals.positions.most_common(1)[0][0] if totals.positions else None
        prior = priors.get(position, no_prior)
        denominator = totals.minutes + shrinkage_minutes
        per90 = np.divide(
            totals.weighted + shrinkage_minutes * prior,
            denominator,
            out=prior.copy(),
            where=denominator > 0,
        )
        scores[player] = tuple((per90 @ weights).tolist())
    return scores


def _for_output(cell):
    return {
        field: value.isoformat() if isinstance(value, pd.Timestamp) else value
        for field, value in cell.items()
    }


class _Squads:
    def __init__(
        self,
        scores,
        teams,
        cutoff,
        half_life_days,
        lineup_matches,
        *,
        rosters=None,
        player_positions=None,
    ):
        self.scores = scores
        self.teams = teams
        self.cutoff = cutoff
        self.half_life_days = half_life_days
        self.lineup_matches = lineup_matches
        self.rosters = rosters
        self.player_positions = player_positions
        self._priors = {}
        self._typical = {}
        self._shares = {}

    def _decay(self, kickoff):
        return 2 ** (-(self.cutoff - kickoff) / _DAY / self.half_life_days)

    def typical(self, team):
        if team in self._typical:
            return self._typical[team]
        recent = [row for row in self.teams.get(team, ()) if row.starters][-self.lineup_matches :]
        self._typical[team] = self.recent_strength(team, recent)
        return self._typical[team]

    def recent_strength(self, team, recent):
        values, weights = [], []
        for row in recent:
            strength, _ = self.lineup_strength(team, row.starters, positions=row.starter_positions)
            if strength is not None:
                values.append(strength)
                weights.append(self._decay(row.kickoff))
        value = tuple(np.average(values, axis=0, weights=weights)) if values else None
        return value, len(values)

    def _club_priors(self, team, *, extra_players=()):
        members = self.rosters.get(team, set())
        added = tuple(
            sorted(
                player
                for player in extra_players
                if player not in members and player in self.scores
            )
        )
        key = (team, added)
        if key not in self._priors:
            groups = defaultdict(list)
            for player in sorted(members.union(added)):
                if (score := self.scores.get(player)) is not None:
                    groups[None].append(score)
                    if (position := self.player_positions.get(player)) is not None:
                        groups[position].append(score)
            self._priors[key] = {
                position: tuple(np.mean(values, axis=0)) for position, values in groups.items()
            }
        return self._priors[key]

    def _imputed_strength(self, player, priors, *, position=None):
        position = position or self.player_positions.get(player)
        if position is not None and position in priors:
            return priors[position], "position_mean"
        if None in priors:
            return priors[None], "team_mean"
        return None, "strength_unavailable"

    def lineup_strength(self, team, players, *, positions=()):
        strengths = [self.scores.get(player) for player in players]
        missing = [index for index, score in enumerate(strengths) if score is None]
        imputed = 0
        if missing and self.rosters is not None:
            priors = self._club_priors(team, extra_players=players)
            known_positions = dict(positions)
            for index in missing:
                player = players[index]
                strengths[index], _ = self._imputed_strength(
                    player, priors, position=known_positions.get(player)
                )
                imputed += strengths[index] is not None
        if imputed != len(missing):
            return None, imputed
        return tuple(sum(score[axis] for score in strengths) for axis in range(2)), imputed

    def minutes_share(self, team):
        if team in self._shares:
            return self._shares[team]
        weighted_minutes = defaultdict(float)
        total = 0.0
        for row in self.teams.get(team, ()):
            if row.minutes is None:
                continue
            weight = self._decay(row.kickoff)
            total += 90 * weight
            for player, minutes in row.minutes.items():
                weighted_minutes[player] += min(minutes, 90) * weight
        shares = {player: minutes / total for player, minutes in weighted_minutes.items()}
        self._shares[team] = shares
        return shares

    def absence(self, team, missing):
        if missing is None:
            return (None, None), None
        minutes = self.minutes_share(team) if missing else {}
        details = []
        for player in missing:
            share, strength = minutes.get(player), self.scores.get(player)
            basis = "measured"
            if self.rosters is not None:
                if share is None:
                    share, strength, basis = 0.0, _ZERO, "no_observed_minutes_share"
                elif strength is None:
                    strength, basis = self._imputed_strength(player, self._club_priors(team))
            effect = (
                tuple(share * value for value in strength)
                if (share is not None and strength is not None)
                else (None, None)
            )
            detail = dict(
                player_id=player, minutes_share=share, attack=effect[0], defense=effect[1]
            )
            if self.rosters is not None:
                detail["strength_basis"] = basis
            details.append(detail)
        total = tuple(
            sum((row[key] for row in details), 0.0)
            if all(row[key] is not None for row in details)
            else None
            for key in ("attack", "defense")
        )
        return total, details


class PlayerFold:
    def __init__(self, history, cutoff, regression):
        self.history = history
        self.cutoff = cutoff
        self.regression = regression
        self._state = None

    @property
    def coefficients(self):
        return self.regression.coefficients

    def clear_squads(self):
        self._state = None

    def _squads(
        self, rows, at, half_life_days, shrinkage_minutes, lineup_matches, *, lineup_cache=None
    ):
        key = (id(rows), at, half_life_days, shrinkage_minutes, lineup_matches)
        if lineup_cache is not None:
            key = (self, key)
            if key in lineup_cache:
                lineup_cache.move_to_end(key)
                return lineup_cache[key][1]
        elif self._state is not None and self._state[0] == key:
            return self._state[2]
        totals = partial(_totals, self.history.feature_names)
        players, positions, teams = defaultdict(totals), defaultdict(totals), defaultdict(list)
        rosters = defaultdict(set) if self.history.full_metrics else None
        batch = []
        for row in self.history._known(rows, at, players_only=False):
            kickoff = utc(row["kickoff_utc"])
            decay = 2 ** (-(at - kickoff) / _DAY / half_life_days)
            members = self.history._members(row, at)
            if self.history.full_metrics:
                game = self.history._match_data(members, kickoff, at)
                for side, roster, match in game.teams:
                    if roster:
                        team = row[f"{side}_id"]
                        rosters[team].update(roster)
                        teams[team].append(match)
                if game.identities:
                    batch.append((game, decay))
                    if lineup_cache is None and len(batch) == 256:
                        _add_batch(batch, players, positions)
                continue
            appearances_by_side = self.history._match_appearances(members, kickoff, at)
            for side, appearances in zip(SIDES, appearances_by_side, strict=True):
                for player in appearances:
                    _add(players[player.player], player, decay)
                    if player.position is not None:
                        _add(positions[player.position], player, decay)
                lineup = self.history._lineup(members, side, at)
                starters = (
                    lineup.players
                    if lineup
                    else tuple(player.player for player in appearances if player.starter)
                )
                if appearances or len(starters) == 11:
                    team = row[f"{side}_id"]
                    minutes = {player.player: player.minutes for player in appearances}
                    teams[team].append(
                        _TeamMatch(
                            kickoff,
                            minutes if len(minutes) >= 11 else None,
                            starters if len(starters) == 11 else (),
                            lineup.positions if lineup else (),
                        ),
                    )
        if lineup_cache is None:
            _add_batch(batch, players, positions)
        else:
            _add_lineup_totals(batch, players, positions)
        scores = (
            _scores(players, positions, self.regression.weights, shrinkage_minutes)
            if self.regression.n_sides
            else {}
        )
        for matches in teams.values():
            matches.sort(key=lambda row: row.kickoff)
        player_positions = (
            {
                player: stats.positions.most_common(1)[0][0]
                for player, stats in players.items()
                if stats.positions
            }
            if rosters is not None
            else None
        )
        squads = _Squads(
            scores,
            teams,
            at,
            half_life_days,
            lineup_matches,
            rosters=rosters,
            player_positions=player_positions,
        )
        if lineup_cache is None:
            self._state = key, rows, squads
        else:
            # Keep the snapshot alive so its id cannot be recycled.
            lineup_cache[key] = rows, squads
            if len(lineup_cache) > 4:
                lineup_cache.popitem(last=False)
        return squads

    def features(
        self,
        target,
        as_of,
        history_rows,
        *,
        half_life_days=180,
        shrinkage_minutes=450,
        lineup_matches=10,
        score_as_of=None,
        absence_roster=None,
        training_cutoff=None,
        captured_training_only=False,
        expected=None,
        lineup_cache=None,
    ):
        """Use fixed as-of skills while separately checking target XI and injury evidence."""
        kickoff = utc(target["kickoff_utc"])
        at = min(utc(as_of), kickoff)
        score_at = at if score_as_of is None else utc(score_as_of)
        if not self.cutoff <= score_at <= at:
            raise ValueError("球员实力截点须在拟合截点和预测截点之间")
        if (
            not isfinite(half_life_days)
            or half_life_days <= 0
            or not isfinite(shrinkage_minutes)
            or shrinkage_minutes < 0
            or type(lineup_matches) is not int
            or lineup_matches < 1
        ):
            raise ValueError("球员衰减、位置收缩或首发窗口无效")
        squads = self._squads(
            history_rows,
            score_at,
            half_life_days,
            shrinkage_minutes,
            lineup_matches,
            lineup_cache=lineup_cache,
        )
        if expected is not None:
            expected.remember_positions(score_at, squads.player_positions)
        members = self.history._members(target, at)
        fixture = dict(target, member_ids=members, kickoff_utc=kickoff)
        if self.history.full_metrics and training_cutoff is not None:
            # Training rows already carry the verified members used for the count.
            # The squad and lineup lookup above still uses the match's own clock.
            absent, absence_evidence = self.history._absences.training_players(
                dict(target, kickoff_utc=kickoff),
                utc(training_cutoff),
                captured_only=captured_training_only,
            )
        else:
            # FULL considers a page captured at the batch clock, and the absence
            # history still caps that lookup strictly before actual kickoff.
            absence_at = at + _NANOSECOND if self.history.full_metrics else at
            absent, absence_evidence = self.history._absences.players(fixture, absence_at)
        result = {}
        for side, missing in zip(SIDES, absent, strict=True):
            team = fixture[f"{side}_id"]
            side_evidence = absence_evidence[f"{side}_absence"]
            if self.history.full_metrics and absence_roster is not None and side in absence_roster:
                missing = absence_roster[side]
                side_evidence = fixture.get(f"{side}_absence") or side_evidence
            lineup = self.history._lineup(members, side, at, pregame=True)
            if expected is not None:
                result[side] = expected.evidence(
                    fixture,
                    team,
                    at,
                    missing,
                    lineup,
                    squads,
                    _for_output(side_evidence),
                    details=training_cutoff is None,
                )
                continue
            typical, count = squads.typical(team) if lineup else (None, 0)
            current, imputed = (
                squads.lineup_strength(team, lineup.players, positions=lineup.positions)
                if lineup
                else (None, None)
            )
            delta = (
                tuple(a - b for a, b in zip(current, typical, strict=True))
                if current is not None and typical is not None
                else (None, None)
            )
            loss, details = squads.absence(team, missing)
            result[side] = dict(
                lineup_official=lineup is not None,
                lineup_attack_delta=delta[0],
                lineup_defense_delta=delta[1],
                lineup_evidence=dict(lineup.evidence, typical_matches=count) if lineup else None,
                absence_attack=loss[0],
                absence_defense=loss[1],
                absence_players=details,
                absence_evidence=_for_output(side_evidence),
            )
            if self.history.full_metrics:
                result[side].update(
                    lineup_players_n=len(lineup.players) if lineup else None,
                    lineup_imputed_players_n=imputed,
                    absence_players_n=len(missing) if missing is not None else None,
                    absence_unseen_players_n=sum(
                        row["strength_basis"] == "no_observed_minutes_share" for row in details
                    )
                    if details is not None
                    else None,
                    absence_imputed_players_n=sum(
                        row["strength_basis"] in {"position_mean", "team_mean"} for row in details
                    )
                    if details is not None
                    else None,
                )
        return result
