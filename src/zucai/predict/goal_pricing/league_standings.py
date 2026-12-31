"""Point-in-time standings shared by T157, T164 and the offline health check."""

import json
import re
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from itertools import groupby
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd

from zucai.predict.base import utc
from zucai.predict.seasons import season_bounds, season_for

ZONES_PATH = Path(__file__).resolve().parents[4] / "data/model/league_zones.json"
ADJUSTMENTS_PATH = ZONES_PATH.with_name("league_adjustments.json")
_FIELDS = {"teams", "rounds", "europe_slots", "relegation_slots", "regular_only", "evidence"}
_FORMATS = {
    None: set(),
    "fixed": {"format"},
    "split": {"format", "after", "groups", "group_rounds", "tiebreak"},
    "conferences": {"format", "members", "leader"},
}
_COMMON = {"league", "season", "kind", "evidence", "note"}
_FIXTURE = {"match_id", "home", "away", "kickoff_utc"}
_ADJUSTMENT_FIELDS = {
    "points": _COMMON | {"effective_utc", "team", "points"},
    "result": _COMMON | _FIXTURE | {"effective_utc", "home_goals", "away_goals"},
    "playoff": _COMMON | _FIXTURE,
}
_POSTSEASON = re.compile(
    r"play[\s-]?offs?|relegation|promotion|championship round|finals?|附加赛|升降级|决赛"
    r"|\bround\s+of\s+\d+\b|\bplay-in\b|\b\d+(?:st|nd|rd|th)\s+place\b|\bMLS Cup\b",
    re.I,
)
_SPLIT = re.compile(r"(?:championship|relegation) (?:round|group) - \d+", re.I)
_REGULAR = re.compile(
    r"(?:regular season|regular stage|league stage|matchday|round)\s*(?:-\s*)?(\d+)",
    re.I,
)


@dataclass(frozen=True, slots=True)
class Adjustment:
    kind: str
    effective_utc: pd.Timestamp | None
    evidence: tuple[str, ...]
    note: str
    team: str | None = None
    points: int = 0
    match_id: str | None = None
    home: str | None = None
    away: str | None = None
    kickoff_utc: pd.Timestamp | None = None
    home_goals: int = 0
    away_goals: int = 0

    def active_at(self, cutoff):
        return self.effective_utc is None or cutoff is None or self.effective_utc <= cutoff


@dataclass(frozen=True, slots=True)
class LeagueZone:
    teams: int
    rounds: int
    europe_slots: int
    relegation_slots: int
    regular_only: bool
    evidence: tuple[str, ...]
    europe_ceiling: int | None = None
    format: str | None = None
    after: int | None = None
    groups: tuple[int, ...] = ()
    group_rounds: tuple[int, ...] = ()
    tiebreak: tuple[str, ...] = ()
    members: tuple[tuple[str, ...], ...] = ()
    leader: str = "league"
    adjustments: tuple[Adjustment, ...] = ()
    shootout_points: tuple[int, int] | None = None

    @property
    def round_limit(self):
        # Matchday numbers can include byes and restart after a split.
        return self.rounds if self.format is None else None

    def accepts(self, label):
        if self.format == "split" and isinstance(label, str) and _SPLIT.fullmatch(label.strip()):
            return True
        return league_round(label, self.round_limit) is not False

    def games(self, club):
        if self.format == "split" and club.group is not None:
            return self.after + self.group_rounds[club.group]
        return self.rounds


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _sources(value):
    return (
        isinstance(value, list)
        and value
        and all(
            _text(url) and url.startswith("https://") and urlsplit(url).hostname for url in value
        )
    )


def _positive(n):
    return type(n) is int and n > 0


def _split_valid(entry):
    after, groups, extra = entry["after"], entry["groups"], entry["group_rounds"]
    return (
        _positive(after)
        and all(isinstance(v, list) and len(v) == 2 for v in (groups, extra))
        and all(_positive(n) and n > 1 for n in groups)
        and all(_positive(n) for n in extra)
        and sum(groups) == entry["teams"]
        and entry["rounds"] == after + max(extra)
        and after % (entry["teams"] - 1) == 0
        and all(n % (size - 1) == 0 for n, size in zip(extra, groups, strict=True))
        and entry["tiebreak"] in (["goals", "difference"], ["difference", "goals"])
    )


