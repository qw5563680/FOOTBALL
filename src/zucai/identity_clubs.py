"""One fail-closed decision for club IDs across competitions (T68/T186/T209)."""

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta

from zucai import identity_veto, league_registry
from zucai.identity_binding import _category_veto
from zucai.identity_categories import apply_team_exceptions, load_categories
from zucai.identity_cups import UNKNOWN_ROUND, CupEvidence
from zucai.predict.goal_pricing.known_schedule import fdorg_round
from zucai.predict.goal_pricing.same_level_form import competition_kind
from zucai.sources.apif_aliases import binding_scope_allows
from zucai.sources.apif_identity_guard import (
    excluded_matches,
    legacy_origin_leagues,
    legacy_reuse_reason,
    load_exclusions,
    load_geography,
)
from zucai.sources.apif_stats import instant
from zucai.sources.fd_ingest import WINDOW, _canonical, normalize_team

# Owner decision, 2026-12-19. Strictly less than 48 hours is a conflict.
CLASH = timedelta(hours=48)
AUTO = "程序自己认"
CLASHED = "撞车"
DUPLICATE = "同一赛事两个编号指向同一支球队"
LATE = "认过以后出现撞车"
MARK = "t209:"
UNAPPROVED = "已有生效的球队ID关联，新别名未获核准"


def same_national_side(origin, target):
    """Between national competitions one provider ID is one side.

    A youth side may also play in a senior competition (friendlies), never the other way
    round. Senior men keep the owner's signed list (T204) and stay out of this rule.
    """
    first, second = origin.split("/"), target.split("/")
    if not (first[0] == second[0] == "national" and first[1] == second[1]):
        return False
    return first[2] != "senior" or (first[1] == "women" and second[2] == "senior")


def old_binding_reason(index, provider, league, key, owner):
    """Validate a stored club binding, never create one from a similar name."""
    # Import lazily: reconciliation itself uses ClubIndex. Supplying its lookup
    # keeps this read-only, including when the caller only has a SQLite snapshot.
    from zucai.sources.apif_reconcile import _formal_entry

    if key in index.aliases.get(league, {}):
        return UNAPPROVED
    if index.geography is None:
        index.geography = load_geography()
    location = index.geography.by_league(provider, league)
    if not location or location.kind == "national":
        return UNAPPROVED
    try:
        if index.one(f"{provider}:{league}:team:{key}") != owner:
            return "来源绑定与正式球队不符"
        entry, origins = _formal_entry(None, index.aliases, league, key, lookup=index)
        if entry is None:
            if any(_canonical(index.aliases, origin, key) for origin in index.aliases):
                return "同编号的生效对照均带范围，不能借用"
            return "其他赛事没有同编号的生效对照"
        if index.one(normalize_team(entry["canonical"])) != owner:
            return "同一接口编号的正式对照指向别的球队"
    except ValueError as exc:
        return str(exc)
    return legacy_reuse_reason(index.geography, provider, index.aliases, league, key, origins)


def check_stored_binding(index, provider, league, key, team, binding):
    if identity_veto.excluded(provider, league, key):
        raise ValueError(f"程序认队已排除：{binding}")
    if automatic_marker(binding) not in team.aliases and (
        team.name.startswith(("apif:", "fdorg:", "fd:", "jc:"))
        or old_binding_reason(index, provider, league, key, team)
    ):
        raise ValueError(f"{UNAPPROVED}：{binding}")


def _category_map(registry, path):
    categories = load_categories(registry, path)
    approved = {}
    for code, item in categories.items():
        if item["status"] == "approved":
            approved.setdefault(item["league"], []).append((code, item))
    return {league: rows[0] for league, rows in approved.items() if len(rows) == 1}


