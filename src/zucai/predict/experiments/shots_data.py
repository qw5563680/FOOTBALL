"""Read versioned FD match shots for the offline hybrid-target replay."""

from collections import defaultdict
from dataclasses import dataclass
from math import isfinite

import pandas as pd
from sqlalchemy import inspect, select

from zucai.models import Match, MatchStat
from zucai.predict.base import utc
from zucai.result_source_links import load_result_links

CONSERVATIVE = "conservative"
THREE_HOURS = "three_hours"
_HOURS = pd.Timedelta(hours=3)


@dataclass(frozen=True)
class _Observation:
    captured: pd.Timestamp
    actual_available: pd.Timestamp | None
    version: int
    value: int | None


def _floor(kickoff, policy):
    if policy == THREE_HOURS:
        return kickoff + _HOURS
    return kickoff.normalize() + pd.Timedelta(days=7 - kickoff.weekday(), hours=12)


def _verified_pair(left, right):
    return (left.league, left.home_team_id, left.away_team_id) == (
        right.league,
        right.home_team_id,
        right.away_team_id,
    ) and abs(utc(left.kickoff_utc) - utc(right.kickoff_utc)) <= _HOURS


class ShotHistory:
    """Use both FD sides of a fixture, preserving cutoffs on revisions and dated links."""

    def __init__(self, session, *, leagues):
        scope = Match.league.in_(leagues)
        self._matches = {
            row.match_id: row
            for row in session.execute(
                select(
                    Match.match_id,
                    Match.source,
                    Match.league,
                    Match.home_team_id,
                    Match.away_team_id,
                    Match.kickoff_utc,
                    Match.counterpart_id,
                ).where(scope)
            )
        }
        self._kickoffs = {key: utc(row.kickoff_utc) for key, row in self._matches.items()}
        self._links = defaultdict(dict)
        self._observations = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
        if not inspect(session.connection()).has_table(MatchStat.__tablename__):
            return

        for left, right, stamp in load_result_links(session):
            if left in self._matches and right in self._matches:
                self._connect(left, right, utc(stamp))
        for row in self._matches.values():
            other = self._matches.get(row.counterpart_id)
            # The legacy JC–FD pointer has no timestamp. Require exactly the
            # stored club IDs and fixture window, as in the training source rules.
            if (
                other is not None
                and {row.source, other.source} == {"jc", "fd"}
                and _verified_pair(row, other)
            ):
                self._connect(row.match_id, other.match_id, None)

        query = (
            select(
                MatchStat.match_id,
                MatchStat.provider_fixture_id,
                MatchStat.side,
                MatchStat.team_id,
                MatchStat.period_basis,
                MatchStat.eligible_90,
                MatchStat.extra_time_included,
                MatchStat.availability_basis,
                MatchStat.captured_utc,
                MatchStat.available_utc,
                MatchStat.unit,
                MatchStat.version,
                MatchStat.value,
            )
            .join(Match, Match.match_id == MatchStat.match_id)
            .where(
                scope,
                MatchStat.provider == "fd",
                MatchStat.endpoint == "csv",
                MatchStat.stat_key == "shots_on_target",
                MatchStat.availability_basis.in_(("backfilled", "captured")),
            )
        )
        for row in session.execute(query.execution_options(yield_per=4096)):
            match = self._matches[row.match_id]
            captured = utc(row.captured_utc)
            if captured <= self._kickoffs[row.match_id]:
                continue
            # A backfill's import time is provenance. In the replay its
            # availability comes from the policy's assumed floor.
            actual_available = None
            if row.availability_basis == "captured":
                actual_available = (
                    max(captured, utc(row.available_utc)) if row.available_utc else captured
                )
            value = row.value
            if (
                row.team_id != getattr(match, f"{row.side}_team_id")
                or not row.eligible_90
                or row.extra_time_included
                or row.period_basis != "90"
                or row.unit != "count"
                or value is None
                or not isfinite(value)
                or value < 0
                or int(value) != value
            ):
                value = None
            self._observations[row.match_id][row.provider_fixture_id][row.side].append(
                _Observation(
                    captured,
                    actual_available,
                    row.version,
                    int(value) if value is not None else None,
                )
            )

    def _connect(self, left, right, stamp):
        if right in self._links[left]:
            existing = self._links[left][right]
            if existing is None or stamp is not None and existing <= stamp:
                return
        self._links[left][right] = self._links[right][left] = stamp

    def _members(self, key, cutoff):
        found, pending = {key}, [key]
        while pending:
            for other, verified in self._links.get(pending.pop(), {}).items():
                if other in found or (
                    verified is not None and cutoff is not None and verified >= cutoff
                ):
                    continue
                pending.append(other)
                found.add(other)
        return found

    def pair(self, row, *, as_of=None, policy=CONSERVATIVE):
        """Both integer counts or None. Omitting as_of gives archive coverage only."""
        if policy not in (CONSERVATIVE, THREE_HOURS):
            raise ValueError("未知的射正可知时间口径")
        key = row["match_id"]
        if key not in self._kickoffs:
            return None
        cutoff = utc(as_of) if as_of is not None else None
        matches = self._members(key, cutoff)
        floor = _floor(max(self._kickoffs[member] for member in matches), policy)
        if cutoff is not None and floor >= cutoff:
            return None
        pairs = set()
        for member in matches:
            for observed in self._observations.get(member, {}).values():
                latest = (
                    max(
                        (
                            obs
                            for obs in observed.get(side, ())
                            if (
                                cutoff is None
                                or obs.actual_available is None
                                or obs.actual_available < cutoff
                            )
                        ),
                        key=lambda obs: (obs.version, obs.captured),
                        default=None,
                    )
                    for side in ("home", "away")
                )
                home, away = (obs.value if obs is not None else None for obs in latest)
                if home is not None and away is not None:
                    pairs.add((home, away))
        return next(iter(pairs)) if len(pairs) == 1 else None