def _valid_format(entry, ceiling):
    teams, rounds = entry["teams"], entry["rounds"]
    match entry.get("format"):
        case "fixed":
            return rounds >= teams - 1
        case "split":
            return _split_valid(entry)
        case "conferences":
            groups = entry["members"]
            if not (
                entry["leader"] in ("league", "conference")
                and entry["relegation_slots"] == 0
                and isinstance(groups, list)
                and len(groups) >= 2
                and all(isinstance(group, list) and len(group) > ceiling for group in groups)
            ):
                return False
            names = [name for group in groups for name in group]
            return (
                all(_text(n) and n.strip() == n for n in names)
                and len(names) == len(set(names)) == teams
            )
        case _:
            return rounds == 2 * (teams - 1)


def _zone(entry, label):
    if not isinstance(entry, dict):
        raise ValueError(f"{label} 字段缺失或多余")
    kind = entry.get("format")
    if (kind is not None and not isinstance(kind, str)) or kind not in _FORMATS:
        raise ValueError(f"{label} 赛制无效")
    if "shootout_points" in entry:
        points = entry["shootout_points"]
        if not (
            isinstance(points, list)
            and len(points) == 2
            and all(type(p) is int for p in points)
            and 3 > points[0] > points[1] >= 0
        ):
            raise ValueError(f"{label} 点球积分无效")
    required = _FIELDS | _FORMATS[kind]
    if (kind and "europe_ceiling" not in entry) or set(entry) - {
        "europe_ceiling",
        "shootout_points",
    } != required:
        raise ValueError(f"{label} 字段缺失或多余")
    teams, rounds = entry["teams"], entry["rounds"]
    europe, relegation = entry["europe_slots"], entry["relegation_slots"]
    ceiling = entry.get("europe_ceiling", europe)
    if (
        any(type(n) is not int for n in (teams, rounds, europe, relegation, ceiling))
        or teams < 3
        or rounds < 1
        or min(europe, relegation) < 0
        or not europe <= ceiling < teams - relegation
        or type(entry["regular_only"]) is not bool
        or not _sources(entry["evidence"])
        or not _valid_format(entry, ceiling)
    ):
        raise ValueError(f"{label} 赛制或出处无效")
    fields = dict(entry, europe_ceiling=ceiling)
    for name in ("groups", "group_rounds", "tiebreak", "evidence", "shootout_points"):
        if name in fields:
            fields[name] = tuple(fields[name])
    if "members" in fields:
        fields["members"] = tuple(map(tuple, fields["members"]))
    return LeagueZone(**fields)


def _timestamp(value):
    if not _text(value) or datetime.fromisoformat(value).utcoffset() != timedelta(0):
        raise ValueError("积分调整需使用 UTC 时间")
    return utc(value)


def _adjustment(entry, zones):
    kind = entry.get("kind") if isinstance(entry, dict) else None
    if not isinstance(kind, str) or kind not in _ADJUSTMENT_FIELDS:
        raise ValueError("积分调整类型无效")
    if set(entry) != _ADJUSTMENT_FIELDS[kind]:
        raise ValueError("积分调整字段缺失或多余")
    key = entry["league"], entry["season"]
    if (
        not all(map(_text, key))
        or key not in zones
        or not _sources(entry["evidence"])
        or not _text(entry["note"])
    ):
        raise ValueError("积分调整赛季或出处无效")
    fields = {k: v for k, v in entry.items() if k not in ("league", "season")}
    fields["effective_utc"] = None if kind == "playoff" else _timestamp(entry["effective_utc"])
    fields["evidence"] = tuple(entry["evidence"])
    if kind == "points":
        if not _text(entry["team"]) or type(entry["points"]) is not int or not entry["points"]:
            raise ValueError("积分调整球队或分数无效")
    else:
        if (
            not all(_text(entry[k]) for k in ("home", "away", "match_id"))
            or entry["home"] == entry["away"]
            or (
                kind == "result"
                and any(
                    type(n) is not int or n < 0 for n in (entry["home_goals"], entry["away_goals"])
                )
            )
        ):
            raise ValueError("积分调整比赛或比分无效")
        fields["kickoff_utc"] = _timestamp(entry["kickoff_utc"])
    return key, Adjustment(**fields)