def _exceptions(registry, categories, aliases):
    # Only use a reviewed exception when both the competition and APIF team agree.
    observations = [
        dict(competition_id=categories[league][0], home=key, away="")
        for league, entries in aliases.items()
        for key in sorted(entries)
        if league in categories
    ]
    apply_team_exceptions(observations, {}, registry)
    return {
        (row["competition_id"], row["home"]): row["home_category_exception"]
        for row in observations
        if "home_category_exception" in row
    }


def _decision(row, owners, aliases, categories, exceptions, provider):
    league, key = row["league"], row["provider_team_id"]
    if len(owners) != 1:
        return "同一接口编号绑定多支正式球队"
    team, (name, labels, origins) = next(iter(owners.items()))
    row.update(
        canonical=name,
        canonical_team_row_id=team,
        bindings=[f"{provider}:{origin}:team:{key}" for origin in sorted(origins)],
    )
    row["display_name"] = next(
        (label for label in [name, *labels] if ":" not in label and re.search("[一-龥]", label)),
        name,
    )
    if league not in categories:
        return "目标赛事未唯一登记获批类别"
    code, target = categories[league]
    row.update(
        competition_id=code, target_category=target["category"], category_proof=target["provenance"]
    )
    prefix = f"{provider}:{league}:team:"
    if (
        prefix + key in labels
        and automatic_marker(prefix + key) not in labels
        and not _canonical(aliases, league, key)
    ):
        # Non-club labels and pending local decisions are not eligible for reuse.
        return UNAPPROVED
    if any(label.startswith(prefix) and label != prefix + key for label in labels):
        return "正式球队在目标赛事已绑定另一接口编号"
    names = {normalize_team(label).casefold() for label in [name, *labels]}
    target_entry = aliases.get(league, {}).get(key, {})
    # An unspecific legacy placeholder can receive a new proposal. Do not replace
    # a pending decision that already names a club or carries an explicit scope.
    if target_entry.get("status") == "proposed" and (
        "binding_scope" in target_entry or target_entry.get("canonical")
    ):
        return "目标赛事对照待批准"
    if "binding_scope" in target_entry and not all(
        binding_scope_allows(target_entry, league, kickoff_utc=match["kickoff_utc"])
        for match in row["matches"]
    ):
        return "目标赛事现有条目范围不允许"
    for other in aliases.get(league, {}):
        mapped = _canonical(aliases, league, other)
        if other != key and mapped and mapped.casefold() in names:
            return "目标赛事正式对照已有另一接口编号"
    usable = []
    for origin in sorted(aliases):
        canonical = _canonical(aliases, origin, key)
        if not canonical:
            continue
        if canonical.casefold() not in names:
            return "同一接口编号的正式对照指向别的球队"
        if origin not in categories:
            continue
        entry = aliases[origin][key]
        if any(
            other != key and mapped and mapped.casefold() in names
            for other in aliases[origin]
            if (mapped := _canonical(aliases, origin, other))
        ):
            return DUPLICATE
        origin_code, category = categories[origin]
        exception = exceptions.get((origin_code, key), {})
        kind = exception.get("category", category["category"])
        if entry.get("binding_scope", {}).get("category", kind) != kind:
            return "来源对照与已批准球队类别冲突"
        if kind != target["category"] and not same_national_side(kind, target["category"]):
            if kind.split("/")[0] != target["category"].split("/")[0]:
                return "国别不符，国家队与俱乐部类别不同"
            return "球队与目标赛事类别不同"
        for label in (name, entry.get("name") or ""):
            if label not in exception.get("allowed_labels", []) and (
                _category_veto(label, kind) or ("青年" in label and "/senior/" in kind)
            ):
                return "队名标记与获批类别冲突"
        # Borrow only the ID evidence. Every target fixture must fit its time limits.
        if all(
            binding_scope_allows(entry, origin, kickoff_utc=m["kickoff_utc"])
            for m in row["matches"]
        ):
            usable.append(
                dict(
                    league=origin,
                    pointer=f"/{origin}/{key}",
                    status=entry["status"],
                    scope=entry.get("binding_scope"),
                    team_category=kind,
                    category_proof=exception.get("provenance", category["provenance"]),
                )
            )
    if not usable:
        return "查不到同编号的生效来源对照及获批类别"
    row["sources"] = usable
    if any(m["source"] != provider for m in row["matches"]):
        return "临时行有非接口比赛"
    return None


