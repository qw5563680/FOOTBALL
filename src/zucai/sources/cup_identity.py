"""Cup-only identity evidence, reusing the existing oriented fixture graphs."""

import csv
import hashlib
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from functools import cached_property
from pathlib import Path

from zucai.sources.apif_identity_guard import (
    audit_exclusions,
    legacy_reuse_reason,
    load_exclusions,
    load_geography,
    matching_exclusions,
    record_block,
    write_guard_audit,
)
from zucai.sources.apif_verify import infer_aliases
from zucai.sources.fd_ingest import WINDOW, _canonical
from zucai.sources.fd_verify import _read_official, _utc
from zucai.sources.fdorg_verify import _active, _Fixture, _graph, _new_aliases
from zucai.sources.teams import normalize_team

CUP_LEAGUES = {"fdorg": {"欧冠"}, "apif": {"欧罗巴", "欧协联"}}
CUP_CODES = {"fdorg": {"CL": "欧冠"}, "apif": {"3": "欧罗巴", "848": "欧协联"}}
CUP_IDENTITY_CONFLICT = "跨联赛的同源数字球队 ID 存在规范名冲突"


class CupIdentityConflict(ValueError):
    def __init__(self, league, key, names):
        super().__init__(CUP_IDENTITY_CONFLICT)
        self.details = dict(league=league, team_id=key, names=names)


def _assert_same_team(league, key, names, lookup):
    names = list(dict.fromkeys(names))
    if len(names) < 2:
        return
    try:
        owners = {lookup(name) for name in names}
    except ValueError as exc:
        # The ordinary merge's lookup raises when a name has multiple owners.
        raise CupIdentityConflict(league, key, names) from exc
    if None in owners or len(owners) != 1:
        raise CupIdentityConflict(league, key, names)
    return next(iter(owners))


class _StoredTeams:
    def __init__(self, database):
        with closing(sqlite3.connect(database)) as connection:
            self.rows = [
                (team_id, normalize_team(name), json.loads(encoded or "[]"))
                for team_id, name, encoded in connection.execute(
                    "SELECT id,name,aliases FROM teams"
                )
            ]

    @cached_property
    def names(self):
        owners = defaultdict(set)
        for team_id, canonical, aliases in self.rows:
            for name in (canonical, *aliases):
                owners[normalize_team(name).casefold()].add((team_id, canonical))
        return owners

    def lookup(self, name):
        owners = self.names.get(name.casefold(), ())
        return next(iter(owners)) if len(owners) == 1 else None


def _scope_leagues(provider, scope):
    codes = scope.get("competition" if provider == "fdorg" else "league_id")
    if codes is None:
        return CUP_LEAGUES[provider]
    return {
        CUP_CODES[provider][code] for code in str(codes).split(",") if code in CUP_CODES[provider]
    }


def identity_capture(games, rejected, scope, raw, metadata, sidecar):
    """The importer has already checked scope, HTTP status and raw SHA256."""
    doc = json.loads(raw)
    filters = doc.get("filters", {})
    restricted = ("status", "matchday", "stage", "group", "limit", "offset")
    complete = not rejected and not any(
        values.get(k) not in (None, "", []) for values in (filters, scope) for k in restricted
    )
    if "matches" in doc:
        count = doc.get("resultSet", {}).get("count")
        complete = complete and type(count) is int and count == len(doc["matches"])
    if "season" in scope:
        complete = complete and not any(filters.get(k) for k in ("dateFrom", "dateTo"))
    if "paging" in doc:
        complete = complete and doc["paging"] == {"current": 1, "total": 1}
    return dict(
        games=games,
        scope=scope,
        complete=complete,
        raw_sha256=metadata["sha256"],
        sidecar=str(sidecar),
        seen_utc=metadata["fetched_at_utc"],
    )


def needs_cup_union(provider, scopes):
    return (
        len(scopes) > 1
        and all(s.get("season") is not None for s in scopes)
        and any(_scope_leagues(provider, scope) for scope in scopes)
    )


def capture_cup_history(source, scopes):
    """Stage complete scopes before import; preserve earlier scopes on a later failure."""
    staged = []
    for scope in scopes:
        try:
            path = source.fetch_raw(**scope)
            raw = path.read_bytes()
            games = source.parse(raw, **scope)
            capture = identity_capture(
                games,
                source.rejected,
                scope,
                raw,
                source.store.load_metadata(path),
                path.with_suffix(path.suffix + ".meta.json"),
            )
            staged.append((path, capture))
        except Exception as exc:
            return staged, exc
    return staged, None