def _read(path, name, expected):
    value = json.loads(Path(path).read_bytes())
    if (
        not isinstance(value, dict)
        or set(value) != {"schema_version", name}
        or type(value["schema_version"]) is not int
        or value["schema_version"] != 1
        or not isinstance(value[name], expected)
    ):
        raise ValueError(f"联赛积分配置 {name} 版本或结构无效")
    return value[name]


def read_league_zones(path=ZONES_PATH, *, adjustments_path=None):
    zones = {}
    for league, seasons in _read(path, "leagues", dict).items():
        if not league.strip() or not isinstance(seasons, dict) or not seasons:
            raise ValueError(f"联赛积分配置 {league!r} 缺有效赛季")
        for season, entry in seasons.items():
            season_bounds(season, league)
            zones[league, season] = _zone(entry, f"联赛积分配置 {league} {season}")
    changes = defaultdict(list)
    for entry in _read(adjustments_path or ADJUSTMENTS_PATH, "adjustments", list):
        key, change = _adjustment(entry, zones)
        if change.match_id and any(
            previous.match_id == change.match_id and "playoff" in (previous.kind, change.kind)
            for previous in changes[key]
        ):
            raise ValueError(f"{key} 附加赛编号重复或与改判冲突：{change.match_id}")
        changes[key].append(change)
    for key, entries in changes.items():
        ordered = sorted(
            entries, key=lambda item: (item.effective_utc is not None, item.effective_utc)
        )
        zones[key] = replace(zones[key], adjustments=tuple(ordered))
    return zones


def league_round(round_name, max_rounds=None):
    """True for a recognized regular round, False for a known nonregular round."""
    if not isinstance(round_name, str):
        return None
    label = round_name.strip()
    if _POSTSEASON.search(label):
        return False
    match = _REGULAR.fullmatch(label)
    if match is None:
        return None
    number = int(match.group(1))
    return 0 < number and (max_rounds is None or number <= max_rounds)


@dataclass(frozen=True, slots=True)
class _Club:
    team: int
    played: int = 0
    points: int = 0
    scored: int = 0
    conceded: int = 0
    group: int | None = None

    def add(self, scored, conceded, draw_points):
        points = draw_points if scored == conceded else 3 * int(scored > conceded)
        return _Club(
            self.team,
            self.played + 1,
            self.points + points,
            self.scored + scored,
            self.conceded + conceded,
            self.group,
        )


def _ranked(table):
    return tuple(
        sorted(
            table.values(),
            key=lambda club: (
                club.group,
                -club.points,
                club.conceded - club.scored,
                -club.scored,
                club.team,
            ),
        )
    )


def _pressure(gap, remaining, progress):
    if gap is None:
        return None
    # At season end a nonzero separation is saturated rather than divided by zero.
    return progress * max(-1.0, min(1.0, gap / max(1, remaining * 3)))


