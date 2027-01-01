"""Offline cup evidence for identity decisions. Never extend the model's round table."""

import csv
import json
import re
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime
from functools import cached_property
from pathlib import Path

from zucai.predict.goal_pricing.known_schedule import (
    _PHASE_ROUND,
    _SECTION_GROUP,
    _round_order,
    fdorg_round,
)
from zucai.sources.apif_stats import instant
from zucai.sources.fd_ingest import WINDOW

UNKNOWN_ROUND = "轮次不知道"
ELIMINATED = "淘汰了又出现"

# T237-1 supplement 1. A rank alone cannot distinguish a group match from a knockout.
_NUMBERED = {
    "亚冠精英": (
        r"(?:league phase (?:west|east)|ranking of second-placed teams) - (\d+)",
        50,
        True,
    ),
    "日联赛杯": (r"1st round - (\d+)", 30, True),
    "亚冠乙": (r"qualification round - (\d+)", 0, True),
    "解放者杯": (r"qualification round (\d+)", 0, False),
    "南美杯": (r"qualification round (\d+)", 0, False),
    "非洲冠军联赛": (r"regular season - (\d+)", 50, True),
    "非洲联合会杯": (r"caf confederation cup - (\d+)", 50, True),
    "大洋洲冠军联赛": (r"ofc champions league - (\d+)", 50, True),
}
_KNOCKOUT = {
    "大洋洲冠军联赛": {"preliminary": 0},
    "阿联酋卡塔尔超级杯": {"qatar - final": 206},
    "中美洲俱乐部杯": {"play-in round": 100},
    "英锦标赛": {
        "sectional quarter-finals": 90,
        "sectional semi-finals": 91,
        "sectional finals": 92,
    },
    "亚冠乙": {
        "zonal semi-finals": 90,
        "zonal finals": 91,
        "inter-zonal semi-finals": 92,
        "inter-zonal finals": 93,
    },
}


# Some pages name the stage alone. The third-place match is played by the two beaten semi-finalists.
_GROUPS = frozenset({"group stage", "leaders group", "challengers group"})
_THIRD_PLACE = frozenset(
    {"3rd place final", "3rd place", "third place", "match for 3rd place", "third runner"}
)


def cup_stage(league, label):
    rank = _round_order(label)
    name = label.strip().lower() if label else ""
    if rank is not None:
        return rank, bool(_PHASE_ROUND.fullmatch(name) or _SECTION_GROUP.fullmatch(name))
    if league in _NUMBERED:
        pattern, base, group = _NUMBERED[league]
        if found := re.fullmatch(pattern, name):
            return base + int(found[1]), group
    if name in _GROUPS:
        return 50, True
    if name in _THIRD_PLACE:
        return 205, False
    return _KNOCKOUT.get(league, {}).get(name), False


def _held_rounds(db):
    """Read only archived observations for fixtures held against a JC candidate."""
    path = next((p for _, schema, p in db.execute("PRAGMA database_list") if schema == "main"), "")
    if not path:
        return {}
    root = Path(path).parent / "state/audit"
    held = root / "apif_held_unbound.csv"
    rounds = root / "apif_round_sources.csv"
    if (
        root.is_symlink()
        or root.parent.is_symlink()
        or any(f.is_symlink() or not f.is_file() for f in (held, rounds))
    ):
        return {}
    candidates, labels = defaultdict(set), defaultdict(set)
    try:
        with held.open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f, strict=True):
                for mid in json.loads(row["candidates"] or "[]"):
                    for side in ("home_provider_id", "away_provider_id"):
                        candidates[row["league"], mid, row[side]].add(row["provider_match_id"])
        wanted = {key for keys in candidates.values() for key in keys}
        if not wanted:
            return {}
        with rounds.open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f, strict=True):
                for key, label in json.loads(row["observations"] or "[]"):
                    if str(key) in wanted and isinstance(label, str) and label.strip():
                        labels[str(key)].add(label)
    except (csv.Error, KeyError, TypeError, ValueError, OSError):
        # An unreadable receipt is never evidence for an automatic merge.
        return {}
    unique = {}
    for group, ids in candidates.items():
        if not all(labels[key] for key in ids):
            continue
        names = {label for key in ids for label in labels[key]}
        if len(names) == 1:
            unique[group] = names.pop()
    return unique


