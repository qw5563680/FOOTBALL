"""Whole-page injury counts for offline goal-pricing fits and replay targets."""

import json
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import pandas as pd
from sqlalchemy import inspect, select

from zucai.features.injuries import InjuryLookup, InjuryPages
from zucai.injuries_identity import (
    INDEX_FIELDS,
    KICKOFF_TOLERANCE,
    compatible_injury_bindings,
    direct_injury_bindings,
)
from zucai.models import ApifFixtureIndex, Match, MatchInjury
from zucai.predict.base import SFC_FIXTURE_SOURCE, utc
from zucai.stats_match_identity import matches_provider_fixture
from zucai.stats_scope import read_directory
from zucai.t110_absence_pages import (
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
    "available_utc",
    "availability_basis",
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
    return session.execute(select(*(model.__table__.c[name] for name in fields))).mappings()


def _scope(index):
    return index["league"], index["provider_league_id"], index["season"]


def _next_monday(kickoff):
    return kickoff.normalize() + pd.Timedelta(days=7 - kickoff.weekday(), hours=12)


def _page_kickoffs(fixtures, injuries, index):
    """Every row must be pregame to count, or postgame to backfill."""
    fallback = index["kickoff_utc"]
    snapshot = (fixtures or {}).get(index["provider_fixture_id"])
    clocks = set()
    for entry in snapshot["entries"] if snapshot else ():
        key = entry.get("row_id") if isinstance(entry, dict) else None
        row = injuries.get(key) if type(key) is int else None
        if not row or not row.get("fixture_kickoff_utc"):
            return fallback, fallback
        clocks.add(row["fixture_kickoff_utc"])
    if not clocks:
        return fallback, fallback
    times = [utc(clock) for clock in clocks]
    return min(times), max(times)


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
class _VerifiedPage:
    """Verified daily receipt projected for T110 roster checks."""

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


class _HistoryInjuries(InjuryLookup):
    """Expose only proven former list bindings as the current ID, without editing a receipt."""

    def __init__(self, session, indices):
        super().__init__(session, _ROW_FIELDS)
        self.former = {}
        if not self or not indices:
            return
        listed = {
            m.match_id: m
            for m in session.scalars(select(Match).where(Match.source == SFC_FIXTURE_SOURCE))
        }
        if not listed:
            return
        moves = ApifFixtureIndex.evidence["repoints"]
        for key, history in session.execute(
            select(ApifFixtureIndex.match_id, moves).where(moves.as_string().is_not(None))
        ):
            index = indices[key]
            if not isinstance(history, list):
                continue
            for move in history:
                old = move.get("from_match_id") if isinstance(move, dict) else None
                game = listed.get(old) if isinstance(old, str) else None
                if game and all(
                    getattr(game, k) == index[k] for k in ("league", "home_team_id", "away_team_id")
                ):
                    self.former[index["provider_fixture_id"], old] = key

    def get(self, key):
        row = super().get(key)
        if row and self.former:
            target = self.former.get((row["provider_fixture_id"], row["match_id"]))
            if target is not None:
                # Preserve the independent apif:<id> equivalence and side checks.
                return dict(row, match_id=target)
        return row


class _ReadTimeRows(dict):
    """Keep the same old kickoffs for fixture selection and verified roster membership."""

    def __init__(self, previous, seasons):
        super().__init__()
        self.previous = previous
        self.seasons = seasons


class _ReadTimePages(InjuryPages):
    """Project frozen receipts into the daily reader only when fixture lookup failed."""

    def __init__(self, indices, *, previous, seasons, with_players, directory=None):
        super().__init__(indices, _ReadTimeRows(previous, seasons), directory=directory)
        self.with_players = with_players

    def add(self, page, injuries):
        scope = page.detail["provider_league_id"], page.detail["provider_season"]
        self.page_scopes[scope].append(
            dict(page.row, detail=page.detail, frozen=page, unusable=page.fixtures is None)
        )
        # Retain only daily row references. The large decoded receipts can be evicted.
        for snapshot in (page.fixtures or {}).values():
            for entry in snapshot["entries"]:
                key = entry.get("row_id") if isinstance(entry, dict) else None
                if (row := injuries.get(key)) is not None:
                    self.injuries[key] = row

    def truncated(self, cutoff):
        cropped = _ReadTimePages(
            tuple(row for row in self.indices if utc(row["captured_utc"]) < cutoff),
            previous=self.previous,
            seasons=self.seasons,
            directory=self.directory,
            with_players=self.with_players,
        )
        cropped.injuries.update(
            (key, row) for key, row in self.injuries.items() if utc(row["captured_utc"]) < cutoff
        )
        for scope, pages in self.page_scopes.items():
            cropped.page_scopes[scope] = [p for p in pages if p["frozen"].stamp < cutoff]
        return cropped

    def resolve(self, target, cutoff):
        game = dict(
            match_id=target["match_id"],
            member_ids=target.get("member_ids", ()),
            league=target["league"],
            kickoff_utc=target["kickoff_utc"],
            home_team_id=target["home_id"],
            away_team_id=target["away_id"],
        )
        scope = self._strict_scope(game, catalogue_scope=True)
        if scope is None:
            return None
        kickoff = game["kickoff_utc"]
        limit = min(cutoff, kickoff)
        page, provenance, reason = self._capture_page(scope, limit, "strict", kickoff)
        if reason:
            return None
        frozen = page["frozen"]
        fixtures = frozen.fixtures
        frozen.__dict__.pop("fixtures", None)
        if fixtures is None:
            return None
        selected = dict(page, detail=dict(page["detail"], fixtures=fixtures))
        # Full targets include a receipt at the fold clock (+1 ns). Team bindings
        # must be strictly older than the fold, on the archive's microsecond clock.
        bindings_before = utc(limit).floor("us")
        rows, fixture, _, reason = self._strict_fixture(
            selected, game, None, bindings_before, scope
        )
        if reason:
            return None
        rows, _, reason = self._available_snapshot(rows, provenance, limit, "strict", None)
        if reason:
            return None
        providers = {row["side"]: row["provider_team_id"] for row in rows}
        index = dict(
            game,
            provider_fixture_id=fixture,
            season=scope[1],
            home_provider_id=providers.get("home"),
            away_provider_id=providers.get("away"),
        )
        # Use the same frozen roster verification, counts and IDs as an indexed target.
        proof = _VerifiedPage(frozen.stamp, fixtures, frozen.detail)
        obs = _observation(
            proof,
            _evidence(frozen),
            self.injuries,
            index,
            utc(frozen.stamp),
            with_players=self.with_players,
        )
        return (fixture, obs) if obs.reason in {"one_side", "both_listed"} else None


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
        read_time=None,
    ):
        self.indices = indices or {}
        self.captures = captures or {}
        self.backfills = backfills or {}
        self.daily_backfills = daily_backfills or {}
        self.full_profile = full_profile
        self._read_time = read_time

    @cached_property
    def full(self):
        if self.full_profile:
            return self
        return AbsenceHistory(
            self.indices,
            self.captures,
            self.backfills,
            self.daily_backfills,
            full_profile=True,
            read_time=self._read_time,
        )

    @cached_property
    def _by_identity(self):
        groups = defaultdict(dict)
        for index in self.indices.values():
            teams = index["league"], index["home_team_id"], index["away_team_id"]
            kickoff = index.get("match_kickoff", index["kickoff_utc"])
            groups[teams].setdefault(kickoff, {})[index["provider_fixture_id"]] = index
        return groups

    def _same_fixture(self, row, *, target):
        teams = row["league"], row["home_id"], row["away_id"]
        by_time = self._by_identity.get(teams, {})
        kickoff = row["kickoff_utc"]
        # Training must retain the original exact fixture identity.
        if not target or kickoff in by_time:
            return by_time.get(kickoff, {})
        # Keep exact matches ahead of nearby games. Aliases of one provider
        # fixture count once, and the provider clock is still checked in _index.
        return {
            fixture: index
            for when, candidates in by_time.items()
            if abs(when - kickoff) <= KICKOFF_TOLERANCE
            for fixture, index in candidates.items()
        }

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
        # Direct fixture bindings must never teach the read-time team mapping.
        injuries = _HistoryInjuries(session, indices)
        read_time = _ReadTimePages(
            tuple(indices.values()),
            previous=injuries.previous,
            seasons=injuries.seasons,
            directory=read_directory(root),
            with_players=with_players,
        )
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
        leagues = {row["league"] for row in indices.values()}
        if injuries.present:
            leagues.update(session.scalars(select(MatchInjury.league).distinct()))
        pages = read_pages(root, leagues)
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
                pages.get((*scope, True), ()),
                injuries,
                fixtures,
                with_players=with_players,
                read_time=read_time,
            )
            page, _ = latest_page((page, injuries) for page in pages.get((*scope, False), ()))
            if page is not None:
                evidence = _evidence(page)
                for fixture, index in fixtures.items():
                    _, latest = _page_kickoffs(page.fixtures, injuries, index)
                    backfills[fixture] = _observation(
                        page,
                        evidence,
                        injuries,
                        index,
                        _next_monday(latest),
                        with_players=with_players,
                    )
            daily = _historical_daily(pages.get((*scope, True), ()))
            if daily is not None:
                evidence = _evidence(daily)
                # This is training-only. Keep the real receipt as evidence and
                # apply the same membership checks as an ordinary backfill.
                historical = _VerifiedPage(daily.stamp, daily.fixtures, dict(daily=False))
                for fixture in daily.fixtures.keys() & fixtures.keys():
                    index = fixtures[fixture]
                    _, latest = _page_kickoffs(daily.fixtures, injuries, index)
                    if evidence.captured <= latest or fixture in backfills:
                        continue
                    daily_backfills[fixture] = _observation(
                        historical,
                        evidence,
                        injuries,
                        index,
                        _next_monday(latest),
                        with_players=with_players,
                    )
        # A league can have a daily page before it has its own fixture index.
        for (league, code, season, daily), group in pages.items():
            if daily and (league, code, season) not in by_scope:
                for page in group:
                    read_time.add(page, injuries)
                    page.__dict__.pop("fixtures", None)
        return cls(indices, captures, backfills, daily_backfills, read_time=read_time)

    @staticmethod
    def _captures(pages, injuries, fixtures, *, with_players=False, read_time=None):
        by_time = defaultdict(list)
        for page in pages:
            by_time[utc(page.stamp)].append((page, injuries))
        times = tuple(sorted(by_time))
        captures = []
        for captured in times:
            page, _ = latest_page(by_time[captured])
            if read_time is not None:
                for candidate, _ in by_time[captured]:
                    read_time.add(candidate, injuries)
                    if candidate is not page:
                        candidate.__dict__.pop("fixtures", None)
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
                if captured < _page_kickoffs(snapshots, injuries, fixtures[key])[0]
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
            self.indices,
            captures,
            backfills,
            daily,
            full_profile=self.full_profile,
            read_time=self._read_time.truncated(cutoff) if self._read_time else None,
        )

    def _index(self, row, *, target):
        members = row.get("member_ids", (row["match_id"],))
        indices = {
            self.indices[item]["provider_fixture_id"]: self.indices[item]
            for item in members
            if item in self.indices
        }
        if not indices and self.full_profile:
            indices = self._same_fixture(row, target=target)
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
        if self.full_profile and backfill_allowed:
            daily = self.daily_backfills.get(fixture)
            if daily is not None and (mode == OPTIMISTIC_REFERENCE or daily.available < cutoff):
                return daily, "daily_backfilled", None
        if failed_capture is not None:
            return failed_capture
        return None, None, "capture_receipt_missing"

    def _fallback(self, row, cutoff, reason):
        if self.full_profile and reason == "fixture_identity_missing" and self._read_time:
            return self._read_time.resolve(row, cutoff)
        return None

    def identity_receipt(self, row, cutoff):
        index, reason = self._index(row, target=True)
        if index is None:
            match = self._fallback(row, cutoff + pd.Timedelta(nanoseconds=1), reason)
            if match is None:
                return {}
            return dict(
                exact_fallback=False,
                after_cutoff=False,
                read_time=True,
                provider_fixture_id=match[0],
            )
        captured = index.get("captured_utc")
        return dict(
            exact_fallback=not any(
                member in self.indices for member in row.get("member_ids", (row["match_id"],))
            ),
            after_cutoff=captured is not None and utc(captured) > cutoff,
            read_time=False,
            provider_fixture_id=index["provider_fixture_id"],
        )

    def _lookup(self, row, cutoff, mode):
        index, reason = self._index(row, target=mode != "training")
        if index is None:
            match = self._fallback(row, cutoff, reason) if mode == "cutoff" else None
            if match is None:
                return None, _unknown(reason)
            fixture, obs = match
            source = "captured"
        else:
            fixture = index["provider_fixture_id"]
            latest_at = row["kickoff_utc"]
            if mode in ("training", "cutoff"):
                latest_at = min(latest_at, cutoff)
            obs, source, reason = self._picked(index, latest_at, cutoff, mode)
            if obs is None:
                return None, _unknown(reason)
        cells = {
            f"{side}_absence": _cell(
                count,
                reason=("team_absent_from_capture" if obs.reason == "one_side" else obs.reason)
                if count is None
                else None,
                source=source,
                available=obs.available,
                page=obs.page,
                fixture=fixture,
            )
            for side, count in zip(SIDES, obs.counts, strict=True)
        }
        if mode == "training":
            cells["absence_roster_rows"] = obs.roster_rows
        return obs, cells

    def cells(self, row, cutoff, *, mode="strict"):
        return self._lookup(row, cutoff, mode)[1]

    def players(self, row, cutoff):
        """Read a verified per-side roster from a page observed strictly before cutoff."""
        obs, cells = self._lookup(row, cutoff, "cutoff")
        return (obs.player_ids if obs is not None else UNKNOWN_COUNTS), cells

    def later_players(self, row, cutoff):
        """Display only: the roster as it is known today, even if it was filled in later."""
        obs, cells = self._lookup(row, cutoff, OPTIMISTIC_REFERENCE)
        return (obs.player_ids if obs is not None else UNKNOWN_COUNTS), cells

    def training_players(self, row, cutoff, *, captured_only=False):
        """Read player IDs on the same strict availability clock as training counts."""
        index, reason = self._index(row, target=False)
        if index is None:
            return UNKNOWN_COUNTS, _unknown(reason)
        latest_at = min(cutoff, row["kickoff_utc"])
        mode = "cutoff" if captured_only else "training"
        obs, _, _ = self._picked(index, latest_at, cutoff, mode)
        return (obs.player_ids if obs is not None else UNKNOWN_COUNTS), self.cells(
            row, cutoff, mode=mode
        )