def _controls(club, table, zone):
    leader = table[0].points
    if zone.format == "conferences":
        league_lead = max(c.points for c in table)
        table = tuple(c for c in table if c.group == club.group)
        leader = league_lead if zone.leader == "league" else table[0].points
    upper = zone.format == "split" and club.group == 0
    lower = zone.format == "split" and club.group == 1
    index = table.index(club)
    remaining = zone.games(club) - club.played
    progress = club.played / zone.games(club)
    leader_gap = leader - club.points
    europe_gap = None
    if zone.europe_slots:
        edge = zone.europe_slots if index < zone.europe_slots else zone.europe_slots - 1
        europe_gap = club.points - table[edge].points
    relegation_gap = None
    if zone.relegation_slots:
        edge = zone.teams - zone.relegation_slots
        threshold = edge - 1 if index >= edge else edge
        relegation_gap = club.points - table[threshold].points

    best = club.points + 3 * remaining
    cannot_win = lower or best < leader
    ceiling = zone.europe_slots if zone.europe_ceiling is None else zone.europe_ceiling
    locked_out = lower and ceiling <= zone.groups[0]
    cannot_reach_europe = locked_out or ceiling == 0 or best < table[ceiling - 1].points
    safe = (
        upper
        or not zone.relegation_slots
        or (
            sum(
                other.points + 3 * (zone.games(other) - other.played) < club.points
                for other in table
            )
            >= zone.relegation_slots
        )
    )
    no_stakes = cannot_win and cannot_reach_europe and safe
    # Keep the actual point differences for diagnostics. Only pressure saturates.
    return {
        "played": club.played,
        "remaining": remaining,
        "points": club.points,
        "rank": index + 1,
        "gap_leader": leader_gap,
        "gap_europe": europe_gap,
        "gap_relegation": relegation_gap,
        "mathematically_no_stakes": no_stakes,
        "season_progress": progress,
        "leader_pressure": progress if lower else _pressure(leader_gap, remaining, progress),
        "europe_pressure": -progress
        if locked_out and europe_gap is not None
        else _pressure(europe_gap, remaining, progress),
        "relegation_pressure": progress
        if upper and relegation_gap is not None
        else _pressure(relegation_gap, remaining, progress),
        "no_stakes": progress * int(no_stakes),
    }


@dataclass(frozen=True, slots=True)
class _Game:
    kickoff: pd.Timestamp
    match_id: str
    home: int
    away: int
    scored: int
    conceded: int
    home_name: str | None
    away_name: str | None
    home_penalties: int | None = None
    away_penalties: int | None = None

    @property
    def identity(self):
        return self.home, self.away, self.kickoff

    @property
    def order(self):
        return self.kickoff, self.match_id

    @classmethod
    def from_row(cls, row):
        return cls(
            utc(row["kickoff_utc"]),
            row["match_id"],
            row["home_id"],
            row["away_id"],
            int(row["home_goals"]),
            int(row["away_goals"]),
            row.get("home"),
            row.get("away"),
            row.get("home_penalties"),
            row.get("away_penalties"),
        )


def _owners(games):
    names = defaultdict(set)
    for game in games.values():
        names[game.home_name].add(game.home)
        names[game.away_name].add(game.away)
    return names


def _unique(names):
    return {name: next(iter(ids)) for name, ids in names.items() if len(ids) == 1}


def _fixture_key(change, aliases, unique):
    return aliases.get(
        change.match_id, (unique.get(change.home), unique.get(change.away), change.kickoff_utc)
    )


def _adjust(games, changes, aliases, audit=None):
    """Apply rulings only to a private copy of fixtures visible at this checkpoint."""
    results = games.copy()
    unique = _unique(_owners(games))
    excluded = set()
    points = Counter()
    for change in changes:
        if change.kind == "points":
            team = unique.get(change.team)
            if team is not None:
                points[team] += change.points
            if audit is not None:
                audit.append(dict(team=change.team, team_id=team, points=change.points))
            continue

        identity = _fixture_key(change, aliases, unique)
        home, away, _ = identity
        original = games.get(identity)
        if change.kind == "playoff":
            game = original
            if game is not None:
                excluded.add(identity)
            action = "不进表" if game else "没找到"
        elif original is not None:
            game = replace(original, scored=change.home_goals, conceded=change.away_goals)
            action = "改判"
        elif home is not None and away is not None and home != away:
            game = _Game(
                change.kickoff_utc,
                change.match_id,
                home,
                away,
                change.home_goals,
                change.away_goals,
                change.home,
                change.away,
            )
            action = "加进表"
        else:
            game = None
            action = "队名未唯一对上"
        if change.kind == "result" and game is not None:
            results[game.identity] = game
        if audit is not None:
            audit.append(
                dict(
                    match_id=change.match_id,
                    action=action,
                    source=original.match_id if original else None,
                    kickoff=(game.kickoff if game else change.kickoff_utc).isoformat(),
                    score=[original.scored, original.conceded] if original else None,
                    teams=[game.home, game.away] if game else [home, away],
                )
            )
    for identity in excluded:
        results.pop(identity)
    return results, points


