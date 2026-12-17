"""Cutoff-visible transfer changes and player-minute adjustments for T170."""

import re
import sqlite3
from bisect import bisect_left
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from itertools import groupby
from math import fsum
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from zucai.predict.base import utc
from zucai.stats_audit import AUDIT_FILE, iter_audit
from zucai.stats_people_identity import PeopleIdentity
from zucai.stats_people_store import people_as_of

_RECEIPT = re.compile(r"team:([1-9][0-9]*):capture:(.+)")
_WINDOW = timedelta(days=119)
_STRENGTH_WINDOW = timedelta(days=365)
_AXES = ("attack", "defense")


def _midnight(day):
    return datetime.combine(day, time.min, UTC)


def _capture_coverage(audit, identity, *, cutoff=None):
    captures = defaultdict(set)
    for row in audit:
        if (
            row["endpoint"] != "transfers"
            or row["provider_fixture_id"]
            or row["outcome"] not in {"ok", "empty", "partial"}
            or not (receipt := _RECEIPT.fullmatch(row["record_key"]))
        ):
            continue
        stamp = utc(row["captured_utc"])
        if stamp != utc(receipt[2]):
            raise ValueError("球队转会采集回执的采集时间不一致")
        if cutoff is None or stamp < cutoff:
            captures[int(receipt[1])].add(stamp.isoformat())

    covered, unresolved = set(), Counter()
    for provider, stamps in captures.items():
        owners, reasons = set(), set()
        for stamp in stamps:
            team, reason = identity.project("apif", provider, None, low=stamp, high=stamp)
            if team is not None:
                owners.add(team)
            else:
                reasons.add(reason)
        if len(owners) == 1:
            covered.update(owners)
        elif owners:
            unresolved["ambiguous_team_owner"] += 1
        else:
            unresolved.update(reasons)
    return {
        "captured_provider_teams": len(captures),
        "covered_team_ids": sorted(covered),
        "coverage_unresolved_by_reason": dict(sorted(unresolved.items())),
    }


def transfer_capture_scope(session, at, aliases):
    """Report which approved project teams belong to the T141 capture population."""
    from zucai.stats_people_queue import people_teams

    _, bindings = people_teams(session, utc(at), aliases=aliases)
    return set(bindings.values())


@dataclass(frozen=True, slots=True)
class _Transfer:
    player: int
    day: date
    available: datetime
    visible: datetime
    basis: str
    source: int | None
    destination: int | None
    source_reason: str | None
    destination_reason: str | None
    suspicious: bool

    @classmethod
    def read(cls, row):
        day = date.fromisoformat(row["transfer_date"])
        available = utc(row["available_utc"])
        # A match on the transfer date cannot use a date-only registration.
        visible = max(available, _midnight(day + timedelta(days=1)))
        return cls(
            row["player_id"],
            day,
            available,
            visible,
            row["availability_basis"],
            row["current_from_team_id"],
            row["current_to_team_id"],
            row["from_team_resolution_code"],
            row["to_team_resolution_code"],
            row["suspicious_date"],
        )

    def delayed(self):
        if self.basis != "transfer_date_backfill":
            return self
        delayed = max(self.available, _midnight(self.day + timedelta(days=8)))
        return replace(self, available=delayed, visible=max(self.visible, delayed))


def _chain(rows):
    """Return a unique same-day order, or None when there is no proven order."""
    routes = {}
    for row in sorted(
        rows,
        key=lambda r: (r.available, r.basis, r.source_reason or "", r.destination_reason or ""),
    ):
        if row.source != row.destination:
            routes.setdefault((row.source, row.destination), row)
    known_sources = {a for a, b in routes if a is not None and b is not None}
    known_destinations = {b for a, b in routes if a is not None and b is not None}
    pending = tuple(
        row
        for (a, b), row in routes.items()
        if not (a is None and b in known_destinations or b is None and a in known_sources)
    )
    if len(pending) < 2:
        return pending

    solutions = []

    def extend(path, remaining):
        if not remaining:
            solutions.append(path)
            return
        for idx, row in enumerate(remaining):
            if not path or (row.source is not None and path[-1].destination == row.source):
                extend((*path, row), (*remaining[:idx], *remaining[idx + 1 :]))
                if len(solutions) > 1:
                    return

    extend((), pending)
    return solutions[0] if len(solutions) == 1 else None


