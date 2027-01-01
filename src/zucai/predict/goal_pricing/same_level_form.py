"""Point-in-time score form for the offline T157 candidates."""

import hashlib
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from functools import cache, lru_cache
from itertools import accumulate

import pandas as pd

from zucai.identity_categories import load_categories
from zucai.league_registry import load_registry
from zucai.national_team_scope import classified_senior_leagues
from zucai.predict.base import utc
from zucai.predict.seasons import season_bounds, season_for

WINDOWS = (6, 10, 15, 20)
_DAY_NS = 86_400_000_000_000
_DOMESTIC = {"欧洲联赛及升降级", "欧洲以外联赛及升降级"}
# Reviewed import routes whose own competition lacks a separate master-table row.
_DOMESTIC_EXTRA = frozenset({"丹超", "中超", "德丙", "葡甲", "瑞典超甲", "挪甲", "韩职K2"})
_UEFA = frozenset({"欧冠", "欧罗巴", "欧协联", "欧洲超级杯"})
_DIVISIONS = (
    frozenset({"英超", "英冠", "英甲"}),
    frozenset({"德甲", "德乙", "德丙"}),
    frozenset({"法甲", "法乙"}),
    frozenset({"荷甲", "荷乙"}),
    frozenset({"葡超", "葡甲"}),
    frozenset({"瑞超", "瑞典超甲"}),
    frozenset({"挪超", "挪甲"}),
    frozenset({"韩职", "韩职K2"}),
    frozenset({"日职", "日乙"}),
)
_TIER_PEERS = {league: divisions - {league} for divisions in _DIVISIONS for league in divisions}


@cache
def _competition_kinds():
    registry = load_registry()
    kinds = dict.fromkeys(classified_senior_leagues(), "national")
    kinds.update(dict.fromkeys(_DOMESTIC_EXTRA, "league"))
    for competition in registry["competitions"]:
        league = competition["project_name"]
        category = competition["master_fields"]["赛事类型"]
        if category in _DOMESTIC and "升降级附加赛" not in league:
            kinds[league] = "league"
        elif category == "国家队":
            kinds[league] = "national"
        elif category == "国内杯赛及超级杯":
            kinds[league] = "cup"
        elif league in _UEFA:
            kinds[league] = "uefa"
        if league not in kinds:
            continue
        for mapping in competition["mappings"]:
            if mapping["status"] != "verified":
                continue
            entry = registry["providers"][mapping["provider"]][mapping["code"]]
            if entry["status"] == "verified":
                kinds.setdefault(entry["config"]["league"], kinds[league])
    # Classification alone cannot approve team bindings. ClubIndex still requires approval.
    categories = load_categories(registry)
    for code, entry in registry["providers"]["apif"].items():
        if not entry.get("history_only") or entry["status"] != "verified":
            continue
        config = entry["config"]
        # Cups between countries stay with "other", like the ones the master table lists.
        if (
            categories.get(code, {}).get("category") == "club/men/senior/first"
            and config["api_type"] in {"League", "Cup"}
            and config.get("api_country") != "World"
        ):
            kinds.setdefault(config["league"], config["api_type"].lower())
    return kinds


def competition_kind(league):
    """Keep unknown, youth, women's and separate playoff competitions out of league form."""
    return _competition_kinds().get(league, "other")


@cache
def _registered_national_leagues():
    rows = load_categories(load_registry()).values()
    return frozenset(row["league"] for row in rows if row["category"].startswith("national/"))


def between_national_sides(league):
    """Senior, youth and women's sides alike. competition_kind only knows the senior men's."""
    return competition_kind(league) == "national" or league in _registered_national_leagues()


@lru_cache(maxsize=32768)
def _season_window(day, league):
    current = season_for(pd.Timestamp(day * _DAY_NS, unit="ns", tz="UTC"), league)
    season_start, _ = season_bounds(current, league)
    previous = season_for(season_start - pd.Timedelta(nanoseconds=1), league)
    previous_start, _ = season_bounds(previous, league)
    return current, season_start.value, previous_start.value


@dataclass(frozen=True, slots=True)
class _Game:
    match_id: str
    league: str
    season: str
    kickoff: int
    known: int
    home: int
    away: int
    scored_home: int
    scored_away: int
    neutral: bool
    away_ground: bool = False

    @property
    def host(self):
        return self.away if self.away_ground else self.home

    def side(self, team):
        if team == self.home:
            return self.away, self.scored_home, self.scored_away
        return self.home, self.scored_away, self.scored_home