class _Table:
    """Kickoff-ordered prefix. Immutable clubs allow earlier snapshots to share it."""

    def __init__(self, zone, points=None):
        self.zone = zone
        self.points = points or {}
        self.clubs = {}
        self.pairs = Counter()
        self.split = False
        self.conferences = {name: i for i, group in enumerate(zone.members) for name in group}
        self.error = None
        self.skipped = []
        self.last = None

    def _finished(self, game):
        if len(self.clubs) < self.zone.teams:
            return False
        known = [self.clubs[t] for t in (game.home, game.away) if t in self.clubs]
        return all(c.played == self.zone.games(c) for c in known or self.clubs.values())

    def _split_groups(self):
        def rank(club):
            values = {"goals": club.scored, "difference": club.scored - club.conceded}
            return club.points, *(values[k] for k in self.zone.tiebreak)

        ordered = sorted(self.clubs.values(), key=rank, reverse=True)
        line = self.zone.groups[0]
        if rank(ordered[line - 1]) == rank(ordered[line]):
            return "分区线同分且无法区分"
        self.clubs = {
            club.team: replace(club, group=int(i >= line)) for i, club in enumerate(ordered)
        }
        self.split = True
        return None

    def _add(self, game):
        zone = self.zone
        if self._finished(game):
            self.skipped.append(game.match_id)
            return None
        for team, name in ((game.home, game.home_name), (game.away, game.away_name)):
            group = self.conferences.get(name)
            if zone.members and (
                group is None or (team in self.clubs and self.clubs[team].group != group)
            ):
                return "球队不在分区名单或分区不一致"
            if team not in self.clubs:
                self.clubs[team] = _Club(team, points=self.points.get(team, 0), group=group)
        if len(self.clubs) > zone.teams:
            return "球队数超限"
        home, away = self.clubs[game.home], self.clubs[game.away]
        if zone.format == "split":
            if home.group != away.group:
                return "分段以后跨区"
            pair = tuple(sorted((game.home, game.away)))
            self.pairs[pair] += 1
            cap = zone.after // (zone.teams - 1)
            if self.split:
                cap += zone.group_rounds[home.group] // (zone.groups[home.group] - 1)
            if self.pairs[pair] > cap:
                return "两队交手超限"
        for club in (home, away):
            limit = zone.after if zone.after and not self.split else zone.games(club)
            if club.played >= limit:
                return "球队场数超限"
        home_draw = away_draw = 1
        if zone.shootout_points and game.scored == game.conceded:
            h, a = game.home_penalties, game.away_penalties
            if h is None or a is None or h == a:
                return "平局没有点球胜负"
            won, lost = zone.shootout_points
            home_draw, away_draw = (won, lost) if h > a else (lost, won)
        self.clubs[home.team] = home.add(game.scored, game.conceded, home_draw)
        self.clubs[away.team] = away.add(game.conceded, game.scored, away_draw)
        # With every pair capped and all clubs at 'after', every pair is at its cap.
        if (
            zone.after
            and not self.split
            and len(self.clubs) == zone.teams
            and all(c.played == zone.after for c in self.clubs.values())
        ):
            return self._split_groups()
        return None

    def extend(self, games):
        for game in sorted(games, key=lambda g: g.order):
            if self.error:
                break
            self.last = game.order
            if reason := self._add(game):
                self.error = (game.match_id, reason)
        if self.error or len(self.clubs) != self.zone.teams:
            return None
        return _ranked(self.clubs)


class _PlayoffTargets:
    """Check the target fixture before its own result is available."""

    def __init__(self, rules, rows):
        self.rules = {rule.match_id: rule for rule in rules}
        self.by_id = {}
        self.names = defaultdict(dict)
        for stamp, mid, row in rows:
            if mid in self.rules:
                self.by_id[mid] = stamp, (row["home_id"], row["away_id"], utc(row["kickoff_utc"]))
            for side in ("home", "away"):
                seen = self.names[row.get(side)]
                team = row[side + "_id"]
                seen[team] = min(stamp, seen.get(team, stamp))

    def excludes(self, row, at):
        target = row["home_id"], row["away_id"], utc(row["kickoff_utc"])
        if row.get("match_id") in self.rules:
            return True
        # A duplicate of the target shares its pregame identity. Other fixtures
        # can supply names or override a fallback only once visible at this cutoff.
        aliases = {
            mid: key for mid, (stamp, key) in self.by_id.items() if key == target or stamp < at
        }
        if target in aliases.values():
            return True
        for rule in self.rules.values():
            if rule.kickoff_utc != target[2]:
                continue
            owners = {}
            for name in (rule.home, rule.away):
                owners[name] = {
                    team for team, stamp in self.names.get(name, {}).items() if stamp < at
                }
            for side in ("home", "away"):
                if row.get(side) in owners:
                    owners[row[side]].add(row[side + "_id"])
            if _fixture_key(rule, aliases, _unique(owners)) == target:
                return True
        return False