def _location(row, aliases, geography):
    league, pid = row["league"], row["provider_team_id"]
    origins = set()
    for source in row["sources"]:
        origin = source["league"]
        if source["scope"]:
            origins.add(origin)
        else:
            origins.update(legacy_origin_leagues(aliases, origin, pid))
    row["origin_leagues"] = sorted(origins)
    reason = geography.legacy_reason(row["provider"], league, origins)
    if reason is None:
        return None
    if reason in {"目标赛事未登记国家或足联", "洲际来源赛事无法确定俱乐部所属国家"}:
        return "需人工核，" + reason
    return "国别不符，" + reason


@dataclass(frozen=True, slots=True)
class Fixture:
    match_id: str
    source: str
    league: str
    home: int | str
    away: int | str
    kickoff: str
    status: str
    counterpart: str | None = None
    round_label: str | None = None
    season: int | None = None
    score: tuple[int, int] | None = None
    penalties: tuple[int, int] | None = None

    def detail(self):
        return dict(
            match_id=self.match_id,
            source=self.source,
            kickoff_utc=self.kickoff,
            home_team_id=self.home,
            away_team_id=self.away,
        )


def collision_check(group, history, *, equivalent=None, include_cancelled=False):
    """Check all pairs touching this group, including a third game behind duplicate rows."""
    ids = {g.match_id for g in group}
    games = {g.match_id: g for g in (*history, *group)}
    ordered = sorted(
        (instant(g.kickoff), g.match_id, g)
        for g in games.values()
        if include_cancelled or g.status != "cancelled"
    )

    def pair(fixture):
        return frozenset((equivalent or {}).get(t, t) for t in (fixture.home, fixture.away))

    nearest = None
    for i, (at, mid, game) in enumerate(ordered):
        if mid not in ids:
            continue
        # Walk both ways from each member, passing over *all* duplicate copies.
        # Once the closest distinct game in that direction is known, stop.
        for direction in (-1, 1):
            j = i + direction
            while 0 <= j < len(ordered):
                when, other_id, other = ordered[j]
                delta = abs(when - at)
                if nearest is not None and delta >= nearest[0]:
                    break
                if not (game.counterpart == other_id and other.counterpart == mid) and not (
                    delta <= WINDOW and (game.source != other.source or pair(game) == pair(other))
                ):
                    nearest = (delta, mid, other_id) if direction > 0 else (delta, other_id, mid)
                    break
                j += direction
    return dict(
        checked_matches=len(ordered),
        closest_hours=nearest[0].total_seconds() / 3600 if nearest else None,
        closest_matches=list(nearest[1:]) if nearest else [],
        clash=bool(nearest and nearest[0] < CLASH),
    )


def label(row, section, reason):
    row.update(section=section, reason=reason)
    return row


def automatic_marker(binding):
    return MARK + binding


def remember_auto(team, binding):
    marker = automatic_marker(binding)
    if marker not in team.aliases:
        team.aliases.append(marker)


def remember_stored_bindings(sides):
    """Linking or reusing a match can skip materialization. Never add a new ID here."""
    for side in sides:
        if side.automatic and side.team and side.binding in side.team.aliases:
            remember_auto(side.team, side.binding)


def _formal_teams(db):
    return {
        i: (name, json.loads(labels))
        for i, name, labels in db.execute("SELECT id,name,aliases FROM teams ORDER BY id")
    }


def database_exclusions(db, teams):
    games = db.execute(
        "SELECT match_id,league,home_team_id,away_team_id FROM matches WHERE source='apif'"
    )
    return excluded_matches(teams, games, load_exclusions())


