"""Geography and approved fixture exclusions for same-provider identity reuse."""

import csv
import io
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select

from zucai.league_registry import load_registry
from zucai.models import Match, Team
from zucai.national_team_scope import RENAMED_NATIONAL_PREFIX
from zucai.sources.apif_aliases import validate_approvals
from zucai.sources.base import _atomic_write
from zucai.sources.fd_ingest import _canonical

DATA = Path(__file__).resolve().parents[3] / "data"
CONFEDERATIONS_PATH = DATA / "football_confederations.json"
EXCLUSIONS_PATH = DATA / "api_football/identity_exclusions.json"


@dataclass(frozen=True)
class CompetitionLocation:
    kind: str
    country: str | None = None
    confederation: str | None = None


class CompetitionGeography:
    def __init__(self, registry, confederations):
        self.confederations = confederations
        self.codes, self.leagues = {}, {}
        for provider, entries in registry["providers"].items():
            for code, entry in entries.items():
                config = entry["config"]
                country = (
                    entry.get("identity_country")
                    or config.get("api_country")
                    or config.get("country")
                )
                federation = entry.get("identity_confederation")
                location = None
                if entry.get("identity_national") or entry.get("mode") == "nations":
                    location = CompetitionLocation("national")
                elif federation:
                    if federation not in confederations:
                        raise ValueError(f"联赛登记使用未知足联：{federation}")
                    location = CompetitionLocation("continental", confederation=federation)
                elif country and country != "World":
                    location = CompetitionLocation("domestic", country=country)
                self.codes[provider, code] = location
                key = provider, config["league"]
                self.leagues[key] = (
                    location if self.leagues.get(key, location) == location else None
                )

    def by_code(self, provider, code):
        return self.codes.get((provider, str(code)))

    def by_league(self, provider, league):
        return self.leagues.get((provider, league))

    def compare(self, origin, target):
        if target is None:
            return "目标赛事未登记国家或足联"
        if origin is None:
            return "来源赛事未登记国家或足联"
        if (origin.kind == "national") != (target.kind == "national"):
            return "国家队与俱乐部赛事之间禁止沿用"
        if origin.kind == "national":
            return None
        if origin.kind == "continental":
            if target.kind == "domestic":
                return "洲际来源赛事无法确定俱乐部所属国家"
            if origin.confederation != target.confederation:
                return f"来源足联 {origin.confederation} 与目标足联 {target.confederation} 不同"
            return None
        if target.kind == "domestic" and origin.country != target.country:
            return f"来源国家 {origin.country} 与目标赛事国家 {target.country} 不同"
        if target.kind == "continental" and origin.country not in self.confederations.get(
            target.confederation, ()
        ):
            return f"来源国家 {origin.country} 不属于目标赛事足联 {target.confederation}"
        return None

    def legacy_reason(self, provider, league, origin_leagues):
        target = self.by_league(provider, league)
        origins = {self.by_league(provider, name) for name in origin_leagues}
        # Domestic evidence establishes the club's country. Continental evidence
        # alone can establish a federation for reuse within that federation.
        domestic = {item for item in origins if item is not None and item.kind == "domestic"}
        national = {item for item in origins if item is not None and item.kind == "national"}
        if len(domestic) > 1 or (domestic and national):
            return "来源赛事登记的国家或球队类别相互冲突"
        if domestic or national:
            return self.compare(next(iter(domestic or national)), target)
        continental = origins - {None}
        if len(continental) > 1:
            return "来源赛事登记的足联相互冲突"
        return self.compare(next(iter(continental), None), target)


def load_geography(registry=None):
    with CONFEDERATIONS_PATH.open(encoding="utf-8") as stream:
        data = json.load(stream)
    countries = {
        federation: frozenset(record["countries"])
        for federation, record in data["confederations"].items()
    }
    return CompetitionGeography(load_registry() if registry is None else registry, countries)


def legacy_origin_leagues(aliases, league, key, visited=frozenset()):
    """Follow a propagated alias to its original formal evidence."""
    if league in visited or _canonical(aliases, league, key) is None:
        return set()
    entry = aliases[league][key]
    if "binding_scope" in entry:
        return set()
    proof = entry.get("evidence", [])
    if not proof or any(item.get("kind") != "same_provider_id" for item in proof):
        return {league}
    origins = set()
    for item in proof:
        sources = (
            [item["source_league"]] if "source_league" in item else item.get("source_leagues", [])
        )
        for source in sources:
            if source == league:
                continue
            origins.update(legacy_origin_leagues(aliases, source, key, visited | {league}))
    return origins


@dataclass(frozen=True)
class Exclusion:
    league: str
    team_id: str
    reason: str
    match_ids: frozenset[str] | None


def _distinct_json(pairs):
    output = {}
    for key, value in pairs:
        if key in output:
            raise ValueError(f"APIF 身份排除清单字段重复：{key}")
        output[key] = value
    return output