class LeagueTables:
    """Snapshots are indexed by both the announcement and the result clock."""

    def __init__(self, known_results, zones, rounds=None):
        self.zones = zones
        self.rounds = rounds or {}
        series = defaultdict(list)
        for row in known_results:
            league = row["league"]
            kickoff = utc(row["kickoff_utc"])
            key = league, season_for(kickoff, league)
            if key not in zones or row.get("available_utc") is None:
                continue
            if not zones[key].accepts(self._round(row)):
                continue
            available = utc(row["available_utc"])
            # Use the same event for the incremental table and the from-scratch census.
            if (
                zones[key].shootout_points
                and row["home_goals"] == row["away_goals"]
                and row.get("penalties_available_utc") is not None
            ):
                available = max(available, utc(row["penalties_available_utc"]))
            series[key].append((max(available, kickoff), row["match_id"], row))
        self._playoffs = {}
        for key, zone in zones.items():
            rules = [a for a in zone.adjustments if a.kind == "playoff"]
            if rules:
                self._playoffs[key] = _PlayoffTargets(rules, series.get(key, ()))
        self._checkpoints = {
            key: self._build_checkpoints(rows, zones[key]) for key, rows in series.items()
        }

    def _round(self, row):
        return row.get("round_name") or self.rounds.get(row["match_id"])

    @staticmethod
    def _build_checkpoints(rows, zone):
        stamps, states = [], []
        games, aliases = {}, {}
        changes = [a for a in zone.adjustments if a.effective_utc is None]
        table = _Table(zone)
        # At equality an official ruling is effective, but a result is not yet known.
        events = [((stamp, 1), mid, row) for stamp, mid, row in rows]
        events.extend(
            ((a.effective_utc, 0), "", a) for a in zone.adjustments if a.effective_utc is not None
        )
        events.sort(key=lambda event: event[:2])
        for clock, items in groupby(events, key=lambda event: event[0]):
            added = []
            for _, mid, item in items:
                if clock[1] == 0:
                    changes.append(item)
                    continue
                game = _Game.from_row(item)
                aliases[mid] = game.identity
                if game.identity not in games:
                    games[game.identity] = game
                    added.append(game)
            # Only append if this is exactly the next kickoff-ordered prefix. A late
            # result can repair an invalid split. Rulings may change membership too.
            if changes:
                adjusted, points = _adjust(games, changes, aliases)
                table = _Table(zone, points)
                added = adjusted.values()
            elif table.last and any(game.order < table.last for game in added):
                table = _Table(zone)
                added = games.values()
            stamps.append(clock)
            states.append(table.extend(added))
        return stamps, states

    def context(self, row, side, cutoff):
        league = row["league"]
        key = league, season_for(row["kickoff_utc"], league)
        if key not in self._checkpoints or not self.zones[key].accepts(self._round(row)):
            return None
        stamps, states = self._checkpoints[key]
        at = min(utc(cutoff), utc(row["kickoff_utc"]))
        if key in self._playoffs and self._playoffs[key].excludes(row, at):
            return None
        index = bisect_left(stamps, (at, 1)) - 1
        if index < 0 or not (table := states[index]):
            return None
        zone = self.zones[key]
        clubs = {club.team: club for club in table}
        for team in (row["home_id"], row["away_id"]):
            if team not in clubs or clubs[team].played >= zone.games(clubs[team]):
                return None
        return _controls(clubs[row[f"{side}_id"]], table, zone)