class TransferHistory:
    """Read the pinned transfer projection once and resolve each earlier cutoff in memory."""

    def __init__(self, rows, *, coverage, provenance):
        self._rows = tuple(rows)
        self.provenance = provenance
        self.coverage = {**coverage, "transfer_rows": len(self._rows)}
        self.covered = frozenset(coverage["covered_team_ids"])
        team_days, self._groups = defaultdict(set), defaultdict(list)
        diagnostic_clocks = defaultdict(list)
        for row in self._rows:
            if row.suspicious:
                diagnostic_clocks["suspicious", None].append(row.visible)
                continue
            for side, reason in (("from", row.source_reason), ("to", row.destination_reason)):
                if reason:
                    diagnostic_clocks[side, reason].append(row.visible)
            key = row.day, row.player
            self._groups[key].append(row)
            for team in {row.source, row.destination} & self.covered:
                team_days[team].add(key)
        self._team_days = {team: sorted(keys) for team, keys in team_days.items()}
        self._diagnostic_clocks = {
            key: tuple(sorted(clocks)) for key, clocks in sorted(diagnostic_clocks.items())
        }
        self._order = lru_cache(maxsize=65536)(_chain)

    @classmethod
    def read(cls, database, cutoff, *, manifest_sha256, aliases_path=None, daily=False):
        at = utc(cutoff)
        path = Path(database).resolve(strict=True)
        uri = path.as_uri() + "?mode=ro&immutable=1"
        engine = create_engine("sqlite+pysqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
        try:
            with Session(engine) as session:
                session.connection().exec_driver_sql("PRAGMA query_only=ON")
                identity = PeopleIdentity(session, aliases_path=aliases_path)
                if identity.invalid:
                    raise ValueError("球队转会归属依据不完整或校验失败")
                rows = people_as_of(session, at, endpoint="transfers", identity=identity)
                coverage = _capture_coverage(
                    iter_audit(path.parent / AUDIT_FILE), identity, cutoff=at if daily else None
                )
        finally:
            engine.dispose()
        return cls(
            (_Transfer.read(row) for row in rows),
            coverage=coverage,
            provenance={"people_manifest_sha256": manifest_sha256, "identity": identity.provenance},
        )

    def delayed(self):
        """Delay historical backfill by a week for the report's separate sensitivity run."""
        return TransferHistory(
            (row.delayed() for row in self._rows),
            coverage=self.coverage,
            provenance=self.provenance,
        )

    def truncated(self, cutoff):
        """Independently remove later observations while keeping the pinned coverage universe."""
        at = utc(cutoff)
        return TransferHistory(
            (row for row in self._rows if row.available < at),
            coverage=self.coverage,
            provenance=self.provenance,
        )

    def diagnostics(self, cutoff):
        unresolved = {"from": {}, "to": {}}
        suspicious = 0
        for (side, reason), stamps in self._diagnostic_clocks.items():
            count = bisect_left(stamps, cutoff)
            if side == "suspicious":
                suspicious = count
            elif count:
                unresolved[side][reason] = count
        return {"unresolved_sides": unresolved, "suspicious_date_rows": suspicious}

    def _movements(self, team, cutoff, *, since=None):
        """Yield the last involving move per player-day and flag ambiguous groups."""
        keys = self._team_days.get(team, ())
        low = bisect_left(keys, (since, 0)) if since is not None else 0
        high = bisect_left(keys, (cutoff.date(), 0))
        for day, player in keys[low:high]:
            visible = tuple(row for row in self._groups[day, player] if row.visible < cutoff)
            if not any(team in (row.source, row.destination) for row in visible):
                continue
            ordered = self._order(visible)
            if ordered is None:
                yield day, player, None
                continue
            move = next(
                (row for row in reversed(ordered) if team in (row.source, row.destination)), None
            )
            if move is not None:
                yield day, player, move


class _MinutePrefixes:
    """Weighted appearances from precisely the existing month-start squad rows."""

    def __init__(self, squads):
        self.squads = squads
        self._teams = {}

    def share(self, team, player, before):
        if team is None:
            return None
        if team not in self._teams:
            kicks, total = [], [0.0]
            minutes = defaultdict(lambda: ([], [0.0]))
            for row in self.squads.teams.get(team, ()):
                if row.minutes is None:
                    continue
                weight = self.squads._decay(row.kickoff)
                kicks.append(row.kickoff)
                total.append(total[-1] + 90 * weight)
                for member, value in row.minutes.items():
                    played, weighted = minutes[member]
                    played.append(row.kickoff)
                    weighted.append(weighted[-1] + min(value, 90) * weight)
            self._teams[team] = kicks, total, minutes
        kicks, total, minutes = self._teams[team]
        denominator = total[bisect_left(kicks, before)]
        if denominator and player in minutes:
            played, weighted = minutes[player]
            idx = bisect_left(played, before)
            if idx:
                return weighted[idx] / denominator
        return None


class TurnoverAdapter:
    """Same feature implementation for training, cutoff predictions and replay reports."""

    def __init__(
        self,
        history,
        personnel,
        *,
        regularization,
        half_life_days,
        shrinkage_minutes,
        lineup_matches=10,
    ):
        self.history = history
        self.personnel = personnel
        self.squad_options = dict(
            regularization=regularization,
            half_life_days=half_life_days,
            shrinkage_minutes=shrinkage_minutes,
            lineup_matches=lineup_matches,
        )
        self._month = lru_cache(maxsize=4)(self._month_squads)
        self._team_timeline = lru_cache(maxsize=4096)(self._timeline)
        self._team_features = lru_cache(maxsize=8192)(self._team)

    def _month_squads(self, month):
        squads = self.personnel.squads(month, **self.squad_options)
        return squads, _MinutePrefixes(squads)

    def _squads(self, cutoff):
        return self._month(cutoff.normalize().replace(day=1))

    def _timeline(self, team, cutoff):
        """Calculate rolling ratios only on known, uniquely ordered transfer days."""
        rows = list(self.history._movements(team, cutoff))
        if not rows:
            return {}, 0.0, set()
        squads, minutes = self._squads(cutoff)
        window, recent = deque(), {}
        ratios, ambiguous = {}, set()

        def discard_before(day):
            while window and window[0][0] < day - _WINDOW:
                item = window.popleft()
                if recent[item[1]][0] == item[0]:
                    del recent[item[1]]

        for day, changes in groupby(rows, key=lambda item: item[0]):
            discard_before(day)
            changed = False
            for _, player, move in changes:
                if move is None:
                    ambiguous.add(player)
                    continue
                share = (
                    minutes.share(move.source, player, _midnight(day)) if squads.scores else None
                )
                recent[player] = day, share or 0.0
                window.append((day, player))
                changed = True
            if changed:
                ratios[day] = fsum(weight for _, weight in recent.values()) / 11
        discard_before(cutoff.date())
        return ratios, fsum(weight for _, weight in recent.values()) / 11, ambiguous

    def change_dates(self, cutoff, threshold, teams=None):
        if threshold is None:
            return {}
        at = utc(cutoff)
        result = {}
        covered = self.history.covered if teams is None else set(teams) & self.history.covered
        for team in sorted(covered):
            ratios, _, _ = self._team_timeline(team, at)
            for day, ratio in reversed(ratios.items()):
                if ratio >= threshold:
                    result[team] = _midnight(day)
                    break
        return result

    def _team(self, team, cutoff, evidence):
        values = {"loss": [0.0, 0.0], "gain": [0.0, 0.0]}
        members = {"transfer_out": [], "transfer_in": []}
        no_strength, no_minutes, origins = Counter(), Counter(), Counter()
        covered = team in self.history.covered
        first_player_month = self.personnel.first_strength_cutoff
        latest = (
            {
                player: move
                for _, player, move in self.history._movements(
                    team, cutoff, since=cutoff.date() - _STRENGTH_WINDOW
                )
                if move is not None
            }
            if evidence or (first_player_month is not None and first_player_month <= cutoff)
            else {}
        )
        if latest:
            squads, minutes = self._squads(cutoff)
            team_shares = squads.minutes_share(team)
            for player, move in sorted(latest.items()):
                leaving = move.source == team
                role = "transfer_out" if leaving else "transfer_in"
                prior_share = minutes.share(move.source, player, _midnight(move.day))
                team_share = team_shares.get(player)
                if not leaving and move.source is None:
                    origins[move.source_reason or "unresolved_team"] += 1
                elif prior_share is None:
                    no_minutes[role] += 1
                importance = (prior_share or 0.0) if squads.scores else 0.0
                strength = squads.scores.get(player)
                multiplier = (
                    team_share or 0.0 if leaving else max(0.0, importance - (team_share or 0.0))
                )
                if strength is None:
                    no_strength[role] += 1
                else:
                    totals = values["loss" if leaving else "gain"]
                    for axis, score in enumerate(strength):
                        totals[axis] += multiplier * score
                if evidence:
                    members[role].append(
                        {
                            "player_id": player,
                            "transfer_date": move.day.isoformat(),
                            "available_utc": move.available.isoformat(),
                            "availability_basis": move.basis,
                            "current_from_team_id": move.source,
                            "current_to_team_id": move.destination,
                            "importance": importance,
                            "team_minutes_share": team_share or 0.0,
                            "player_strength": dict(zip(_AXES, strength, strict=True))
                            if strength is not None
                            else None,
                        }
                    )
        result = {key: dict(zip(_AXES, axes, strict=True)) for key, axes in values.items()}
        if evidence:
            result.update(
                covered=covered,
                coverage_reason=None if covered else "people_table_missing_for_team",
                **members,
                counts={
                    "missing_player_strength": dict(no_strength),
                    "missing_appearances": dict(no_minutes),
                    "unresolved_origin": dict(origins),
                },
            )
        return result

    def has_player_history(self, target, cutoff):
        at = min(utc(cutoff), utc(target["kickoff_utc"]))
        squads, _ = self._squads(at)
        return any(squads.minutes_share(target[f"{side}_id"]) for side in ("home", "away"))

    def features(self, target, cutoff, *, threshold=None, discount=1, evidence=True):
        at = min(utc(cutoff), utc(target["kickoff_utc"]))
        result = {}
        for side in ("home", "away"):
            team = target[f"{side}_id"]
            row = self._team_features(team, at, evidence)
            if evidence:
                ratios, ratio, ambiguous = self._team_timeline(team, at)
                change = (
                    next(
                        (day for day, weight in reversed(ratios.items()) if weight >= threshold),
                        None,
                    )
                    if threshold is not None
                    else None
                )
                row = dict(
                    row,
                    turnover_ratio=ratio,
                    change_day=_midnight(change).isoformat() if change is not None else None,
                    change_day_ratio=ratios.get(change),
                    discount_applied=change is not None and discount < 1,
                    counts={**row["counts"], "ambiguous_same_day_players": len(ambiguous)},
                )
            result[side] = row
        if evidence:
            result.update(self.history.provenance, **self.history.diagnostics(at))
        return result
