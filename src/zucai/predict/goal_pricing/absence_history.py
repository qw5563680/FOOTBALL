"""Whole-page injury counts for offline goal-pricing fits and replay targets."""

import json
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import pandas as pd
from sqlalchemy import inspect, select

from zucai.injuries_identity import INDEX_FIELDS, compatible_injury_bindings, direct_injury_bindings
from zucai.models import ApifFixtureIndex, Match, MatchInjury
from zucai.predict.base import utc
from zucai.stats_match_identity import matches_provider_fixture
from zucai.t110_absence_pages import (
    KICKOFF_TOLERANCE,
    UNKNOWN_COUNTS,
    latest_page,
    read_pages,
    verified_fixture_roster,
)

SIDES = ("home", "away")
BACKFILL_SOURCES = ("backfilled", "daily_backfilled")
TARGET_MODES = ("strict", "cutoff")
OPTIMISTIC_REFERENCE = "optimistic_reference"
_ROW_FIELDS = (
    "id",
    "match_id",
    "provider_fixture_id",
    "league",
    "provider_season",
    "provider_team_id",
    "team_id",
    "side",
    "player_id",
    "injury_type",
    "fixture_kickoff_utc",
    "captured_utc",
    "last_captured_utc",
    "raw_sha256",
    "record_key",
    "version",
)


@dataclass(frozen=True, slots=True)
class _Evidence:
    captured: pd.Timestamp
    sha256: str
    path: str
    receipt_sha256: str


@dataclass(frozen=True, slots=True)
class _Observation:
    counts: tuple
    reason: str
    available: pd.Timestamp
    page: _Evidence
    roster_rows: int = 0
    player_ids: tuple = UNKNOWN_COUNTS


@dataclass(frozen=True, slots=True)
class _Capture:
    evidence: _Evidence | None
    counts: dict | None


def _rows(session, model, fields):
    if not inspect(session.connection()).has_table(model.__tablename__):
        return ()
    return session.execute(select(*(getattr(model, name) for name in fields))).mappings()


def _scope(index):
    return index["league"], index["provider_league_id"], index["season"]


def _next_monday(kickoff):
    return kickoff.normalize() + pd.Timedelta(days=7 - kickoff.weekday(), hours=12)


def _evidence(page):
    return _Evidence(
        captured=utc(page.stamp),
        sha256=page.row["raw_sha256"],
        path=page.row["raw_location"],
        receipt_sha256=page.detail["receipt_sha256"],
    )


def _observation(page, evidence, injuries, index, available, *, with_players=False):
    # An unchanged player may retain the basis of its first row. Membership in
    # the verified whole page, not that row's first timestamp, proves this list.
    roster = verified_fixture_roster(page, injuries, index, with_players=with_players)
    counts, reason, roster_rows = roster[:3]
    players = roster[3] if with_players else UNKNOWN_COUNTS
    return _Observation(counts, reason, available, evidence, roster_rows, players)


def _cell(count=None, reason=None, source=None, available=None, page=None, fixture=None):
    return {
        "missing_n": min(count, 10) if count is not None else None,
        "listed": count is not None,
        "reason": reason,
        "source": source,
        "available_utc": available,
        "captured_utc": page.captured if page else None,
        "raw_sha256": page.sha256 if page else None,
        "raw_location": page.path if page else None,
        "receipt_sha256": page.receipt_sha256 if page else None,
        "provider_fixture_id": fixture,
    }


def _unknown(reason):
    return {f"{side}_absence": _cell(reason=reason) for side in SIDES}


@dataclass(frozen=True, slots=True)
class _TrainingPage:
    """Already verified daily receipt, projected for T110's stricter bound-row check."""

    stamp: object
    fixtures: dict
    detail: dict


def _historical_daily(pages):
    """Validate original receipts first, then use the training-only membership rules."""
    groups = defaultdict(list)
    for page in pages:
        groups[page.stamp].append((page, None))
    for stamp in sorted(groups, reverse=True):
        page, _ = latest_page(groups[stamp])
        if page is None:
            return None
        if page.fixtures is not None:
            return page
    return None