def _fixtures(db, excluded, team_ids=None):
    query = (
        "SELECT match_id,source,league,home_team_id,away_team_id,kickoff_utc,status,"
        "counterpart_id FROM matches"
    )
    params = ()
    if team_ids is not None and len(team_ids) <= 400:
        if not team_ids:
            return
        placeholders = ",".join("?" for _ in team_ids)
        query += f" WHERE home_team_id IN ({placeholders}) OR away_team_id IN ({placeholders})"
        params = tuple(team_ids) * 2
    for record in db.execute(query, params):
        if record[0] not in excluded:
            yield Fixture(*record)


class ClubIndex:
    """One database snapshot plus all observations in the incoming batch."""

    def __init__(
        self,
        db,
        provider,
        aliases,
        *,
        excluded=(),
        incoming=(),
        categories_path=None,
        include_cancelled=False,
        teams=None,
        requested=None,
    ):
        self.provider, self.aliases = provider, aliases
        self.include_cancelled = include_cancelled
        registry = league_registry.load_registry()
        self.geography = load_geography(registry)
        self.categories = _category_map(registry, categories_path)
        self.exceptions = (
            _exceptions(registry, self.categories, aliases) if provider == "apif" else {}
        )
        teams = _formal_teams(db) if teams is None else teams
        self.temporary = {}
        self.owners = defaultdict(dict)
        self.bound = {}
        self.unmarked = {}
        self.names = defaultdict(set)
        for tid, (name, labels) in teams.items():
            if match := re.fullmatch(rf"{provider}:team:([1-9][0-9]*)", name):
                self.temporary[match[1]] = tid
            if name.startswith(("apif:", "fdorg:", "fd:", "jc:")):
                continue
            for item in (name, *labels):
                self.names[normalize_team(item).casefold()].add(tid)
                if binding := re.fullmatch(rf"{provider}:(.+):team:([1-9][0-9]*)", item):
                    league, pid = binding.groups()
                    self.owners[pid].setdefault(tid, (name, labels, set()))[2].add(league)
                    if automatic_marker(item) in labels:
                        self.bound[league, pid] = tid
                    elif pid not in aliases.get(league, {}):
                        location = self.geography.by_league(provider, league)
                        if location and location.kind != "national":
                            self.unmarked[league, pid] = tid
        self.equivalent = {pid: tid for pid, tid in self.temporary.items()}
        self.active = set()
        self.collisions = set()
        for league, entries in aliases.items():
            reverse = defaultdict(list)
            for pid in entries:
                canonical = _canonical(aliases, league, pid)
                if canonical:
                    self.active.add(pid)
                    for tid in sorted(self.names[canonical.casefold()]):
                        self.owners[pid].setdefault(tid, (*teams[tid], set()))
                        reverse[tid].append(pid)
            for keys in reverse.values():
                if len(keys) > 1:
                    self.collisions.update((league, pid) for pid in keys)
        for pid, owners in self.owners.items():
            if len(owners) == 1:
                tid = next(iter(owners))
                self.equivalent[pid] = tid
                if pid in self.temporary:
                    self.equivalent[self.temporary[pid]] = tid
        self.by_team = defaultdict(list)
        self.groups = defaultdict(list)
        # A capture needs only the affected clubs and any competing IDs for
        # those same owners. Keep their entire history, across all competitions.
        if requested is None:
            keys = self.owners.keys()
        else:
            targets = {tid for pid in requested for tid in self.owners.get(pid, ())}
            keys = {pid for pid, owners in self.owners.items() if targets.intersection(owners)}
        temp = {v: k for k, v in self.temporary.items() if k in keys}
        relevant = temp.keys() | {tid for pid in keys for tid in self.owners[pid]}
        for g in _fixtures(db, excluded, relevant):
            for t in (g.home, g.away):
                if t in relevant:
                    self.by_team[t].append(g)
                    if t in temp:
                        self.groups[g.league, temp[t]].append(g)
        self.incoming = defaultdict(list)
        for g in incoming:
            if g.match_id in excluded:
                continue
            for pid in (g.home, g.away):
                self.incoming[pid].append(g)
                if pid in keys and pid in self.active:
                    self.groups[g.league, pid].append(g)
        self.cups = CupEvidence(db, provider, excluded, incoming, self.owners, self.temporary)
        self.decisions = {}
        duplicates = defaultdict(list)
        for (league, pid), games in sorted(self.groups.items()):
            if _canonical(aliases, league, pid) or (
                requested is not None and (league, pid) in self.bound
            ):
                continue
            row = self.decide(league, pid, games)
            self.decisions[league, pid] = row
            if row["section"] in {"automatic", "round_unknown", "eliminated", "collision"}:
                duplicates[league, row["canonical_team_row_id"]].append(row)
        for rows in duplicates.values():
            if len(rows) > 1:
                for row in rows:
                    label(row, "manual", DUPLICATE)

    def one(self, name):
        owners = self.names.get(name.casefold(), ())
        if len(owners) > 1:
            raise ValueError(f"球队名称或来源ID有多个既有身份：{name}")
        return next(iter(owners), None)

    def check(self, pid, tid, games):
        provisional = self.temporary.get(pid)
        history = [*self.by_team[tid], *self.by_team[provisional], *self.incoming[pid]]
        return collision_check(
            games, history, equivalent=self.equivalent, include_cancelled=self.include_cancelled
        )

    def authority(self, league, pid, matches):
        row = dict(
            provider=self.provider,
            league=league,
            provider_team_id=pid,
            provisional_team_row_id=self.temporary.get(pid),
            matches=matches,
        )
        if identity_veto.excluded(self.provider, league, pid):
            return label(row, "rejected", "所有者已排除这组自动认队")
        if (league, pid) in self.unmarked:
            team = self.unmarked[league, pid]
            name = self.owners[pid][team][0]
            row.update(canonical=name, canonical_team_row_id=team, display_name=name)
            if reason := old_binding_reason(self, self.provider, league, pid, team):
                return label(row, "manual", reason)
            # Existing binding only. Never authorize a new automatic merge here.
            return label(row, "previous", "其他赛事正式对照核实老绑定")
        reason = _decision(
            row, self.owners[pid], self.aliases, self.categories, self.exceptions, self.provider
        )
        if reason:
            return label(row, "manual" if reason == DUPLICATE else "rejected", reason)
        if _canonical(self.aliases, league, pid):
            return label(row, "previous", "本赛事批准条目")
        if reason := _location(row, self.aliases, self.geography):
            return label(row, "manual" if reason.startswith("需人工核") else "rejected", reason)
        kind = competition_kind(league)
        location = self.geography.by_league(self.provider, league)
        if kind == "national" or location.kind == "national":
            if not all(
                same_national_side(source["team_category"], row["target_category"])
                for source in row["sources"]
            ):
                return label(row, "rejected", "国家队赛事不沿用俱乐部身份")
            return row
        if kind in {"cup", "uefa"} or location.kind == "continental":
            row["check_rounds"] = True
            return row
        if kind != "league":
            return label(row, "rejected", "赛事种类未登记")
        return row

    def _cup_check(self, row, games, *, monitored=False):
        league, pid, tid = row["league"], row["provider_team_id"], row["canonical_team_row_id"]
        temporary = self.temporary.get(pid)
        problem = self.cups.check(
            league,
            pid,
            {tid, temporary, pid},
            [*self.by_team[tid], *self.by_team[temporary], *games],
        )
        if not problem:
            return None
        reason, row["evidence_matches"] = problem
        section = "round_unknown" if reason == UNKNOWN_ROUND else "eliminated"
        if monitored:
            return label(row, "late_cup", "认过以后" + reason)
        return label(row, section, reason)

    def decide(self, league, pid, games):
        row = self.authority(league, pid, [g.detail() for g in games])
        if row.get("section"):
            return row
        row.update(self.check(pid, row["canonical_team_row_id"], games))
        if row["clash"]:
            return label(row, "collision", CLASHED)
        if row.get("check_rounds") and self._cup_check(row, games):
            return row
        row["source_entry"] = self.aliases[row["sources"][0]["league"]][pid]
        return label(row, "automatic", AUTO)

    def review_rows(self):
        for key, row in self.decisions.items():
            if identity_veto.excluded(self.provider, *key):
                continue
            if (key[1] in self.active or key in self.unmarked) and row["section"] not in {
                "automatic",
                "previous",
            }:
                yield row
        yield from (r for r in self.monitored() if r["section"] in {"late_clash", "late_cup"})

    def monitored(self):
        for (league, pid), tid in sorted(self.bound.items()):
            if _canonical(self.aliases, league, pid) or identity_veto.excluded(
                self.provider, league, pid
            ):
                continue
            games = [
                g for g in self.by_team[tid] if g.source == self.provider and g.league == league
            ]
            if not games:
                continue
            name, labels, _ = self.owners[pid][tid]
            row = dict(
                provider=self.provider,
                league=league,
                provider_team_id=pid,
                canonical=name,
                canonical_team_row_id=tid,
                display_name=next(
                    (s for s in [name, *labels] if ":" not in s and re.search("[一-龥]", s)), name
                ),
                matches=[g.detail() for g in games],
                applied=True,
            )
            row.update(self.check(pid, tid, games))
            location = self.geography.by_league(self.provider, league)
            if row["clash"]:
                yield label(row, "late_clash", LATE)
            elif (
                competition_kind(league) in {"cup", "uefa"}
                or (location and location.kind == "continental")
            ) and self._cup_check(row, games, monitored=True):
                yield row
            else:
                yield label(row, "automatic", "程序自己认（已并）")


