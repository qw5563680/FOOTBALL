"""Football-data.co.uk has original spellings instead of provider team IDs."""

from collections import defaultdict

from zucai import identity_veto
from zucai.identity_clubs import (
    AUTO,
    CLASHED,
    LATE,
    MARK,
    Fixture,
    _fixtures,
    _formal_teams,
    collision_check,
    database_exclusions,
    label,
)
from zucai.predict.goal_pricing.same_level_form import competition_kind
from zucai.sources.apif_identity_guard import load_geography
from zucai.sources.fd_ingest import _canonical, _validate, fd_match_id
from zucai.sources.teams import normalize_team


def _country(geography, league):
    locations = {
        location
        for (provider, name), location in geography.leagues.items()
        if name == league and provider != "fd"
    }
    if len(locations) == 1:
        location = locations.pop()
        if location and location.kind == "domestic":
            return location.country
    return None


def same_fd_country(geography, league, origin):
    country = _country(geography, league)
    return (
        competition_kind(league) == competition_kind(origin) == "league"
        and country is not None
        and country == _country(geography, origin)
    )


def _name(value):
    return normalize_team(value).casefold()


def fd_marker(league, raw):
    return f"{MARK}fd:{league}:name:{_name(raw)}"


def _candidates(aliases):
    origins = defaultdict(list)
    for league, entries in aliases.items():
        for raw in entries:
            if canonical := _canonical(aliases, league, raw):
                origins[_name(raw)].append(dict(league=league, raw=raw, canonical=canonical))
    return origins


def _decision(row, names, geography, history, games):
    sources = row["sources"]
    targets = {tid for source in sources for tid in names[_name(source["canonical"])]}
    if len(targets) != 1 or any(not names[_name(source["canonical"])] for source in sources):
        return label(row, "manual", "原名没有唯一的正式球队")
    tid = targets.pop()
    league = row["league"]
    row.update(canonical_team_row_id=tid, canonical=sources[0]["canonical"])
    country = _country(geography, league)
    if not country or competition_kind(league) != "league":
        return label(row, "manual", "目标联赛国家判断不了")
    for origin in sources:
        other = origin["league"]
        if competition_kind(other) != "league" or not _country(geography, other):
            return label(row, "manual", "来源联赛国家判断不了")
        if not same_fd_country(geography, league, other):
            return label(row, "manual", "国别不符")
    old = row["provisional_team_row_id"]
    key = _name(row["provider_team_id"])
    row.update(
        collision_check(
            games, [*history[tid], *history[old], *history[key]], equivalent={old: tid, key: tid}
        )
    )
    if row["clash"]:
        return label(row, "collision", CLASHED)
    return label(row, "automatic", AUTO)


def fd_decisions(db, aliases, *, incoming=()):
    """Same normalized source, league, formal owner and fixture set for stock and imports."""
    origins = _candidates(aliases)
    teams = _formal_teams(db)
    names = defaultdict(set)
    old = {}
    bound = {}
    ambiguous = set()
    for tid, (name, labels) in teams.items():
        if name.startswith(("apif:", "fdorg:", "fd:", "jc:")):
            continue
        for text in (name, *labels):
            names[_name(text)].add(tid)
        if _name(name) in origins:
            if _name(name) in old:
                ambiguous.add(_name(name))
            old[_name(name)] = tid
        for item in labels:
            if item.startswith(MARK + "fd:") and ":name:" in item:
                league, key = item.removeprefix(MARK + "fd:").split(":name:", 1)
                bound[league, tid] = key
    geography = load_geography()
    excluded = database_exclusions(db, teams)
    history = defaultdict(list)
    groups = defaultdict(dict)
    keys = {tid: key for key, tid in old.items()}
    relevant = (
        keys.keys()
        | {tid for _, tid in bound}
        | {
            tid
            for sources in origins.values()
            for s in sources
            for tid in names[_name(s["canonical"])]
        }
    )
    for game in _fixtures(db, excluded):
        for tid in (game.home, game.away):
            if tid in relevant:
                history[tid].append(game)
            if game.source == "fd":
                if tid in keys:
                    groups[game.league, keys[tid]][game.match_id] = game
                if (game.league, tid) in bound:
                    groups[game.league, bound[game.league, tid]][game.match_id] = game
    for game in incoming:
        for key in (game.home, game.away):
            history[key].append(game)
            if key in origins:
                groups[game.league, key][game.match_id] = game
    decisions = {}
    for (league, key), group in sorted(groups.items()):
        sources = origins[key]
        if not sources:
            continue
        if any(source["league"] == league for source in sources):
            continue
        if any(_name(raw) == key for raw in aliases.get(league, {})):
            continue  # A local pending decision remains with the owner.
        games = list(group.values())
        row = dict(
            provider="fd",
            league=league,
            provider_team_id=teams[old[key]][0] if key in old else sources[0]["raw"],
            provisional_team_row_id=old.get(key),
            sources=sources,
            matches=[game.detail() for game in games],
        )
        if identity_veto.excluded("fd", league, row["provider_team_id"]):
            continue
        if key in ambiguous:
            label(row, "manual", "归一后的原名对应多个独立身份")
        else:
            _decision(row, names, geography, history, games)
        if (
            row["section"] in {"automatic", "collision"}
            and bound.get((league, row["canonical_team_row_id"])) == key
        ):
            row["applied"] = True
            if row["clash"]:
                label(row, "late_clash", LATE)
        if old.get(key) and row.get("canonical_team_row_id") == old[key]:
            continue
        decisions[league, key] = row
    return decisions


def capture_aliases(session, games, aliases, leagues, seen):
    """An in-memory view used by both the duplicate checks and the ordinary _team path."""
    incoming = []
    raw_names = defaultdict(set)
    for game in games:
        try:
            _validate(game, seen)
            league = leagues[game.div_code]["league"]
            incoming.append(
                Fixture(
                    fd_match_id(game),
                    "fd",
                    league,
                    _name(game.home_raw),
                    _name(game.away_raw),
                    game.kickoff_utc.isoformat(),
                    "finished",
                )
            )
            for raw in (game.home_raw, game.away_raw):
                if raw not in aliases.get(league, {}):
                    raw_names[league, _name(raw)].add(raw)
        except (ValueError, KeyError, TypeError):
            continue
    missing = {key for _, key in raw_names}
    if not missing or not any(
        _name(raw) in missing for entries in aliases.values() for raw in entries
    ):
        return aliases
    decisions = fd_decisions(
        session.connection().connection.driver_connection, aliases, incoming=incoming
    )
    effective = {league: dict(entries) for league, entries in aliases.items()}
    for key, raws in raw_names.items():
        decision = decisions.get(key)
        if decision and (decision["section"] == "automatic" or decision.get("applied")):
            for raw in raws:
                effective.setdefault(key[0], {})[raw] = dict(
                    status="auto_verified", canonical=decision["canonical"]
                )
    return effective