def _interval(scope):
    if scope.get("season") is not None:
        year = int(scope["season"])
        return datetime(year, 7, 1, tzinfo=UTC), datetime(year + 1, 7, 1, tzinfo=UTC)
    if scope.get("date"):
        begin = datetime.fromisoformat(scope["date"]).replace(tzinfo=UTC)
        return begin, begin + timedelta(days=1)
    return tuple(
        datetime.fromisoformat(scope[k]).replace(tzinfo=UTC) for k in ("date_from", "date_to")
    )


def _covered(instant, intervals):
    cursor, end = instant - WINDOW, instant + WINDOW
    for begin, finish in sorted(intervals):
        if begin > cursor:
            return False
        cursor = max(cursor, finish)
        if cursor > end:
            return True
    return False


def _persisted_bindings(database, provider, league, *, stored=None):
    prefix = f"{provider}:{league}:team:"
    found = {}
    stored = _StoredTeams(database) if stored is None else stored
    for team_id, canonical, aliases in stored.rows:
        for binding in aliases:
            if not binding.startswith(prefix):
                continue
            key = binding.removeprefix(prefix)
            if key in found and found[key]["canonical"] != canonical:
                raise ValueError("既有来源球队 ID 关联冲突")
            found[key] = dict(
                canonical=canonical,
                status="auto_verified",
                evidence=[dict(kind="database_binding", binding=binding, team_id=team_id)],
            )
    return found


def _bridge(
    provider, database, league, labels, aliases, *, matches=None, guard_rows=None, stored=None
):
    geography = load_geography()
    stored = _StoredTeams(database) if stored is None else stored
    matches = {} if matches is None else matches
    guard_rows = {} if guard_rows is None else guard_rows
    # The old bridge sees only old evidence. Keep scoped rows in `aliases` for
    # conflict validation, but never let them authorize this runtime fallback.
    entries = {
        key: deepcopy(entry)
        for key, entry in aliases.get(league, {}).items()
        if provider != "apif" or "binding_scope" not in entry
    }
    known = defaultdict(list)
    legacy = defaultdict(list)
    for source_league, records in aliases.items():
        # Check the originating league's complete reverse map, including IDs
        # absent from this cup capture. A colliding domestic identity is no anchor.
        if any(_canonical(aliases, source_league, key) for key in labels if key in records):
            _active(aliases, source_league)
        for key in labels:
            if key in records:
                name = _canonical(aliases, source_league, key)
                if name:
                    known[key].append((source_league, name))
                    if provider != "apif" or "binding_scope" not in records[key]:
                        legacy[key].append((source_league, name))
    base_sha = hashlib.sha256(json.dumps(aliases, sort_keys=True).encode()).hexdigest()
    persisted = _persisted_bindings(database, provider, league, stored=stored)
    denied = set()
    for key, names in legacy.items():
        # An existing binding is already local to this competition.
        if key in persisted:
            continue
        if reason := legacy_reuse_reason(
            geography, provider, aliases, league, key, [origin for origin, _ in names]
        ):
            denied.add(key)
            entries.pop(key, None)
            record_block(guard_rows, league, key, names[0][1], reason, matches.get(key, ()))
    for key, record in persisted.items():
        if key not in labels:
            continue
        known[key].append((league, record["canonical"]))
        legacy[key].append((league, record["canonical"]))
        if not _canonical({league: entries}, league, key):
            entries[key] = {"name": labels[key], **record}
    renamed = {}
    for key, names in known.items():
        owner = _assert_same_team(league, key, (name for _, name in names), stored.lookup)
        if owner is not None:
            renamed[key] = owner[1]
    for key, names in legacy.items():
        if key not in denied and not _canonical({league: entries}, league, key):
            entries[key] = dict(
                name=labels[key],
                canonical=names[0][1],
                status="auto_verified",
                evidence=[
                    dict(
                        kind="same_provider_id",
                        provider=provider,
                        team_id=key,
                        source_leagues=sorted({name for name, _ in names}),
                        source_aliases_sha256=base_sha,
                    )
                ],
            )
    # Only a resolved old/new disagreement changes a runtime entry's spelling.
    for key in renamed.keys() & entries.keys():
        if _canonical({league: entries}, league, key):
            entries[key]["canonical"] = renamed[key]
    if provider == "apif":
        _check_inferred_names(aliases, league, entries, stored.lookup)
    else:
        _active({league: entries}, league)
    return entries