def load_exclusions():
    with EXCLUSIONS_PATH.open(encoding="utf-8") as stream:
        data = json.load(stream, object_pairs_hook=_distinct_json)
    if (
        not isinstance(data, dict)
        or set(data) != {"version", "exclusions"}
        or type(data["version"]) is not int
        or data["version"] != 1
        or not isinstance(data["exclusions"], list)
    ):
        raise ValueError("APIF 身份排除清单格式无效")
    exclusions = {}
    for record in data["exclusions"]:
        required = {
            "league",
            "team_id",
            "reason",
            "evidence",
            "status",
            "approved_by",
            "approved_utc",
            "approval_pr",
        }
        if (
            not isinstance(record, dict)
            or not required <= record.keys() <= required | {"match_ids"}
            or record["status"] != "approved"
            or record["approved_by"] != "qw5563680"
        ):
            raise ValueError("APIF 身份排除须有完整的所有者审批记录")
        league, key, reason, evidence = (
            record["league"],
            record["team_id"],
            record["reason"],
            record["evidence"],
        )
        validate_approvals({"exclusions": {"1": record}}, require_metadata=True)
        if (
            not isinstance(league, str)
            or not league.strip()
            or not isinstance(key, str)
            or re.fullmatch(r"[1-9][0-9]*", key) is None
            or not isinstance(reason, str)
            or not reason.strip()
            or not isinstance(evidence, list)
            or not evidence
            or any(
                not isinstance(item, dict)
                or not isinstance(item.get("kind"), str)
                or not item["kind"].strip()
                for item in evidence
            )
            or (league, key) in exclusions
        ):
            raise ValueError("APIF 身份排除证据、赛事或球队 ID 无效或重复")
        ids = record.get("match_ids")
        if "match_ids" in record and (
            not isinstance(ids, list)
            or not ids
            or any(
                not isinstance(mid, str) or re.fullmatch(r"apif:[1-9][0-9]*", mid) is None
                for mid in ids
            )
            or len(ids) != len(set(ids))
        ):
            raise ValueError("APIF 身份排除比赛 ID 无效或重复")
        exclusions[league, key] = Exclusion(league, key, reason, frozenset(ids) if ids else None)
    return exclusions


def matching_exclusions(exclusions, league, team_ids, match_id):
    for team_id in team_ids:
        exclusion = exclusions.get((league, str(team_id)))
        if exclusion and (exclusion.match_ids is None or match_id in exclusion.match_ids):
            yield exclusion


def excluded_database_matches(session, exclusions):
    """Use approved match IDs or the stored provider ID for league-wide exclusions."""
    if not exclusions:
        return {}
    identities = {team.id: (team.name, set(team.aliases)) for team in session.scalars(select(Team))}
    games = session.execute(
        select(Match.match_id, Match.league, Match.home_team_id, Match.away_team_id).where(
            Match.source == "apif", Match.league.in_({league for league, _ in exclusions})
        )
    )
    return excluded_matches(identities, games, exclusions)


def excluded_matches(identities, games, exclusions):
    """Same whole-fixture exclusion for SQL inventory and ORM application."""
    leagues = defaultdict(set)
    exact = defaultdict(set)
    for (league, key), exclusion in exclusions.items():
        leagues[league].add(key)
        for match_id in exclusion.match_ids or ():
            exact[league, match_id].add(key)
    found = {}
    for mid, league, home, away in games:
        raw_ids = set(exact.get((league, mid), ()))
        for identity in (home, away):
            name, aliases = identities[identity]
            raw_ids.update(
                key
                for key in leagues[league]
                if name == f"apif:team:{key}"
                or f"apif:{league}:team:{key}" in aliases
                or f"{RENAMED_NATIONAL_PREFIX}{key}" in aliases
            )
        hits = tuple(matching_exclusions(exclusions, league, raw_ids, mid))
        if hits:
            found[mid] = hits
    return found


def legacy_reuse_reason(geography, provider, aliases, league, key, origins):
    if league in origins and league in legacy_origin_leagues(aliases, league, key):
        # An independently evidenced formal target alias is already local.
        return None
    sources = {
        source for origin in origins for source in legacy_origin_leagues(aliases, origin, key)
    }
    return geography.legacy_reason(provider, league, sources)


def audit_exclusions(rows, exclusions, aliases, match_id, *, scoped_only=False):
    for exclusion in exclusions:
        league, key = exclusion.league, exclusion.team_id
        canonical = _canonical(aliases, league, key)
        if canonical is None and not scoped_only:
            names = {
                name
                for origin, records in aliases.items()
                if key in records and "binding_scope" not in records[key]
                if (name := _canonical(aliases, origin, key))
            }
            canonical = next(iter(names)) if len(names) == 1 else None
        record_block(
            rows, league, key, canonical or "", "批准排除：" + exclusion.reason, [match_id]
        )


def audit_database_exclusions(rows, blocked, games, aliases, *, scoped_only=False):
    for game in games:
        audit_exclusions(
            rows, blocked.get(game.match_id, ()), aliases, game.match_id, scoped_only=scoped_only
        )


def record_block(rows, league, key, canonical, reason, match_ids):
    match_ids = set(match_ids)
    if not match_ids:
        return
    signature = (league, key, canonical, reason)
    rows.setdefault(signature, set()).update(match_ids)


def write_guard_audit(path, rows, *, operation, run_id=""):
    if not rows:
        return
    fields = (
        "operation",
        "run_id",
        "league",
        "team_id",
        "canonical",
        "reason",
        "match_count",
        "match_ids",
    )
    previous = []
    if path.exists():
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            if reader.fieldnames != list(fields):
                raise ValueError("身份防线审计字段无效")
            previous = list(reader)
        if any(None in row or any(v is None for v in row.values()) for row in previous):
            raise ValueError("身份防线审计行无效")
    records = {tuple(row[f] for f in fields if f != "run_id"): row for row in previous}
    for (league, key, canonical, reason), ids in sorted(rows.items()):
        entry = dict(
            operation=operation,
            run_id=run_id,
            league=league,
            team_id=key,
            canonical=canonical,
            reason=reason,
            match_count=str(len(ids)),
            match_ids=json.dumps(sorted(ids)),
        )
        signature = tuple(entry[f] for f in fields if f != "run_id")
        records.setdefault(signature, entry)
    if list(records.values()) == previous:
        return
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fields)
    writer.writeheader()
    writer.writerows(records.values())
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, output.getvalue().encode("utf-8"))
