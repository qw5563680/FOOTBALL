"""Complete-capture injury counts and previous-starting-lineup intersections."""

import json
from collections import defaultdict
from copy import copy
from datetime import timedelta
from functools import cache, lru_cache
from pathlib import Path

from sqlalchemy import inspect, select

from zucai.injuries_identity import (
    INDEX_FIELDS,
    KICKOFF_TOLERANCE,
    after_earlier_kickoff,
    compatible_injury_bindings,
    direct_injury_bindings,
    injury_kickoff,
)
from zucai.injuries_storage import (
    AUDIT_NAME,
    RECEIPT_VERSION,
    read_capture_receipt,
    unresolved_capture_identity,
    verify_capture_row,
)
from zucai.kickoff_moves import session_kickoffs
from zucai.league_registry import provider_config
from zucai.match_rounds import session_seasons
from zucai.models import ApifFixtureIndex, Match, MatchInjury, MatchLineup
from zucai.result_source_groups import merge_known_result_groups
from zucai.result_source_links import load_result_links
from zucai.sources.api_football import LEAGUES
from zucai.sources.apif_injuries import unusable_injury_player
from zucai.sources.apif_stats import instant
from zucai.sources.football_data import read_json
from zucai.stats_client import INJURY_LEAGUES
from zucai.stats_direct import technical_season
from zucai.stats_scope import TECHNICAL_LEAGUES, read_directory, unsupported_reason, use_directory
from zucai.stats_storage import read_audit

VERSION = "t38-injury-features-v1"
REPLAY_ASSUMPTION = "latest_archived_fixture_list_assumed_known_immediately_before_kickoff"
METRICS = ("missing_n", "questionable_n", "missing_last_starters_n")
SOURCE_ORDER = {"jc": 0, "fd": 1, "fdorg": 2, "apif": 3}


@cache
def _catalogue_injury_routes():
    routes = defaultdict(set)
    for code, entry in provider_config("apif").items():
        if int(code) in TECHNICAL_LEAGUES:
            routes[entry["league"]].add(int(code))
    return {league: next(iter(codes)) for league, codes in routes.items() if len(codes) == 1}


def _query_rows(session, query):
    # A view may outlive the transaction that created it. Don't silently
    # reopen the caller's session to resolve an injury or lineup page.
    if session.in_transaction():
        yield from session.execute(query).mappings()
    else:
        with session.get_bind().engine.connect() as connection:
            yield from connection.execute(query).mappings()