class _Appearances:
    def __init__(self, records):
        self.games = records
        self.times = [game.kickoff for game in records]

    def recent(self, cutoff, lower=None, upper=None, limit=WINDOWS[-1]):
        end = bisect_left(self.times, min(cutoff, upper) if upper is not None else cutoff)
        start = 0 if lower is None else bisect_left(self.times, lower, hi=end)
        result = []
        for index in range(end - 1, start - 1, -1):
            game = self.games[index]
            if game.known < cutoff:
                result.append(game)
                if len(result) == limit:
                    break
        return result


class _VenueMeans:
    def __init__(self, games):
        games = sorted(games, key=lambda game: game.known)
        self.times = [game.known for game in games]
        scored = [game.side(game.host)[1:] for game in games]
        self.home = list(accumulate(goals for goals, _ in scored))
        self.away = list(accumulate(goals for _, goals in scored))

    def as_of(self, cutoff):
        count = bisect_left(self.times, cutoff)
        if not count:
            return 0.0, 0.0
        return self.home[count - 1] / count, self.away[count - 1] / count


def _ratio(goals, baseline, count, shrink):
    # With no league goals to divide by, the data carry no evidence of a relative effect.
    return (count * goals / baseline + shrink) / (count + shrink) if baseline else 1.0


class FormHistory:
    """Index verified score rows without taking any current or future match labels."""

    def __init__(self, rows):
        games = []
        seen = set()
        for row in rows:
            league = row["league"]
            if competition_kind(league) not in {"league", "national"}:
                continue
            match_id = row["match_id"]
            available = row.get("available_utc")
            if pd.isna(available):
                continue
            kickoff, known = utc(row["kickoff_utc"]).value, utc(available).value
            if kickoff >= known:
                continue
            if match_id in seen:
                raise ValueError(f"同级别近况收到重复比赛 {match_id}")
            seen.add(match_id)
            season, _, _ = _season_window(kickoff // _DAY_NS, league)
            games.append(
                _Game(
                    match_id,
                    league,
                    season,
                    kickoff,
                    known,
                    row["home_id"],
                    row["away_id"],
                    int(row["home_goals"]),
                    int(row["away_goals"]),
                    bool(row.get("neutral_venue", False)),
                    bool(row.get("away_ground", False)),
                )
            )

        self._games = sorted(games, key=lambda game: (game.kickoff, game.match_id))
        team_leagues, domestic, national, seasons = (defaultdict(list) for _ in range(4))
        for game in self._games:
            seasons[game.league, game.season].append(game)
            for team in (game.home, game.away):
                if competition_kind(game.league) == "national":
                    national[team].append(game)
                else:
                    domestic[team].append(game)
                    team_leagues[team, game.league].append(game)
        self._team_leagues = {key: _Appearances(item) for key, item in team_leagues.items()}
        self._domestic = {key: _Appearances(item) for key, item in domestic.items()}
        self._national = {key: _Appearances(item) for key, item in national.items()}
        self._venue = {key: _VenueMeans(item) for key, item in seasons.items()}
        self._prefix = None
        self._opponent = lru_cache(maxsize=131072)(self._opponent_raw)
        self._means = lru_cache(maxsize=65536)(self._venue_as_of)

    def _prefix_identity(self, game):
        return game

    def prefix_key(self, cutoff):
        """Allow cross-fold reuse only when all pre-cutoff inputs are exactly the same."""
        if self._prefix is None:
            eligible = sorted(self._games, key=lambda game: (game.known, game.match_id))
            digest = hashlib.sha256()
            times, stamps = [], [digest.digest()]
            for game in eligible:
                digest.update(repr(self._prefix_identity(game)).encode("utf-8"))
                digest.update(b"\n")
                times.append(game.known)
                stamps.append(digest.digest())
            self._prefix = (times, stamps)
        times, stamps = self._prefix
        return stamps[bisect_left(times, utc(cutoff).value)]

    def _venue_as_of(self, league, season, cutoff):
        return self._venue[league, season].as_of(cutoff)

    def _window(self, team, league, national, kickoff, cutoff):
        if national:
            appearances = self._national.get(team)
            return appearances.recent(cutoff) if appearances is not None else []
        appearances = self._team_leagues.get((team, league))
        if appearances is None:
            return []
        _, _, previous = _season_window(kickoff // _DAY_NS, league)
        return appearances.recent(cutoff, lower=previous)

    def _domestic_level(self, team, kickoff, cutoff):
        appearances = self._domestic.get(team)
        if appearances is None:
            return None
        latest = appearances.recent(cutoff, limit=1)
        if not latest:
            return None
        game = latest[0]
        # A recent game in an observed current or previous campaign supplies the
        # club's last verified level. No fixture after cutoff can establish it.
        _, _, previous = _season_window(kickoff // _DAY_NS, game.league)
        return game.league if game.kickoff >= previous else None

    def domestic_league(self, row, side, cutoff):
        """Return the exact domestic league visible before a fixture, if established."""
        kind = competition_kind(row["league"])
        if kind == "league":
            return row["league"]
        if kind == "national":
            return None
        kickoff = utc(row["kickoff_utc"]).value
        return self._domestic_level(row[f"{side}_id"], kickoff, min(utc(cutoff).value, kickoff))

    def _new_level(self, team, league, games, kickoff, cutoff):
        if league not in _TIER_PEERS or len(games) >= WINDOWS[-1]:
            return False
        _, current, previous = _season_window(kickoff // _DAY_NS, league)
        # No evidence of prior-season participation is not proof of promotion.
        if any(game.kickoff < current for game in games):
            return False
        return any(
            series.recent(cutoff, lower=previous, upper=current, limit=1)
            for other in _TIER_PEERS[league]
            if (series := self._team_leagues.get((team, other))) is not None
        )

    def _exposure(self, team, game, cutoff):
        home, away = self._means(game.league, game.season, cutoff)
        if game.neutral:
            return ((home + away) / 2,) * 2
        return (home, away) if team == game.host else (away, home)

    def _opponent_raw(self, team, league, national, kickoff, shrink):
        games = self._window(team, league, national, kickoff, kickoff)
        return self._ratios(team, games, national, kickoff, shrink, adjusted=False)

    def _ratios(self, team, games, national, cutoff, shrink, *, adjusted):
        # Goals relative to the sum of matching venue expectations, followed by
        # shrinkage equivalent to adding k matches with neutral ratio 1.
        observed = []
        for game in games:
            opponent, goals, conceded = game.side(team)
            adjustment = (
                self._opponent(opponent, game.league, national, game.kickoff, shrink)
                if adjusted
                else None
            )
            observed.append((goals, conceded, self._exposure(team, game, cutoff), adjustment))
        # Each cutoff sees its own league average. An adjusted numerator uses
        # the opponent's same-sized raw window as known before the scored match.
        result = {}
        if adjusted:
            for size in WINDOWS:
                subset = observed[:size]
                count = len(subset)
                scored, against, venue_scored, venue_against = 0.0, 0.0, 0.0, 0.0
                for goals, conceded, (expected, expected_conceded), adjustment in subset:
                    attack, defense = adjustment[size]
                    scored += goals / defense
                    against += conceded / attack
                    venue_scored += expected
                    venue_against += expected_conceded
                result[size] = (
                    _ratio(scored, venue_scored, count, shrink),
                    _ratio(against, venue_against, count, shrink),
                )
            return result
        scored, against, venue_scored, venue_against = 0.0, 0.0, 0.0, 0.0
        previous = 0
        for size in WINDOWS:
            count = min(size, len(observed))
            for goals, conceded, (expected, expected_conceded), _ in observed[previous:count]:
                scored += goals
                against += conceded
                venue_scored += expected
                venue_against += expected_conceded
            result[size] = (
                _ratio(scored, venue_scored, count, shrink),
                _ratio(against, venue_against, count, shrink),
            )
            previous = count
        return result

    def _side(self, row, side, kind, kickoff, cutoff, shrink, adjusted, include_match_ids):
        team = row[f"{side}_id"]
        league = (
            row["league"]
            if kind in {"league", "national"}
            else self._domestic_level(team, kickoff, cutoff)
        )
        national = kind == "national"
        games = self._window(team, league, national, kickoff, cutoff) if league else []
        new_level = not national and self._new_level(team, league, games, kickoff, cutoff)
        ratios = self._ratios(team, games, national, cutoff, shrink, adjusted=adjusted)
        windows = {
            size: {
                "count": min(len(games), size),
                "attack_ratio": ratios[size][0],
                "defense_ratio": ratios[size][1],
            }
            for size in WINDOWS
        }
        if include_match_ids:
            ids = [game.match_id for game in games]
            for size, result in windows.items():
                result["match_ids"] = ids[:size]
        return {
            "league": league,
            "reference_only": not games,
            "new_level": new_level,
            "windows": windows,
        }

    def features(self, row, cutoff, *, shrink=6, opponent_adjusted=False, include_match_ids=True):
        if shrink not in (3, 6, 10):
            raise ValueError("同级别近况收缩常数须为 3、6 或 10")
        kickoff = utc(row["kickoff_utc"]).value
        at = min(utc(cutoff).value, kickoff)
        kind = competition_kind(row["league"])
        home = self._side(
            row, "home", kind, kickoff, at, shrink, opponent_adjusted, include_match_ids
        )
        away = self._side(
            row, "away", kind, kickoff, at, shrink, opponent_adjusted, include_match_ids
        )
        return {
            "kind": kind,
            "promoted_or_relegated": home["new_level"] or away["new_level"],
            "home": home,
            "away": away,
        }