class AbsenceHistory:
    """Keep verified capture observations apart from assumed historical availability."""

    def __init__(
        self,
        indices=None,
        captures=None,
        backfills=None,
        daily_backfills=None,
        *,
        full_profile=False,
    ):
        self.indices = indices or {}
        self.captures = captures or {}
        self.backfills = backfills or {}
        self.daily_backfills = daily_backfills or {}
        self.full_profile = full_profile

    @cached_property
    def full(self):
        if self.full_profile:
            return self
        return AbsenceHistory(
            self.indices, self.captures, self.backfills, self.daily_backfills, full_profile=True
        )

    @cached_property
    def _by_identity(self):
        groups = defaultdict(dict)
        for index in self.indices.values():
            identity = (
                index["league"],
                index.get("match_kickoff", index["kickoff_utc"]),
                index["home_team_id"],
                index["away_team_id"],
            )
            groups[identity][index["provider_fixture_id"]] = index
        return groups

    @classmethod
    def read(cls, session, *, root=None, with_players=False):
        if root is None:
            database = session.get_bind().engine.url.database
            if not database or database == ":memory:":
                return cls()
            root = Path(database).parent
        manifest = root / "state/stats_rows_manifest.json"
        if not manifest.is_file():
            return cls()
        block = json.loads(manifest.read_bytes())
        if block.get("version") != 3 or block.get("injury_receipts", []) == []:
            return cls()
        indices = {
            row["match_id"]: dict(row, kickoff_utc=utc(row["kickoff_utc"]))
            for row in _rows(session, ApifFixtureIndex, (*INDEX_FIELDS, "captured_utc"))
        }
        injuries = {row["id"]: row for row in _rows(session, MatchInjury, _ROW_FIELDS)}
        if injuries:
            indexed = {row["provider_fixture_id"]: row for row in indices.values()}
            for match_id, row in direct_injury_bindings(session).items():
                other = indexed.get(row["provider_fixture_id"])
                if other is None:
                    indices[match_id] = dict(row, kickoff_utc=utc(row["kickoff_utc"]))
                elif compatible_injury_bindings(other, row):
                    other["equivalent_match_id"] = match_id
                    indices.setdefault(match_id, other)
        if not indices:
            return cls()
        pages = read_pages(root, {row["league"] for row in indices.values()})
        by_scope = defaultdict(dict)
        for row in indices.values():
            by_scope[_scope(row)][row["provider_fixture_id"]] = row
        # Match the daily path's exact clock on the stored fixture, not the
        # provider index clock (which may contain a separately verified offset).
        for key, kickoff in session.execute(select(Match.match_id, Match.kickoff_utc)):
            if key in indices and indices[key]["match_id"] == key:
                indices[key]["match_kickoff"] = utc(kickoff)
        captures, backfills, daily_backfills = {}, {}, {}
        for scope, fixtures in by_scope.items():
            captures[scope] = cls._captures(
                pages.get((*scope, True), ()), injuries, fixtures, with_players=with_players
            )
            page, _ = latest_page((page, injuries) for page in pages.get((*scope, False), ()))
            if page is not None:
                evidence = _evidence(page)
                for fixture, index in fixtures.items():
                    backfills[fixture] = _observation(
                        page,
                        evidence,
                        injuries,
                        index,
                        _next_monday(index["kickoff_utc"]),
                        with_players=with_players,
                    )
            daily = _historical_daily(pages.get((*scope, True), ()))
            if daily is not None:
                evidence = _evidence(daily)
                # This is training-only. Keep the real receipt as evidence and
                # apply the same membership checks as an ordinary backfill.
                historical = _TrainingPage(daily.stamp, daily.fixtures, dict(daily=False))
                for fixture in daily.fixtures.keys() & fixtures.keys():
                    index = fixtures[fixture]
                    if evidence.captured <= index["kickoff_utc"] or fixture in backfills:
                        continue
                    daily_backfills[fixture] = _observation(
                        historical,
                        evidence,
                        injuries,
                        index,
                        _next_monday(index["kickoff_utc"]),
                        with_players=with_players,
                    )
        return cls(indices, captures, backfills, daily_backfills)

    @staticmethod
    def _captures(pages, injuries, fixtures, *, with_players=False):
        by_time = defaultdict(list)
        for page in pages:
            by_time[utc(page.stamp)].append((page, injuries))
        times = tuple(sorted(by_time))
        captures = []
        for captured in times:
            page, _ = latest_page(by_time[captured])
            if page is None:
                captures.append(_Capture(None, {}))
                continue
            evidence = _evidence(page)
            snapshots = page.fixtures
            if snapshots is None:
                captures.append(_Capture(evidence, None))
                continue
            counts = {
                key: _observation(
                    page, evidence, injuries, fixtures[key], captured, with_players=with_players
                )
                for key in snapshots.keys() & fixtures.keys()
                if captured < fixtures[key]["kickoff_utc"]
            }
            captures.append(_Capture(evidence, counts))
            # Only the decoded counts are needed once this receipt has been verified.
            page.__dict__.pop("fixtures", None)
        return times, tuple(captures)

    def truncated(self, cutoff, *, actual_only=False):
        captures = {}
        for key, (times, pages) in self.captures.items():
            end = bisect_left(times, cutoff)
            captures[key] = times[:end], pages[:end]
        backfills = (
            None
            if actual_only
            else {
                fixture: item for fixture, item in self.backfills.items() if item.available < cutoff
            }
        )
        daily = (
            {}
            if actual_only
            else {
                key: item for key, item in self.daily_backfills.items() if item.available < cutoff
            }
        )
        return AbsenceHistory(
            self.indices, captures, backfills, daily, full_profile=self.full_profile
        )

    def _index(self, row):
        members = row.get("member_ids", (row["match_id"],))
        indices = {
            self.indices[item]["provider_fixture_id"]: self.indices[item]
            for item in members
            if item in self.indices
        }
        if not indices and self.full_profile:
            key = (row["league"], row["kickoff_utc"], row["home_id"], row["away_id"])
            indices = self._by_identity.get(key, {})
        if len(indices) != 1:
            return None, "fixture_identity_ambiguous" if indices else "fixture_identity_missing"
        (index,) = indices.values()
        if (
            (
                row["league"] != index["league"]
                and not (
                    self.full_profile
                    and any(
                        match == index["match_id"] and league == index["league"]
                        for match, league, _ in row.get("result_equivalents", ())
                    )
                )
            )
            or any(row[f"{side}_id"] != index[f"{side}_team_id"] for side in SIDES)
            or abs(row["kickoff_utc"] - index["kickoff_utc"]) > KICKOFF_TOLERANCE
            or not matches_provider_fixture(members, index["provider_fixture_id"])
        ):
            return None, "fixture_identity_mismatch"
        return index, None

    def _picked(self, index, latest_at, cutoff, mode):
        fixture = index["provider_fixture_id"]
        times, pages = self.captures.get(_scope(index), ((), ()))
        position = bisect_left(times, latest_at) - 1
        backfill_allowed = mode in ("training", OPTIMISTIC_REFERENCE)
        failed_capture = None
        if position >= 0:
            capture = pages[position]
            if capture.evidence is None:
                failed_capture = (None, None, "ambiguous_capture_time")
            else:
                obs = (
                    _Observation(UNKNOWN_COUNTS, "unusable", times[position], capture.evidence)
                    if capture.counts is None
                    else capture.counts.get(fixture)
                )
                if obs is not None:
                    if obs.reason != "unusable":
                        return obs, "captured", None
                    failed_capture = (obs, "captured", None)
        if not backfill_allowed:
            if failed_capture is not None:
                return failed_capture
            return (
                None,
                None,
                "fixture_absent_from_capture" if position >= 0 else "capture_receipt_missing",
            )
        backfill = self.backfills.get(fixture)
        if backfill is not None and (mode == OPTIMISTIC_REFERENCE or backfill.available < cutoff):
            if failed_capture is None or backfill.reason not in {"unusable", "fixture_absent"}:
                return backfill, "backfilled", None
        if self.full_profile and mode == "training":
            daily = self.daily_backfills.get(fixture)
            if daily is not None and daily.available < cutoff:
                return daily, "daily_backfilled", None
        if failed_capture is not None:
            return failed_capture
        return None, None, "capture_receipt_missing"

    def identity_receipt(self, row, cutoff):
        index, _ = self._index(row)
        if index is None:
            return {}
        captured = index.get("captured_utc")
        return dict(
            exact_fallback=not any(
                member in self.indices for member in row.get("member_ids", (row["match_id"],))
            ),
            after_cutoff=captured is not None and utc(captured) > cutoff,
            provider_fixture_id=index["provider_fixture_id"],
        )

    def cells(self, row, cutoff, *, mode="strict"):
        index, reason = self._index(row)
        if index is None:
            return _unknown(reason)
        # Replay targets use their own kickoff for actual captures. The training
        # view and cutoff-only audit also require the capture before the fit clock.
        latest_at = min(row["kickoff_utc"], index["kickoff_utc"])
        if mode in ("training", "cutoff"):
            latest_at = min(latest_at, cutoff)
        obs, source, reason = self._picked(index, latest_at, cutoff, mode)
        if obs is None:
            return _unknown(reason)
        cells = {
            f"{side}_absence": _cell(
                count,
                reason=("team_absent_from_capture" if obs.reason == "one_side" else obs.reason)
                if count is None
                else None,
                source=source,
                available=obs.available,
                page=obs.page,
                fixture=index["provider_fixture_id"],
            )
            for side, count in zip(SIDES, obs.counts, strict=True)
        }
        if mode == "training":
            cells["absence_roster_rows"] = obs.roster_rows
        return cells

    def players(self, row, cutoff):
        """Read a verified per-side roster from a page observed strictly before cutoff."""
        index, reason = self._index(row)
        if index is None:
            return UNKNOWN_COUNTS, _unknown(reason)
        latest_at = min(cutoff, row["kickoff_utc"], index["kickoff_utc"])
        obs, _, _ = self._picked(index, latest_at, cutoff, "cutoff")
        return (obs.player_ids if obs is not None else UNKNOWN_COUNTS), self.cells(
            row, cutoff, mode="cutoff"
        )

    def training_players(self, row, cutoff, *, captured_only=False):
        """Read player IDs on the same strict availability clock as training counts."""
        index, reason = self._index(row)
        if index is None:
            return UNKNOWN_COUNTS, _unknown(reason)
        latest_at = min(cutoff, row["kickoff_utc"], index["kickoff_utc"])
        mode = "cutoff" if captured_only else "training"
        obs, _, _ = self._picked(index, latest_at, cutoff, mode)
        return (obs.player_ids if obs is not None else UNKNOWN_COUNTS), self.cells(
            row, cutoff, mode=mode
        )