def capture_rules(session, provider, index, rows, statuses, excluded=()):
    """Consider later rows in the same response before granting the first binding."""
    aliases = index.aliases
    incoming = [
        Fixture(
            f"{provider}:{g.provider_match_id}",
            provider,
            g.league,
            str(g.home_provider_id),
            str(g.away_provider_id),
            g.kickoff_utc.isoformat(),
            statuses.get(g.status, "scheduled"),
            round_label=(
                fdorg_round(g.round_label, g.matchday) if provider == "fdorg" else g.round_label
            ),
            season=g.season,
            score=g.full if statuses.get(g.status) == "finished" else None,
            penalties=g.penalties,
        )
        for g, invalid in rows
        if not invalid
    ]
    active = {
        pid
        for entries in aliases.values()
        for pid, entry in entries.items()
        if isinstance(entry, dict) and entry.get("status") in ("approved", "auto_verified")
    }
    requested = {
        pid
        for game in incoming
        for pid in (game.home, game.away)
        if pid in active
        and game.match_id not in excluded
        and (
            pid not in aliases.get(game.league, {})
            or (
                isinstance(aliases[game.league][pid], dict)
                and aliases[game.league][pid].get("status") == "proposed"
            )
        )
        and not index.owners.get(f"{provider}:{game.league}:team:{pid}".casefold())
    }
    if not requested:
        return {}
    db = session.connection().connection.driver_connection
    teams = _formal_teams(db)
    if provider == "fdorg":
        excluded = database_exclusions(db, teams)
    snapshot = ClubIndex(
        db,
        provider,
        aliases,
        teams=teams,
        excluded=excluded,
        incoming=incoming,
        requested=requested,
    )
    return {key: row for key, row in snapshot.decisions.items() if row["section"] == "automatic"}