def _check_inferred_names(aliases, league, entries, lookup):
    """Scoped rows still veto conflicting names, without supplying graph anchors."""
    for source_league, records in aliases.items():
        for key in entries.keys() & records.keys():
            old = _canonical(aliases, source_league, key)
            inferred = _canonical({league: entries}, league, key)
            if old and inferred:
                _assert_same_team(league, key, (old, inferred), lookup)
    # Include scoped target rows absent from the capture in the reverse map.
    active = _active({league: {**aliases.get(league, {}), **entries}}, league)
    owners = set()
    for name in active.values():
        owner = lookup(name)
        if owner is not None:
            if owner in owners:
                raise ValueError(f"Existing alias conflict for {owner[1]}")
            owners.add(owner)


def _audit_aliases(path, rows):
    if path.name == "apif_cup_aliases.csv":
        from zucai.sources.apif_audit import audit_cup_aliases

        return audit_cup_aliases(path, rows)
    fields = ["league", "team_id", "name", "canonical", "status", "reason", "evidence"]
    previous = []
    if path.exists():
        with path.open(encoding="utf-8", newline="") as stream:
            previous = list(csv.DictReader(stream))
    seen = {tuple(r.get(k, "") for k in fields) for r in previous}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        if stream.tell() == 0:
            writer.writeheader()
        for row in rows:
            values = tuple(row.get(k, "") for k in fields)
            if values not in seen:
                writer.writerow(row)
                seen.add(values)


