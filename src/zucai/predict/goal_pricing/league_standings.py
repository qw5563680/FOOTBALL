"""Point-in-time standings for the T157 offline experiment."""

import json
import re
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from zucai.predict.base import utc
from zucai.predict.seasons import season_bounds, season_for

ZONES_PATH = Path(__file__).resolve().parents[4] / "data/model/league_zones.json"
_FIELDS = {"teams", "rounds", "europe_slots", "relegation_slots", "regular_only", "evidence"}
_POSTSEASON = re.compile(
    r"play[\s-]?offs?|relegation|promotion|championship round|finals?|附加赛|升降级|决赛"
    r"|\bround\s+of\s+\d+\b|\bplay-in\b|\b\d+(?:st|nd|rd|th)\s+place\b",
    re.I,
)
_REGULAR = re.compile(
    r"(?:regular season|regular stage|league stage|matchday|round)\s*(?:-\s*)?(\d+)",
    re.I,
)


@dataclass(frozen=True, slots=True)
class LeagueZone:
    teams: int
    rounds: int
    europe_slots: int
    relegation_slots: int
    regular_only: bool
    evidence: tuple[str, ...]
    europe_ceiling: int | None = None


def read_league_zones(path=ZONES_PATH):
    path = Path(path)
    value = json.loads(path.read_bytes())
    if (
        not isinstance(value, dict)
        or set(value) != {"schema_version", "leagues"}
        or type(value["schema_version"]) is not int
        or value["schema_version"] != 1
        or not isinstance(value["leagues"], dict)
    ):
        raise ValueError("联赛积分配置版本或结构无效")
    zones = {}
    for league, seasons in value["leagues"].items():
        if not league.strip() or not isinstance(seasons, dict) or not seasons:
            raise ValueError(f"联赛积分配置 {league!r} 缺有效赛季")
        for season, entry in seasons.items():
            season_bounds(season, league)
            if not isinstance(entry, dict) or set(entry) - {"europe_ceiling"} != _FIELDS:
                raise ValueError(f"联赛积分配置 {league} {season} 字段缺失或多余")
            teams, rounds = entry["teams"], entry["rounds"]
            europe, relegation = entry["europe_slots"], entry["relegation_slots"]
            ceiling = entry.get("europe_ceiling", europe)
            evidence = entry["evidence"]
            if (
                any(type(n) is not int for n in (teams, rounds, europe, relegation, ceiling))
                or teams < 3
                or rounds != 2 * (teams - 1)
                or min(europe, relegation) < 0
                or not europe <= ceiling < teams - relegation
                or type(entry["regular_only"]) is not bool
                or not isinstance(evidence, list)
                or not evidence
                or any(
                    not isinstance(link, str) or not link.startswith("https://")
                    for link in evidence
                )
            ):
                raise ValueError(f"联赛积分配置 {league} {season} 赛制或出处无效")
            zones[league, season] = LeagueZone(
                teams, rounds, europe, relegation, entry["regular_only"], tuple(evidence), ceiling
            )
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

    def add(self, scored, conceded):
        points = 3 if scored > conceded else int(scored == conceded)
        return _Club(
            self.team,
            self.played + 1,
            self.points + points,
            self.scored + scored,
            self.conceded + conceded,
        )


def _ranked(table):
    return tuple(
        sorted(
            table.values(),
            key=lambda club: (-club.points, club.conceded - club.scored, -club.scored, club.team),
        )
    )


def _pressure(gap, remaining, progress):
    if gap is None:
        return None
    # At season end a nonzero separation is saturated rather than divided by zero.
    return progress * max(-1.0, min(1.0, gap / max(1, remaining * 3)))


def _controls(club, table, zone):
    index = table.index(club)
    remaining = zone.rounds - club.played
    progress = club.played / zone.rounds
    leader_gap = table[0].points - club.points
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
    cannot_win = best < table[0].points
    ceiling = zone.europe_slots if zone.europe_ceiling is None else zone.europe_ceiling
    cannot_reach_europe = ceiling == 0 or best < table[ceiling - 1].points
    # Require enough rivals to be mathematically unable to overtake even on points.
    # This avoids interpreting unresolved tiebreakers or combined fixtures as certainty.
    safe = (
        sum(other.points + 3 * (zone.rounds - other.played) < club.points for other in table)
        >= zone.relegation_slots
    )
    no_stakes = cannot_win and cannot_reach_europe and safe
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
        "leader_pressure": _pressure(leader_gap, remaining, progress),
        "europe_pressure": _pressure(europe_gap, remaining, progress),
        "relegation_pressure": _pressure(relegation_gap, remaining, progress),
        "no_stakes": progress * int(no_stakes),
    }


class LeagueTables:
    """Immutable per-season checkpoints, sorted by the two pregame result clocks."""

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
            if league_round(self._round(row), zones[key].rounds) is False:
                continue
            available = utc(row["available_utc"])
            if not (pd.isna(available) or pd.isna(kickoff)):
                series[key].append((max(available, kickoff), row["match_id"], row))
        self._checkpoints = {
            key: self._build_checkpoints(rows, zones[key]) for key, rows in series.items()
        }

    def _round(self, row):
        return row.get("round_name") or self.rounds.get(row["match_id"])

    @staticmethod
    def _build_checkpoints(rows, zone):
        stamps, states, clubs, pairs = [], [], {}, set()
        valid = True
        for stamp, _, row in sorted(rows, key=lambda entry: entry[:2]):
            home, away = row["home_id"], row["away_id"]
            scored, conceded = int(row["home_goals"]), int(row["away_goals"])
            identity = home, away, row["kickoff_utc"]
            if identity in pairs:
                # A verified fixture view can include the same oriented fixture from two feeds.
                continue
            pairs.add(identity)
            for team, goals_for, goals_against in (
                (home, scored, conceded),
                (away, conceded, scored),
            ):
                clubs[team] = clubs.get(team, _Club(team)).add(goals_for, goals_against)
                valid = valid and clubs[team].played <= zone.rounds
            valid = valid and len(clubs) <= zone.teams
            stamps.append(stamp)
            states.append(_ranked(clubs) if valid and len(clubs) == zone.teams else None)
        return stamps, states

    def context(self, row, side, cutoff):
        league = row["league"]
        key = league, season_for(row["kickoff_utc"], league)
        if (
            key not in self._checkpoints
            or league_round(self._round(row), self.zones[key].rounds) is False
        ):
            return None
        stamps, states = self._checkpoints[key]
        at = min(utc(cutoff), utc(row["kickoff_utc"]))
        index = bisect_left(stamps, at) - 1
        if index < 0 or not (table := states[index]):
            return None
        # An unlabelled playoff may involve a club from a different division.
        zone = self.zones[key]
        clubs = {club.team: club for club in table}
        for team in (row["home_id"], row["away_id"]):
            if team not in clubs or clubs[team].played >= zone.rounds:
                return None
        return _controls(clubs[row[f"{side}_id"]], table, zone)