class InjuryLookup:
    """Receipts reference immutable injury IDs. Keep only a bounded set of pages."""

    def __init__(self, session, fields=None):
        self.previous = session_kickoffs(session)
        self.seasons = session_seasons(session)
        table = MatchInjury.__table__
        columns = [table.c[name] for name in fields] if fields else list(table.c)
        self.present = inspect(session.connection()).has_table(table.name)
        # A rowid-only probe adds an anonymous table read to SQLite's
        # authorization log. Probe a projected column and count even null rows.
        self.nonempty = (
            self.present
            and session.execute(select(MatchInjury.league).limit(1)).first() is not None
        )

        @lru_cache(maxsize=32)
        def page(start):
            query = select(*columns).where(table.c.id.between(start, start + 255))
            return {row["id"]: dict(row) for row in _query_rows(session, query)}

        self._page = page

    def __bool__(self):
        return self.nonempty

    def get(self, key):
        if self.present and type(key) is int and 0 <= key < 2**63:
            return self._page(key // 256 * 256).get(key)
        return None


def _read_rows(session, model, tables):
    if model.__tablename__ not in tables:
        return []
    table = model.__table__
    query = select(table)
    if model is ApifFixtureIndex:
        # All bindings are needed to detect ambiguity across scopes. Never
        # materialize the (large) original fixture evidence for this lookup.
        query = select(*(table.c[key] for key in (*INDEX_FIELDS, "captured_utc")))
    return (dict(row) for row in session.execute(query).mappings())


def _receipt_rows(directory, name, outcomes=("ingested",)):
    if directory is None:
        return []
    return [
        dict(row, detail=json.loads(row["detail"]))
        for row in read_audit(directory / name)
        if row["outcome"] in outcomes
    ]


def _injury_pages(directory):
    pages = []
    for row in _receipt_rows(directory, AUDIT_NAME, outcomes=("ingested", "rejected")):
        detail = row["detail"]
        if (
            row["endpoint"] != "injuries"
            or not isinstance(detail, dict)
            or detail.get("receipt_version") != RECEIPT_VERSION
        ):
            continue
        try:
            payload = read_capture_receipt(directory.parent.parent, detail)
            verify_capture_row(row, payload)
            fixtures, incomplete = payload["fixtures"], False
        except (OSError, ValueError, KeyError, TypeError, EOFError):
            fixtures, incomplete = {}, True
        row["detail"] = dict(detail, fixtures=fixtures)
        row["unusable"] = incomplete or row["outcome"] != "ingested"
        pages.append(row)
    return pages


def _cell(value=None, *, reason=None, n=0, evidence=None, provenance=None, **extra):
    provenance = provenance or {}
    return dict(
        value=value,
        n=n,
        missing_reason=reason,
        evidence=evidence or [],
        provenance=provenance,
        availability_basis=provenance.get("availability_basis"),
        captured_utc=provenance.get("captured_utc"),
        **extra,
    )


class InjuryPages:
    """Strict daily page selection and read-time identity, shared with offline replay."""

    def __init__(self, indices, injuries, *, directory=None):
        self.directory = directory
        self.indices = indices
        self.injuries = injuries
        self.previous = getattr(injuries, "previous", {})
        self.seasons = getattr(injuries, "seasons", {})
        self.groups = {}
        self.page_scopes = defaultdict(list)
        self.injury_leagues = {
            entry["league"]: int(lid)
            for lid, entry in read_json(LEAGUES).items()
            if int(lid) in INJURY_LEAGUES
        }
        self._team_binding_cache = (None, {})

    def _group(self, match_id):
        while self.groups.get(match_id, match_id) != match_id:
            match_id = self.groups[match_id]
        return match_id

    @staticmethod
    def _row_available(row, cutoff, mode, replay_at):
        captured = instant(row["captured_utc"])
        basis = row["availability_basis"]
        if basis == "backfilled":
            effective = captured if mode == "strict" else replay_at
            reason = "backfilled_not_known" if mode == "strict" else "not_known_before_cutoff"
        elif basis == "captured":
            available = row.get("available_utc")
            if not available:
                return None, "missing_available_utc"
            effective = instant(available)
            if effective < captured or captured >= cutoff:
                return None, "not_known_before_cutoff"
            reason = "not_known_before_cutoff"
        else:
            return None, "unknown_availability_basis"
        return (effective, None) if effective < cutoff else (None, reason)

    def _capture_page(self, scope, cutoff, mode, kickoff):
        pages = self.page_scopes.get(scope, [])
        replay_at = kickoff - timedelta(microseconds=1)
        eligible = [
            row
            for row in pages
            if (
                row["detail"]["daily"] and instant(row["captured_utc"]) < cutoff
                if mode == "strict"
                else replay_at < cutoff
            )
        ]
        if not eligible:
            reason = "capture_receipt_missing"
            if pages:
                reason = (
                    "backfilled_not_known"
                    if mode == "strict" and not any(row["detail"]["daily"] for row in pages)
                    else "not_known_before_cutoff"
                )
            return None, {}, reason
        latest_time = max(instant(row["captured_utc"]) for row in eligible)
        latest = [row for row in eligible if instant(row["captured_utc"]) == latest_time]
        if len({row["raw_sha256"] for row in latest}) > 1:
            return None, {}, "ambiguous_capture_time"
        page = latest[-1]
        provenance = dict(
            captured_utc=page["captured_utc"],
            raw_sha256=page["raw_sha256"],
            raw_location=page["raw_location"],
            capture_record_key=page["record_key"],
            effective_available_utc=(
                instant(page["captured_utc"]) if mode == "strict" else replay_at
            ).isoformat(),
            replay_assumption=REPLAY_ASSUMPTION if mode == "backfill_replay" else None,
        )
        detail = page["detail"]
        if page["unusable"]:
            return None, provenance, "incomplete_capture"
        if detail["empty"]:
            return None, provenance, "empty_capture"
        return page, provenance, None

    def _capture_members(self, page, snapshot):
        rows = {}
        captured = instant(page["captured_utc"])
        for entry in snapshot["entries"]:
            if not isinstance(entry, dict) or type(entry.get("row_id")) is not int:
                return None
            row = self.injuries.get(entry["row_id"])
            if (
                not row
                or any(
                    row[key] != entry.get(key) for key in ("raw_sha256", "version", "record_key")
                )
                or not instant(row["captured_utc"]) <= captured <= instant(row["last_captured_utc"])
            ):
                return None
            rows[row["id"]] = row
        return list(rows.values())

    def _available_snapshot(self, rows, provenance, cutoff, mode, replay_at):
        observed = instant(provenance["captured_utc"])
        for row in rows:
            if mode == "strict":
                backfilled = row["availability_basis"] == "backfilled"
                if observed >= min(cutoff, instant(row["fixture_kickoff_utc"])):
                    reason = "backfilled_not_known" if backfilled else "not_known_before_cutoff"
                    return [], provenance, reason
                # This daily receipt proves the row was observed again before the match.
                if backfilled:
                    continue
            _, reason = self._row_available(row, cutoff, mode, replay_at)
            if reason:
                return [], provenance, reason
        by_player = defaultdict(set)
        for row in rows:
            by_player[row["player_id"]].add((row["team_id"], row["injury_type"]))
        if any(len(values) > 1 for values in by_player.values()):
            return [], provenance, "ambiguous_player_status"
        if mode == "strict" and len(by_player) != len(rows):
            return [], provenance, "same_day_content_conflict"
        bases = sorted({row["availability_basis"] for row in rows})
        provenance.update(
            availability_bases=bases, availability_basis=bases[0] if len(bases) == 1 else "mixed"
        )
        return rows, provenance, None

    def _known_team_bindings(self, cutoff):
        cached_cutoff, bindings = self._team_binding_cache
        if cached_cutoff == cutoff:
            return bindings
        bindings = defaultdict(set)
        for row in self.indices:
            if instant(row["captured_utc"]) < cutoff:
                for side in ("home", "away"):
                    bindings[row[side + "_provider_id"]].add(row[side + "_team_id"])
        self._team_binding_cache = cutoff, bindings
        return bindings

    @staticmethod
    def _read_time_candidates(
        fixtures,
        target_teams,
        kickoff,
        bindings,
        indexed_id,
        previous=(),
        scope=None,
        recorded=None,
    ):
        candidates, failures = [], set()
        for fixture_id, rows in fixtures.items():
            if not rows:
                continue
            teams = {row["provider_team_id"] for row in rows}
            identities = [bindings.get(team, set()) for team in teams]
            overlap = target_teams.intersection(set().union(*identities))
            if fixture_id != indexed_id and not overlap:
                continue
            within = [
                injury_kickoff(
                    kickoff,
                    row["fixture_kickoff_utc"],
                    previous,
                    league_id=scope[0] if scope else None,
                    season=row["provider_season"],
                    recorded_season=recorded,
                )
                for row in rows
            ]
            if not all(within):
                if fixture_id == indexed_id or any(within) or overlap == target_teams:
                    failures.add("read_time_kickoff_mismatch")
            elif any(len(identity) > 1 for identity in identities):
                failures.add("read_time_team_identity_ambiguous")
            elif not all(identities):
                failures.add("read_time_team_identity_missing")
            elif any(not identity <= target_teams for identity in identities):
                failures.add("read_time_unexpected_team")
            else:
                candidates.append(fixture_id)
        return candidates, failures

    def _strict_fixture(self, page, game, index, cutoff, scope):
        snapshots = page["detail"]["fixtures"]
        indexed_id = index["provider_fixture_id"] if index else None
        fixtures = {}
        for fixture_id, snapshot in snapshots.items():
            members = self._capture_members(page, snapshot)
            if members is None or any(
                row["provider_fixture_id"] != fixture_id
                or (row["league"], row["provider_season"]) != (game["league"], scope[1])
                for row in members
            ):
                return [], indexed_id, None, "capture_rows_missing"
            fixtures[fixture_id] = members

        indexed_rows = fixtures.get(indexed_id, [])
        use_index = bool(indexed_rows) and all(
            row[key] is not None for row in indexed_rows for key in ("match_id", "team_id", "side")
        )
        bindings = self._known_team_bindings(cutoff)
        if index and index.get("direct"):
            direct_bindings = {
                index[f"{side}_provider_id"]: {index[f"{side}_team_id"]}
                for side in ("home", "away")
            }
            if any(bindings.get(key, set()) - teams for key, teams in direct_bindings.items()):
                return [], indexed_id, None, "read_time_team_identity_ambiguous"
            bindings = {**bindings, **direct_bindings}
        target_sides = {game[side + "_team_id"]: side for side in ("home", "away")}
        kickoff = instant(game["kickoff_utc"])
        candidates, failures = self._read_time_candidates(
            fixtures,
            set(target_sides),
            kickoff,
            bindings,
            indexed_id,
            self.previous.get(game["match_id"], ()),
            scope,
            self._recorded_season(game),
        )
        if len(candidates) > 1:
            return [], indexed_id, None, "read_time_fixture_ambiguous"
        if indexed_id and candidates and indexed_id != candidates[0]:
            return [], indexed_id, None, "read_time_identity_conflict"
        if indexed_id in snapshots:
            fixture_id = indexed_id
        elif candidates:
            fixture_id = candidates[0]
        else:
            for reason in (
                "read_time_unexpected_team",
                "read_time_team_identity_ambiguous",
                "read_time_team_identity_missing",
                "read_time_kickoff_mismatch",
            ):
                if reason in failures:
                    return [], indexed_id, None, reason
            return [], indexed_id, None, "fixture_absent_from_capture"

        snapshot = snapshots[fixture_id]
        if snapshot["conflicts"]:
            return [], fixture_id, None, "same_day_content_conflict"
        if unresolved_capture_identity(snapshot, self.injuries):
            return [], fixture_id, None, "unresolved_injury_identity"

        if use_index:
            bindings = {
                index[side + "_provider_id"]: {index[side + "_team_id"]}
                for side in ("home", "away")
            }
        rows, reason = self._bind_fixture_rows(
            fixtures[fixture_id], game, index, bindings, scope[0]
        )
        path = (
            "direct"
            if index and index.get("direct")
            else "index"
            if use_index
            else "index+read_time"
            if index
            else "read_time"
        )
        return rows, fixture_id, path, reason

    def _bind_fixture_rows(self, members, game, index, bindings, league_id=None):
        rows = []
        group = self._group(game["match_id"])
        target_sides = {game[side + "_team_id"]: side for side in ("home", "away")}
        kickoff = instant(game["kickoff_utc"])
        for row in members:
            if not injury_kickoff(
                kickoff,
                row["fixture_kickoff_utc"],
                self.previous.get(game["match_id"], ()),
                league_id=league_id,
                season=row["provider_season"],
                recorded_season=self._recorded_season(game),
            ):
                return [], "read_time_kickoff_mismatch"
            mapping = bindings.get(row["provider_team_id"], set())
            if not mapping:
                return [], "read_time_team_identity_missing"
            if len(mapping) > 1:
                return [], "read_time_team_identity_ambiguous"
            team_id = next(iter(mapping))
            side = target_sides.get(team_id)
            if side is None:
                return [], "read_time_unexpected_team"
            if (
                (index and row["provider_team_id"] != index[side + "_provider_id"])
                or (row["team_id"] is not None and row["team_id"] != team_id)
                or (row["side"] is not None and row["side"] != side)
                or (row["match_id"] is not None and self._group(row["match_id"]) != group)
            ):
                return [], "read_time_identity_conflict"
            if not unusable_injury_player(row):
                rows.append(dict(row, match_id=game["match_id"], team_id=team_id, side=side))
        return rows, None if rows else "incomplete_capture"

    def _recorded_season(self, game):
        key = game["match_id"]
        season = self.seasons.get(key)
        if season is not None or key.startswith("apif:"):
            return season
        # Non-APIF targets can be linked after the round was imported.
        peers = (game.get("counterpart_id"), self._group(key), *game.get("member_ids", ()))
        found = {
            self.seasons[peer]
            for peer in peers
            if peer and peer.startswith("apif:") and peer in self.seasons
        }
        return found.pop() if len(found) == 1 else None

    def _strict_scope(self, game, *, catalogue_scope):
        league = game["league"]
        kickoff = instant(game["kickoff_utc"])
        if league in self.injury_leagues:
            code = self.injury_leagues[league]
            return code, technical_season(kickoff, code, self._recorded_season(game))
        if catalogue_scope and (code := _catalogue_injury_routes().get(league)) is not None:
            with use_directory(self.directory):
                season = technical_season(
                    kickoff, code, self._recorded_season(game), catalogue_only=True
                )
                # A later coverage switch cannot revoke an existing receipt.
                # _capture_page still enforces the cutoff and identity checks.
                if season is not None and (
                    self.page_scopes.get((code, season))
                    or unsupported_reason(code, season, "injuries") is None
                ):
                    return code, season
        return None


class InjuryFeatures(InjuryPages):
    """Read rows and their archived capture receipts into a working view.

    Line-up rows are the exception: the table holds every backfilled season, so only
    the fixtures a previous-match lookup names are read, each on first use.
    """

    def __init__(self, session):
        bind = session.get_bind()
        tables = set(inspect(bind).get_table_names())
        database = bind.engine.url.database
        root = Path(database).parent if database and database != ":memory:" else None
        super().__init__(
            tuple(_read_rows(session, ApifFixtureIndex, tables)),
            InjuryLookup(session),
            directory=read_directory(root),
        )
        self.matches = {row["match_id"]: row for row in _read_rows(session, Match, tables)}
        self.result_links = load_result_links(session)
        self._proof_views = {}
        self.direct_indices = (
            tuple(direct_injury_bindings(session).values()) if self.injuries else ()
        )
        self._session = session
        self._has_lineups = MatchLineup.__tablename__ in tables
        self._fixture_lineups = {}
        directory = root / "state/audit" if root else None
        self.pages = _injury_pages(directory)
        self.lineup_receipts = [
            row
            for row in _receipt_rows(directory, "stats_ingest_audit.csv")
            if row["endpoint"] == "lineups"
        ]
        self.groups = {key: key for key in self.matches}
        exact = {}
        # Exact canonical team IDs and UTC kickoff agree with the experiment host's
        # history deduplication. No provider names or approximate matching are used.
        for game in self.matches.values():
            identity = (
                game["league"],
                instant(game["kickoff_utc"]),
                game["home_team_id"],
                game["away_team_id"],
            )
            previous = exact.setdefault(identity, game["match_id"])
            left, right = self._group(game["match_id"]), self._group(previous)
            self.groups[max(left, right)] = min(left, right)
        # Consistent explicit counterparts additionally cover recorded clock offsets.
        for game in self.matches.values():
            other = self.matches.get(game["counterpart_id"])
            if (
                other
                and all(
                    game[key] == other[key] for key in ("league", "home_team_id", "away_team_id")
                )
                and abs(instant(game["kickoff_utc"]) - instant(other["kickoff_utc"]))
                <= timedelta(hours=3)
            ):
                left, right = self._group(game["match_id"]), self._group(other["match_id"])
                self.groups[max(left, right)] = min(left, right)
        self.index_groups = defaultdict(list)
        self.direct_index_groups = defaultdict(list)
        self.histories = defaultdict(list)
        self.lineup_capture_groups = defaultdict(list)
        self.group_clocks = {}
        for row in self.indices:
            self.index_groups[self._group(row["match_id"])].append(row)
        for row in self.direct_indices:
            self.direct_index_groups[self._group(row["match_id"])].append(row)
        for row in self.matches.values():
            group = self._group(row["match_id"])
            kickoff = instant(row["kickoff_utc"])
            earliest, latest = self.group_clocks.get(group, (kickoff, kickoff))
            self.group_clocks[group] = min(earliest, kickoff), max(latest, kickoff)
            if row["status"] == "finished":
                for side in ("home", "away"):
                    self.histories[row[side + "_team_id"]].append(row)
        for row in self.pages:
            detail = row["detail"]
            self.page_scopes[detail["provider_league_id"], detail["provider_season"]].append(row)
        for row in self.lineup_receipts:
            self.lineup_capture_groups[row["provider_fixture_id"]].append(row)

    def _proof_view(self, cutoff):
        links = tuple(link for link in self.result_links if instant(link[2]) < cutoff)
        if not links:
            return self
        if links not in self._proof_views:
            view = copy(self)
            view.groups = dict(self.groups)
            merge_known_result_groups(view.groups, self.matches, links, cutoff)
            view.index_groups = defaultdict(list)
            view.direct_index_groups = defaultdict(list)
            view.group_clocks = {}
            for row in self.indices:
                view.index_groups[view._group(row["match_id"])].append(row)
            for row in self.direct_indices:
                view.direct_index_groups[view._group(row["match_id"])].append(row)
            for row in self.matches.values():
                group = view._group(row["match_id"])
                kickoff = instant(row["kickoff_utc"])
                first, last = view.group_clocks.get(group, (kickoff, kickoff))
                view.group_clocks[group] = min(first, kickoff), max(last, kickoff)
            self._proof_views[links] = view
        return self._proof_views[links]

    def _index(self, game, cutoff=None):
        group = self._group(game["match_id"])
        candidates = self.index_groups.get(group, [])
        if cutoff is not None:
            candidates = [row for row in candidates if instant(row["captured_utc"]) < cutoff]
        direct = self.direct_index_groups.get(group, [])
        if not candidates:
            candidates = direct
        elif len(candidates) == len(direct) == 1 and not compatible_injury_bindings(
            candidates[0], direct[0]
        ):
            return None, "fixture_identity_mismatch"
        if len(candidates) != 1:
            return (
                None,
                "fixture_identity_missing" if not candidates else "fixture_identity_ambiguous",
            )
        row = candidates[0]
        if (
            any(row[key] != game[key] for key in ("league", "home_team_id", "away_team_id"))
            or abs(instant(row["kickoff_utc"]) - instant(game["kickoff_utc"])) > KICKOFF_TOLERANCE
        ):
            return None, "fixture_identity_mismatch"
        return row, None

    def _lineups(self, fixture_id):
        rows = self._fixture_lineups.get(fixture_id)
        if rows is None:
            rows = []
            if self._has_lineups:
                table = MatchLineup.__table__
                # Ascending id is the order the former whole-table read returned.
                query = (
                    select(table)
                    .where(
                        table.c.provider == "apif",
                        table.c.endpoint == "lineups",
                        table.c.provider_fixture_id == fixture_id,
                    )
                    .order_by(table.c.id)
                )
                rows = [dict(row) for row in _query_rows(self._session, query)]
            self._fixture_lineups[fixture_id] = rows
        return rows

    def _snapshot(self, index, cutoff, mode, kickoff):
        page, provenance, reason = self._capture_page(
            (index["provider_league_id"], index["season"]), cutoff, mode, kickoff
        )
        if provenance:
            provenance["provider_fixture_id"] = index["provider_fixture_id"]
        if reason:
            return [], provenance, reason
        detail = page["detail"]
        if detail["daily"] and after_earlier_kickoff(
            kickoff, self.previous.get(index["match_id"], ()), page["captured_utc"]
        ):
            return [], provenance, "not_known_before_cutoff"
        snapshot = detail["fixtures"].get(index["provider_fixture_id"])
        if snapshot is None:
            return [], provenance, "fixture_absent_from_capture"
        if snapshot["conflicts"]:
            return [], provenance, "same_day_content_conflict"
        if unresolved_capture_identity(snapshot, self.injuries):
            return [], provenance, "unresolved_injury_identity"
        members = self._capture_members(page, snapshot)
        if members is None:
            return [], provenance, "capture_rows_missing"
        replay_at = kickoff - timedelta(microseconds=1)
        accepted = []
        for row in members:
            side = row["side"]
            if (
                side not in {"home", "away"}
                or row["provider_fixture_id"] != index["provider_fixture_id"]
                or row["match_id"] is None
                or self._group(row["match_id"]) != self._group(index["match_id"])
                or row["team_id"] != index[side + "_team_id"]
                or row["provider_team_id"] != index[side + "_provider_id"]
            ):
                return [], provenance, "unresolved_injury_identity"
            if not unusable_injury_player(row):
                accepted.append(row)
        if not accepted:
            return [], provenance, "incomplete_capture"
        return self._available_snapshot(accepted, provenance, cutoff, mode, replay_at)

    def _strict_snapshot(self, game, cutoff, kickoff, *, catalogue_scope=False):
        index, index_reason = self._index(game, cutoff)
        if index:
            game = dict(game, member_ids=(f"apif:{index['provider_fixture_id']}",))
        scope = self._strict_scope(game, catalogue_scope=catalogue_scope)
        if scope is None and catalogue_scope and index:
            captured_scope = index["provider_league_id"], index["season"]
            if captured_scope in self.page_scopes:
                scope = captured_scope
        if scope is None:
            return [], {}, "no_injury_source_for_league", None
        if index_reason and index_reason != "fixture_identity_missing":
            return [], {}, index_reason, None
        if index and (index["provider_league_id"], index["season"]) != scope:
            indexed_scope = index["provider_league_id"], index["season"]
            if not any(
                self._strict_scope(dict(game, kickoff_utc=old), catalogue_scope=catalogue_scope)
                == indexed_scope
                for old in self.previous.get(game["match_id"], ())
            ):
                return [], {}, "fixture_identity_mismatch", None
            scope = indexed_scope
        page, provenance, reason = self._capture_page(scope, cutoff, "strict", kickoff)
        if provenance and index:
            provenance["provider_fixture_id"] = index["provider_fixture_id"]
        if reason:
            if reason == "capture_receipt_missing" and index_reason:
                reason = index_reason
            return [], provenance, reason, None

        rows, fixture_id, path, reason = self._strict_fixture(page, game, index, cutoff, scope)
        provenance["provider_fixture_id"] = fixture_id
        if reason:
            return [], provenance, reason, None
        rows, provenance, reason = self._available_snapshot(
            rows, provenance, cutoff, "strict", None
        )
        return rows, provenance, reason, path

    def _previous(self, game, team, cutoff):
        groups = defaultdict(list)
        for previous in self.histories.get(team, []):
            if (
                previous["status"] == "finished"
                and team in (previous["home_team_id"], previous["away_team_id"])
                and self._group(previous["match_id"]) != self._group(game["match_id"])
            ):
                groups[self._group(previous["match_id"])].append(previous)
        representatives = []
        for group, rows in groups.items():
            earliest, latest = self.group_clocks[group]
            # Filter the completed fixture, not an earlier source copy that can
            # survive after its later counterpart has already been excluded.
            if latest + timedelta(hours=3) >= cutoff:
                continue
            representative = min(
                rows, key=lambda row: (SOURCE_ORDER.get(row["source"], 99), row["match_id"])
            )
            representatives.append(
                dict(
                    representative,
                    kickoff_utc=latest.isoformat(),
                    earliest_kickoff_utc=earliest.isoformat(),
                )
            )
        if not representatives:
            return None, "previous_finished_match_missing"
        latest = max(instant(row["kickoff_utc"]) for row in representatives)
        matches = [row for row in representatives if instant(row["kickoff_utc"]) == latest]
        return (matches[0], None) if len(matches) == 1 else (None, "previous_match_ambiguous")

    def _starters(self, previous, team, cutoff, mode):
        index, reason = self._index(previous)
        if reason:
            return None, {}, "previous_" + reason
        fixture_id = index["provider_fixture_id"]
        receipts = [
            row
            for row in self.lineup_capture_groups.get(fixture_id, [])
            if mode == "backfill_replay" or instant(row["captured_utc"]) < cutoff
        ]
        rows_by_key = defaultdict(list)
        for row in self._lineups(fixture_id):
            rows_by_key[row["record_key"]].append(row)
        kickoff = instant(previous["kickoff_utc"])
        latest = self.group_clocks.get(self._group(previous["match_id"]), (kickoff, kickoff))[1]
        replay_at = max(kickoff, latest) + timedelta(hours=3)
        receipts.sort(key=lambda row: instant(row["captured_utc"]), reverse=True)
        for receipt in receipts:
            detail = receipt["detail"]
            provenance = {
                key: receipt[key] for key in ("captured_utc", "raw_sha256", "raw_location")
            }
            provenance.update(
                match_id=previous["match_id"],
                provider_fixture_id=fixture_id,
                replay_assumption="previous_kickoff_plus_3h" if mode == "backfill_replay" else None,
            )
            simultaneous = {
                row["raw_sha256"]
                for row in receipts
                if instant(row["captured_utc"]) == instant(receipt["captured_utc"])
            }
            if len(simultaneous) > 1:
                return None, provenance, "ambiguous_previous_lineup_capture"
            if detail.get("empty"):
                return None, provenance, "empty_previous_lineup_capture"
            if detail.get("rejected"):
                return None, provenance, "incomplete_previous_lineup_capture"
            selected = []
            unavailable = False
            for key in detail.get("record_keys", []):
                candidates = [
                    row
                    for row in rows_by_key.get(key, [])
                    if instant(row["captured_utc"]) <= instant(receipt["captured_utc"])
                ]
                if not candidates:
                    return None, provenance, "previous_lineup_capture_rows_missing"
                exact = [row for row in candidates if row["raw_sha256"] == receipt["raw_sha256"]]
                selected_row = max(
                    exact or candidates,
                    key=lambda row: (instant(row["captured_utc"]), row["version"]),
                )
                _, row_reason = self._row_available(selected_row, cutoff, mode, replay_at)
                if row_reason:
                    unavailable = True
                    break
                selected.append(selected_row)
            if unavailable:
                continue
            side = "home" if team == index["home_team_id"] else "away"
            selected = [row for row in selected if row["side"] == side]
            if not any(row["role"] == "team" for row in selected) or any(
                row["team_id"] != team
                or row["match_id"] != index["match_id"]
                or row["provider_team_id"] != index[side + "_provider_id"]
                for row in selected
            ):
                return None, provenance, "previous_lineup_missing"
            starters = [row for row in selected if row["role"] == "start"]
            ids = {row["player_id"] for row in starters}
            if None in ids or len(ids) != len(starters) or len(ids) != 11:
                return None, provenance, "previous_starters_incomplete"
            provenance["evidence"] = [self._evidence(row) for row in starters]
            return ids, provenance, None
        return None, {}, "previous_lineup_not_known" if receipts else "previous_lineup_missing"

    @staticmethod
    def _evidence(row):
        return {
            key: row[key]
            for key in (
                "id",
                "match_id",
                "team_id",
                "player_id",
                "captured_utc",
                "available_utc",
                "availability_basis",
                "raw_sha256",
                "raw_location",
                "version",
            )
        }

    def build(self, target, *, as_of, mode="strict", catalogue_scope=False):
        game = dict(self.matches.get(target["match_id"], {}), **target)
        cutoff = min(instant(as_of), instant(game["kickoff_utc"]))
        view = self._proof_view(cutoff)
        earliest = view.group_clocks.get(view._group(game["match_id"]), (cutoff, cutoff))[0]
        cutoff = min(cutoff, earliest, instant(game.get("earliest_kickoff_utc", cutoff)))
        return self._proof_view(cutoff)._build(
            target, as_of=cutoff, mode=mode, catalogue_scope=catalogue_scope
        )

    def _build(self, target, *, as_of, mode="strict", catalogue_scope=False):
        if mode not in {"strict", "backfill_replay"}:
            raise ValueError("伤停可知口径须为 strict/backfill_replay")
        game = dict(self.matches.get(target["match_id"], {}), **target)
        kickoff = instant(game["kickoff_utc"])
        earliest = self.group_clocks.get(self._group(game["match_id"]), (kickoff, kickoff))[0]
        # The host keeps the latest group kickoff for completed-match history,
        # but target evidence must be known before the earliest aligned kickoff.
        kickoff = min(kickoff, earliest, instant(game.get("earliest_kickoff_utc", kickoff)))
        cutoff = min(instant(as_of), kickoff)
        if mode == "strict":
            rows, provenance, reason, identity_path = self._strict_snapshot(
                game, cutoff, kickoff, catalogue_scope=catalogue_scope
            )
        else:
            index, reason = self._index(game)
            rows, provenance = [], {}
            if reason is None:
                rows, provenance, reason = self._snapshot(index, cutoff, mode, kickoff)
        result = dict(
            feature_version=VERSION,
            provider="apif",
            match_id=game["match_id"],
            feature_cutoff=cutoff.isoformat(),
            availability_mode=mode,
            validation_status="historical_replay_unvalidated"
            if mode == "backfill_replay"
            else "experimental_unvalidated",
            replay_assumption=REPLAY_ASSUMPTION if mode == "backfill_replay" else None,
        )
        if mode == "strict":
            result.update(
                identity_path=identity_path,
                page={
                    "collected_utc": provenance["captured_utc"],
                    "raw_sha256": provenance["raw_sha256"],
                    "raw_location": provenance["raw_location"],
                }
                if provenance and reason != "incomplete_capture"
                else None,
                sides={},
            )
        for side in ("home", "away"):
            side_rows = [row for row in rows if row["side"] == side]
            side_reason = reason or ("team_absent_from_capture" if not side_rows else None)
            evidence = [
                dict(self._evidence(row), injury_type=row["injury_type"]) for row in side_rows
            ]
            if mode == "strict":
                if side_reason == "team_absent_from_capture":
                    status = "页内有本场但未列出该队"
                elif side_reason in {"fixture_absent_from_capture", "empty_capture"}:
                    status = "页内没有本场"
                else:
                    status = "未取得" if side_reason else "已列出"
                result["sides"][side] = {
                    "status": status,
                    "records": [
                        {
                            key: row[key]
                            for key in (
                                "match_id",
                                "side",
                                "player_id",
                                "player_name",
                                "injury_type",
                                "reason",
                                "captured_utc",
                            )
                        }
                        for row in side_rows
                    ],
                }
            if side_reason:
                result[side] = {
                    key: _cell(reason=side_reason, provenance=provenance) for key in METRICS
                }
                continue
            missing = {
                row["player_id"] for row in side_rows if row["injury_type"] == "Missing Fixture"
            }
            questionable = {
                row["player_id"] for row in side_rows if row["injury_type"] == "Questionable"
            }
            cells = {
                "missing_n": _cell(
                    len(missing), n=len(missing), evidence=evidence, provenance=provenance
                ),
                "questionable_n": _cell(
                    len(questionable), n=len(questionable), evidence=evidence, provenance=provenance
                ),
            }
            previous, previous_reason = self._previous(game, game[side + "_team_id"], cutoff)
            starters, lineup = None, {}
            if previous is not None:
                starters, lineup, previous_reason = self._starters(
                    previous, game[side + "_team_id"], cutoff, mode
                )
            cells["missing_last_starters_n"] = _cell(
                len(missing & starters) if starters is not None else None,
                n=len(starters) if starters is not None else 0,
                reason=previous_reason,
                evidence=evidence,
                provenance=provenance,
                previous_lineup=lineup,
                previous_match_id=previous["match_id"] if previous else None,
            )
            result[side] = cells
        return result


def injury_inputs(features):
    """The two frozen home-minus-away model inputs and their missingness reasons."""
    values, reasons = {}, []
    for metric, name in (
        ("missing_n", "missing_diff"),
        ("missing_last_starters_n", "missing_last_starters_diff"),
    ):
        home, away = (features[side][metric] for side in ("home", "away"))
        values[name] = (
            home["value"] - away["value"]
            if home["value"] is not None and away["value"] is not None
            else None
        )
        for side in ("home", "away"):
            cell = features[side][metric]
            if cell["value"] is None:
                reasons.append(f"{side}_{metric}:{cell['missing_reason'] or 'missing'}")
    return values, sorted(set(reasons))