def resolve_cup_aliases(
    provider,
    database,
    aliases,
    captures,
    audit_dir,
    *,
    exclusions=None,
    guard_rows=None,
    identity_conflicts=None,
    blocked_dates=None,
    stored_champions=False,
):
    """Return runtime aliases; checked-in files and non-cup policies stay untouched."""
    if provider == "apif":
        from zucai.sources.apif_aliases import validate_approvals

        validate_approvals(aliases)
        if exclusions is None:
            exclusions = load_exclusions()
    exclusions = exclusions or {}
    write_audit = guard_rows is None
    guard_rows = {} if guard_rows is None else guard_rows
    groups, coverage = defaultdict(dict), defaultdict(list)
    provenance, incomplete = {}, set()
    for capture in captures:
        # CUP_CODES also determines online backfill defaults. Only the offline
        # caller can extend the identity bridge to a verified CL season page.
        leagues = _scope_leagues(provider, capture["scope"])
        if stored_champions and provider == "apif" and capture["scope"].get("league_id") == 2:
            leagues = {"欧冠"}
        eligible = CUP_LEAGUES[provider] | leagues
        for game in capture["games"]:
            if game.league not in eligible:
                continue
            group, mid = groups[game.league], game.provider_match_id
            if mid in group and (
                group[mid].home_provider_id,
                group[mid].away_provider_id,
                group[mid].kickoff_utc,
            ) != (game.home_provider_id, game.away_provider_id, game.kickoff_utc):
                raise ValueError("跨原件比赛身份冲突")
            group[mid] = game
            provenance[mid] = {k: capture[k] for k in ("raw_sha256", "sidecar", "seen_utc")}
        if capture["complete"]:
            for league in leagues:
                coverage[league].append(_interval(capture["scope"]))
        else:
            incomplete.update(leagues)
    if not groups:
        return aliases
    updated = deepcopy(aliases)
    official = _read_official(database)
    stored = _StoredTeams(database)
    audit = []
    for league, indexed in groups.items():
        observed = list(indexed.values())
        dates = (blocked_dates or {}).get(league, ())
        games, blocked_games = [], []
        matches = defaultdict(set)
        for game in observed:
            if dates and game.kickoff_utc.astimezone(UTC).date().isoformat() in dates:
                # Keep whole-window coverage, but this rejected day cannot supply graph proof.
                blocked_games.append(game)
                continue
            mid = f"{provider}:{game.provider_match_id}"
            team_ids = (game.home_provider_id, game.away_provider_id)
            blocks = tuple(matching_exclusions(exclusions, league, team_ids, mid))
            if blocks:
                blocked_games.append(game)
                audit_exclusions(guard_rows, blocks, aliases, mid)
                continue
            games.append(game)
            for key in team_ids:
                matches[str(key)].add(mid)
        if dates and not games:
            continue
        labels = {
            str(key): name
            for g in games
            for key, name in ((g.home_provider_id, g.home_raw), (g.away_provider_id, g.away_raw))
        }
        bridge_blocks = {}
        try:
            entries = _bridge(
                provider,
                database,
                league,
                labels,
                aliases,
                matches=matches,
                guard_rows=bridge_blocks,
                stored=stored,
            )
        except CupIdentityConflict as exc:
            if identity_conflicts is None:
                raise
            identity_conflicts.append(exc.details)
            continue
        blocked_ids = set()
        for (name, key, canonical, reason), ids in bridge_blocks.items():
            record_block(guard_rows, name, key, canonical, reason, ids)
            blocked_ids.update(ids)
        if blocked_ids:
            blocked_games.extend(
                game for game in games if f"{provider}:{game.provider_match_id}" in blocked_ids
            )
            games = [
                game for game in games if f"{provider}:{game.provider_match_id}" not in blocked_ids
            ]
        jc = [row for row in official if row["league"] == league]
        valid = league not in incomplete and all(
            _covered(_utc(j["kickoff_utc"]), coverage[league])
            or not any(abs(g.kickoff_utc - _utc(j["kickoff_utc"])) <= WINDOW for g in observed)
            for j in jc
        )
        # Guarded fixtures cannot supply positive evidence or make a competing
        # official fixture look unique after they are removed from the graph.
        if blocked_games:
            jc = [
                row
                for row in jc
                if all(
                    abs(_utc(row["kickoff_utc"]) - game.kickoff_utc) > WINDOW
                    for game in blocked_games
                )
            ]
        if games and valid and provider == "fdorg":
            identity = [
                _Fixture(
                    g.provider_match_id,
                    g.home_provider_id,
                    g.away_provider_id,
                    g.kickoff_utc,
                    g.home_raw,
                    g.away_raw,
                    g.status,
                    None,
                )
                for g in games
            ]
            graph = _graph(identity, jc, _active({league: entries}, league))
            entries = _new_aliases(
                identity, jc, entries, graph, provenance[games[0].provider_match_id]
            )
            for entry in entries.values():
                for proof in entry.get("evidence", []):
                    if "fdorg_id" in proof:
                        mid = int(proof["fdorg_id"].split(":")[1])
                        if mid in provenance:
                            proof.update(provenance[mid])
        elif games and valid:
            entries = infer_aliases(games, jc, aliases=entries, provenance=provenance)
        if provider == "apif":
            try:
                _check_inferred_names(aliases, league, entries, stored.lookup)
            except CupIdentityConflict as exc:
                if identity_conflicts is None:
                    raise
                identity_conflicts.append(exc.details)
                continue
            for key, entry in aliases.get(league, {}).items():
                if "binding_scope" in entry and not _canonical({league: entries}, league, key):
                    # No independent legacy proof: retain only this entry's own
                    # authority so downstream per-game scope checks still apply.
                    entries[key] = deepcopy(entry)
        for key, label in labels.items():
            if not _canonical({league: entries}, league, key):
                entries[key] = dict(
                    name=label,
                    canonical=None,
                    status="proposed",
                    reason="缺少完整且双向唯一的主客方向比赛证据",
                )
            entry = entries[key]
            audit.append(
                dict(
                    league=league,
                    team_id=key,
                    name=label,
                    canonical=entry.get("canonical") or "",
                    status=entry["status"],
                    reason=entry.get("reason", ""),
                    evidence=json.dumps(
                        entry.get("evidence", []), ensure_ascii=False, sort_keys=True
                    ),
                )
            )
        _active({league: entries}, league)
        updated[league] = entries
    _audit_aliases(Path(audit_dir) / f"{provider}_cup_aliases.csv", audit)
    if write_audit:
        write_guard_audit(
            Path(audit_dir) / f"{provider}_identity_guard.csv", guard_rows, operation="cup-bridge"
        )
    return updated


def alignment_counts(games, aliases):
    teams = defaultdict(set)
    for game in games:
        teams[game.league].update((str(game.home_provider_id), str(game.away_provider_id)))
    result = {}
    for league, ids in teams.items():
        aligned = sum(_canonical(aliases, league, key) is not None for key in ids)
        result[league] = dict(
            teams=len(ids),
            aligned_teams=aligned,
            unmatched_teams=len(ids) - aligned,
            alignment_rate=aligned / len(ids) if ids else None,
        )
    return result


def league_counts(database, provider):
    with sqlite3.connect(database) as con:
        rows = con.execute(
            "SELECT m.league,count(*),count(r.match_id) FROM matches m "
            "LEFT JOIN results r USING(match_id) WHERE m.source=? GROUP BY m.league",
            (provider,),
        )
        return {league: dict(matches=matches, results=results) for league, matches, results in rows}