@dataclass(frozen=True)
class _Game:
    match_id: str
    kickoff: datetime
    rank: int
    group: bool
    opponent: frozenset[str] | int | str
    margin: int | None
    penalties: int | None


def _once(games, same):
    """Two sources may each store one match. Count it once, with the score either row has."""
    kept = []
    for game in games:
        for i, other in enumerate(kept):
            if abs(game.kickoff - other.kickoff) <= WINDOW or game.match_id in same(other.match_id):
                kept[i] = replace(
                    other,
                    margin=game.margin if other.margin is None else other.margin,
                    penalties=game.penalties if other.penalties is None else other.penalties,
                )
                break
        else:
            kept.append(game)
    return kept


def _lost(legs):
    if len({g.opponent for g in legs}) != 1 or any(g.margin is None for g in legs):
        return False
    margin = sum(g.margin for g in legs)
    if margin:
        return margin < 0
    return (legs[-1].penalties or 0) < 0


def _reappearance(games):
    rounds = defaultdict(list)
    for game in games:
        if not game.group:
            rounds[game.rank].append(game)
    for rank, legs in rounds.items():
        if _lost(legs):
            last = legs[-1]
            for other in games:
                if other.rank > rank and other.kickoff > last.kickoff:
                    return [g.match_id for g in legs] + [other.match_id]
    return []


class CupEvidence:
    """Per snapshot. Read competition metadata lazily, once for all of its teams."""

    def __init__(self, db, provider, excluded, incoming, owners, temporary):
        self.db = db
        self.provider = provider
        self.excluded = excluded
        self.incoming = incoming
        self.ids = defaultdict(set)
        for key, teams in owners.items():
            for team in teams:
                self.ids[team].add(key)
        for key, team in temporary.items():
            self.ids[team].add(key)
        self.competitions = {}

    @cached_property
    def held(self):
        return _held_rounds(self.db)

    @cached_property
    def tables(self):
        return {
            name for (name,) in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }

    def _load(self, league):
        stages, spans, links = {}, {}, defaultdict(set)
        if "match_rounds" in self.tables:
            columns = {r[1] for r in self.db.execute("PRAGMA table_info(match_rounds)")}
            season = "r.season" if "season" in columns else "NULL"
            for mid, provider, label, matchday, year, kickoff, status in self.db.execute(
                f"SELECT m.match_id,r.provider,r.round_label,r.matchday,{season},"
                "m.kickoff_utc,m.status "
                "FROM matches m JOIN match_rounds r USING(match_id) WHERE m.league=?",
                (league,),
            ):
                if mid in self.excluded or status == "cancelled":
                    continue
                if label and provider == "fdorg":
                    label = fdorg_round(label, matchday)
                if label and (provider == "apif" or mid not in stages):
                    stages[mid] = (label, year)
                if year is not None:
                    day = kickoff[:10]
                    start, end = spans.get(year, (day, day))
                    spans[year] = (min(start, day), max(end, day))
        if "result_source_links" in self.tables:
            for key, target in self.db.execute(
                "SELECT provider_match_id,counterpart_id FROM result_source_links WHERE league=?",
                (league,),
            ):
                links[target].add(key)
                links[key].add(target)
        for game in self.incoming:
            if (
                game.league == league
                and game.round_label
                and game.match_id not in self.excluded
                and game.status != "cancelled"
            ):
                stages[game.match_id] = (game.round_label, game.season)
        return stages, spans, links

    def _scores(self, matches):
        scores, shootouts = {}, defaultdict(set)
        ids = list(matches)
        for i in range(0, len(ids), 400):
            batch = ids[i : i + 400]
            where = " WHERE match_id IN (" + ",".join("?" for _ in batch) + ")"
            if "results" in self.tables:
                for mid, h, a in self.db.execute(
                    "SELECT match_id,home_goals,away_goals FROM results" + where, batch
                ):
                    scores[mid] = (h, a)
            if "match_shootouts" in self.tables:
                for mid, h, a in self.db.execute(
                    "SELECT match_id,home_penalties,away_penalties FROM match_shootouts" + where,
                    batch,
                ):
                    shootouts[mid].add((h, a))
        return scores, {
            key: next(iter(pairs)) for key, pairs in shootouts.items() if len(pairs) == 1
        }

    def _opponents(self, game, team):
        other = game.away if game.home in team else game.home
        if isinstance(other, str):  # Provider ID on this page
            return frozenset([other])
        return frozenset(self.ids.get(other, ()))

    def _linked(self, g, games, links):
        linked = links.get(g.match_id, set()) | {g.counterpart}
        return linked | {f.match_id for f in games if f.counterpart == g.match_id}

    def _stage(self, g, pid, team, games, stages, links):
        if g.match_id in stages:
            return stages[g.match_id]
        linked = self._linked(g, games, links)
        direct = {stages[key] for key in linked if key in stages}
        if direct:
            return next(iter(direct)) if len(direct) == 1 else (None, None)
        if g.source == self.provider:
            return None, None
        opponent = self._opponents(g, team)
        # The same opponent can still be split across two different team rows.
        same = {
            stages[f.match_id]
            for f in games
            if f.source == self.provider
            and f.match_id in stages
            and abs(instant(f.kickoff) - instant(g.kickoff)) <= WINDOW
            and opponent & self._opponents(f, team)
        }
        if same:
            return next(iter(same)) if len(same) == 1 else (None, None)
        if self.provider != "apif":  # Only this provider's held rows are recorded.
            return None, None
        return self.held.get((g.league, g.match_id, pid)), None

    def check(self, league, pid, team, fixtures):
        # The current page supersedes a stored copy of the same match.
        matches = {g.match_id: g for g in fixtures if g.league == league}
        matches = {k: g for k, g in matches.items() if g.status != "cancelled"}
        if not matches:
            # Cancelled games cannot establish a new cross-competition binding.
            return UNKNOWN_ROUND, []
        if league not in self.competitions:
            self.competitions[league] = self._load(league)
        stages, spans, links = self.competitions[league]
        scores, pens = self._scores(matches)
        editions = defaultdict(list)
        for g in sorted(matches.values(), key=lambda f: (instant(f.kickoff), f.match_id)):
            label, year = self._stage(g, pid, team, matches.values(), stages, links)
            rank, group = cup_stage(league, label)
            if rank is None:
                return UNKNOWN_ROUND, [g.match_id]
            at = instant(g.kickoff)
            if year is None:
                years = [
                    s for s, (start, end) in spans.items() if start <= at.date().isoformat() <= end
                ]
                if len(years) != 1:
                    continue
                year = years[0]
            home = g.home in team
            sign = 1 if home else -1
            opponent = self._opponents(g, team) or (g.away if home else g.home)
            score = g.score or scores.get(g.match_id)
            shootout = g.penalties or pens.get(g.match_id)
            editions[year].append(
                _Game(
                    g.match_id,
                    at,
                    rank,
                    group,
                    opponent,
                    sign * (score[0] - score[1]) if score else None,
                    sign * (shootout[0] - shootout[1]) if shootout else None,
                )
            )

        def same(key):
            return self._linked(matches[key], matches.values(), links)

        for games in editions.values():
            if evidence := _reappearance(_once(games, same)):
                return ELIMINATED, evidence
        return None
