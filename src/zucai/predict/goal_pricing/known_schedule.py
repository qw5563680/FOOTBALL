"""Read only the parts of a fixture schedule that are usable in a T157 replay."""

import logging
import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, replace
from functools import cache
from itertools import groupby

import pandas as pd
from sqlalchemy import inspect, select

from zucai.league_registry import load_registry
from zucai.models import ApifFixtureIndex, MatchRound
from zucai.predict.base import utc
from zucai.predict.goal_pricing.league_standings import league_round
from zucai.predict.goal_pricing.learned_competitions import learn_only, without
from zucai.predict.seasons import season_for

_EIGHT_DAYS = pd.Timedelta(days=8)
_ONE_DAY = pd.Timedelta(days=1)
_UEFA = {"欧冠", "欧罗巴", "欧协联", "欧超杯", "欧洲超级杯"}
_DRAW_KINDS = {"uefa", "cup", "tournament"}
_PHASE_ROUND = re.compile(
    r"(?:group(?: stage)?(?: [A-Z])?|league (?:stage|phase))\s*-\s*(\d+)", re.I
)
_NUMBERED_ROUND = re.compile(r"(?:round\s*-?\s*(\d+)|(\d+)(?:st|nd|rd|th) round)", re.I)
_FINAL = 206
_KNOCKOUT = (
    (r"(?:knockout phase )?play[\s-]?offs?", 100),
    (r"round of 128", 200),
    (r"round of 64", 201),
    (r"round of 32|last 32", 202),
    (r"round of 16|last 16", 203),
    (r"quarter[\s-]?finals?", 204),
    (r"semi[\s-]?finals?", 205),
    (r"finals?", _FINAL),
)
_CALENDAR_CUPS = {"巴西杯", "日联赛杯", "日天皇杯", "日本天皇杯", "韩国杯", "挪威杯"}
# Japan moved its leagues and cups to an autumn start; the first such editions began in August.
_AUTUMN_CUPS = {"日联赛杯", "日天皇杯", "日本天皇杯"}
_AUTUMN_START = utc("2026-07-01T00:00Z")


def _cup_kind(entry):
    """Cups between countries are filed like the ones the master table already lists."""
    if entry.get("identity_national"):
        return "national"
    return "tournament" if entry["config"].get("api_country") == "World" else "cup"


@cache
def _competition_kinds():
    register = load_registry()
    kinds = {}
    for entry in register["competitions"]:
        fields = entry["master_fields"]
        category = fields["赛事类型"]
        league = entry["project_name"]
        if category == "国内杯赛及超级杯":
            kinds[league] = "cup"
        elif category == "跨国俱乐部赛事":
            kinds[league] = "tournament"
        elif (
            category in {"欧洲联赛及升降级", "欧洲以外联赛及升降级"}
            and not fields["分组"].startswith("4 ")
            and league != "日本J1百年构想联赛"
        ):
            kinds[league] = "league"
    for entry in register["providers"]["apif"].values():
        config = entry["config"]
        if config.get("api_type") == "League" and entry["status"] == "verified":
            kinds.setdefault(config["league"], "league")
        elif (
            entry.get("history_only")
            and entry["status"] == "verified"
            and config.get("api_type") == "Cup"
        ):
            kinds.setdefault(config["league"], _cup_kind(entry))
        elif entry["status"] == "verified" and config["league"] in {"丹超", "中超"}:
            kinds.setdefault(config["league"], "league")
    kinds.update({league: "uefa" for league in _UEFA})
    return kinds


@cache
def _verified_competitions():
    registry = load_registry()
    kinds = _competition_kinds().copy()
    aliases = defaultdict(set)
    for competition in registry["competitions"]:
        name = competition["project_name"]
        if competition["master_fields"]["赛事类型"] == "国家队":
            kinds.setdefault(name, "national")
        if name not in kinds:
            continue
        for mapping in competition["mappings"]:
            if mapping["status"] != "verified":
                continue
            entry = registry["providers"][mapping["provider"]][mapping["code"]]
            if entry["status"] == "verified":
                aliases[entry["config"]["league"]].add(name)
    names = {}
    for alias, choices in aliases.items():
        categories = {kinds[name] for name in choices}
        if len(categories) == 1:
            kinds.setdefault(alias, categories.pop())
        if len(choices) == 1:
            canonical = next(iter(choices))
            if kinds[canonical] in _DRAW_KINDS and kinds.get(alias) == kinds[canonical]:
                names[alias] = canonical
    return kinds, names


_STAGES = {
    "REGULAR_SEASON": "Regular Season",
    "LEAGUE_STAGE": "League Stage",
    "GROUP_STAGE": "Group Stage",
    "PLAYOFFS": "Knockout Round Play-offs",
    "LAST_64": "Round of 64",
    "LAST_32": "Round of 32",
    "LAST_16": "Round of 16",
    "QUARTER_FINALS": "Quarter-finals",
    "SEMI_FINALS": "Semi-finals",
    "THIRD_PLACE": "3rd Place Final",
    "FINAL": "Final",
}


def fdorg_round(stage, matchday):
    if stage in {"REGULAR_SEASON", "LEAGUE_STAGE", "GROUP_STAGE"} and matchday is not None:
        return f"{_STAGES[stage]} - {matchday}"
    if stage == "REGULAR_SEASON":
        return stage
    return _STAGES.get(stage, stage)


def read_schedule_rounds(session):
    """Index evidence has priority, followed by APIF and finally FDORG."""
    schema = inspect(session.connection())
    rounds = _index_rounds(session) if schema.has_table(ApifFixtureIndex.__tablename__) else {}
    if not schema.has_table(MatchRound.__tablename__):
        return rounds
    for key, provider, label, day in session.execute(
        select(
            MatchRound.match_id, MatchRound.provider, MatchRound.round_label, MatchRound.matchday
        ).order_by(MatchRound.match_id, MatchRound.provider)
    ):
        if not label:
            continue
        if provider == "fdorg":
            label = fdorg_round(label, day)
        if rounds.setdefault(key, label) != label:
            logging.getLogger(__name__).warning(
                "轮次不一致 %s %s %s，沿用 %s", key, provider, label, rounds[key]
            )
    return rounds


def _index_rounds(session):
    rounds = {}
    for match_id, document in session.execute(
        select(ApifFixtureIndex.match_id, ApifFixtureIndex.evidence)
    ):
        fixture = document.get("fixture") if isinstance(document, dict) else None
        league = fixture.get("league") if isinstance(fixture, dict) else None
        label = league.get("round") if isinstance(league, dict) else None
        if isinstance(label, str) and label.strip():
            rounds[match_id] = label.strip()
    return rounds


def _cup_season(kickoff, league):
    return str(kickoff.year) if league in _CALENDAR_CUPS else season_for(kickoff, league)


_ADDITIONAL_ROUNDS = {
    "extra preliminary round": -7,
    "preliminary round": -6,
    "1st preliminary round": -6,
    "2nd preliminary round": -5,
    "1st round qualifying": -4,
    "2nd round qualifying": -3,
    "3rd round qualifying": -2,
    "4th round qualifying": -1,
    "1st qualifying round": 11,
    "2nd qualifying round": 12,
    "3rd qualifying round": 13,
    "playoff round": 100,
    "knockout round play-offs": 99,
    "1/256-finals": 198,
    "1/128-finals": 199,
    "32nd finals": 201,
    "32th finals": 201,
    "16th finals": 202,
    "8th finals": 203,
}
_SECTION_GROUP = re.compile(r"(?:group )?(?:north|south)(?:ern)?\s*-\s*(\d+)")
_REPLAY = re.compile(r"\s+replays?$")


@cache
def _round_order(label):
    rank = _original_order(label)
    if rank is not None or not isinstance(label, str):
        return rank
    normalized = label.strip().lower()
    base = _REPLAY.sub("", normalized)
    if base in _ADDITIONAL_ROUNDS:
        return _ADDITIONAL_ROUNDS[base]
    if group := _SECTION_GROUP.fullmatch(base):
        return 50 + int(group.group(1))
    return _original_order(base) if base != normalized else None


def _original_order(label):
    normalized = label.strip().lower() if isinstance(label, str) else ""
    if phase := _PHASE_ROUND.fullmatch(normalized):
        return 50 + int(phase.group(1))
    if numbered := _NUMBERED_ROUND.fullmatch(normalized):
        return int(numbered.group(1) or numbered.group(2))
    return next((rank for pattern, rank in _KNOCKOUT if re.fullmatch(pattern, normalized)), None)


def _unfinished_group(fixture, latest_round):
    if latest_round is None or latest_round >= 100 or fixture.league not in _UEFA:
        return False
    phase = _PHASE_ROUND.fullmatch(fixture.round_name or "")
    if phase is None:
        return False
    old_group = fixture.round_name.lower().startswith("group")
    total = 6 if old_group or fixture.league == "欧协联" else 8
    return int(phase.group(1)) < total


@dataclass(frozen=True, slots=True)
class _Fixture:
    match_id: str
    kickoff: pd.Timestamp
    league: str
    home: int
    away: int
    round_name: str | None
    source: str | None = None
    cancelled: bool = False
    superseded: bool = False
    proof: str | None = None
    season: int | None = None
    checked: pd.Timestamp | None = None

    @property
    def sides(self):
        return self.home, self.away

    def key(self):
        return self.kickoff, self.match_id

    def called_off(self, at):
        """Postponed without a new date, or cancelled, on a page already read by then."""
        return self.cancelled and self.checked is not None and self.checked <= at


def _schedule_groups(fixtures, rounds, names):
    pairs = defaultdict(list)
    for row in fixtures:
        label = row.get("round_name") or rounds.get(row["match_id"])
        kickoff, checked = utc(row["kickoff_utc"]), row.get("result_checked_utc")
        f = _Fixture(
            row["match_id"],
            kickoff,
            row["league"],
            row["home_id"],
            row["away_id"],
            label,
            source=row.get("source"),
            cancelled=row.get("status") == "cancelled",
            season=row.get("season"),
            checked=None if checked is None else utc(checked),
        )
        pairs[(names.get(f.league, f.league), f.home, f.away)].append(f)
    canonical, aliases = [], {}
    for members in _games(pairs.values()):
        labels = {f.round_name for f in members if f.round_name}
        label = "conflicting archived rounds" if len(labels) > 1 else next(iter(labels), None)
        seasons = {f.season for f in members} - {None}
        checks = [f.checked for f in members]
        first = replace(
            members[0],
            round_name=label,
            cancelled=all(f.cancelled for f in members),
            season=seasons.pop() if len(seasons) == 1 else None,
            checked=None if None in checks else max(checks),
        )
        canonical.append(first)
        aliases.update({f.match_id: first.match_id for f in members})
    return sorted(canonical, key=_Fixture.key), aliases


def _same_game(game, copies):
    """Different kickoffs can describe one game only across sources and compatible rounds."""
    if copies[0].kickoff - game[0].kickoff > _ONE_DAY:
        return False
    rows = (*game, *copies)
    labels = {f.round_name for f in rows if f.round_name}
    return len(labels) <= 1 and len({f.source for f in rows}) == len(rows)


def _games(pairs):
    for rows in pairs:
        rows.sort(key=_Fixture.key)
        game = []
        # A source or round conflict must never split copies at the very same kickoff.
        for _, simultaneous in groupby(rows, key=lambda f: f.kickoff):
            copies = list(simultaneous)
            if game and not _same_game(game, copies):
                yield game
                game = []
            game.extend(copies)
        yield game


def _season_members(fixtures, zones):
    """Infer entrants from the canonical schedule, including cancellations, never scores."""
    counts = defaultdict(Counter)
    first = {}
    for fixture in fixtures:
        key = fixture.league, season_for(fixture.kickoff, fixture.league)
        zone = zones.get(key)
        if zone and zone.regular_only:
            for team in fixture.sides:
                counts[key][team] += 1
                first.setdefault((key, team), fixture.kickoff)
    members = {}
    for key, games in counts.items():
        n = zones[key].teams
        if len(games) >= n:
            ranked = sorted(games, key=lambda t: (-games[t], first[key, t], t))
            members[key] = frozenset(ranked[:n])
    return members


class MotivationSchedule:
    """Schedule identities only, intentionally ignoring results and prices.

    The status is read for one thing: a cancelled league entry that another one replaced.
    """

    def __init__(self, fixtures, zones, rounds=None, *, full_profile=False):
        self._zones = zones
        self._zone_leagues = {league for league, _ in zones}
        self._league_kinds, self._competition_names = (
            _verified_competitions() if full_profile else (_competition_kinds(), {})
        )
        self._calendar_cups = {self.competition(name) for name in _CALENDAR_CUPS}
        self._autumn_cups = {self.competition(name) for name in _AUTUMN_CUPS}
        self._stored_editions = full_profile
        self._unknown_kind = "unknown" if full_profile else "other"
        rows = fixtures.values() if isinstance(fixtures, Mapping) else fixtures
        if not full_profile:
            rows = without(rows, learn_only())
        canonical, self._aliases = _schedule_groups(rows, rounds or {}, self._competition_names)
        members = _season_members(canonical, zones)
        seen, paired = defaultdict(set), set()
        approved = []
        # Cancelled entries last: by then the games that count are all known.
        for fixture in sorted(canonical, key=lambda f: f.cancelled):
            if self.kind(fixture.league) == "league":
                league = fixture.league
                season = season_for(fixture.kickoff, league)
                zone = zones.get((league, season))
                club_keys = tuple((league, season, team) for team in fixture.sides)
                pairing = league, season, *fixture.sides
                if not fixture.cancelled:
                    paired.add(pairing)
                elif zone and (
                    any(len(seen[key]) >= zone.rounds for key in club_keys)
                    or (pairing in paired and zone.rounds == 2 * (zone.teams - 1))
                ):
                    approved.append(replace(fixture, superseded=True))
                    continue
                round_ok = league_round(fixture.round_name, zone.round_limit if zone else None)
                if round_ok is True:
                    fixture = replace(fixture, proof="regular_round")
                elif (
                    fixture.round_name is None
                    and zone
                    and zone.regular_only
                    and members.get((league, season), frozenset()).issuperset(fixture.sides)
                    and all(len(seen[key]) < (zone.after or zone.rounds) for key in club_keys)
                ):
                    fixture = replace(fixture, proof="fixed_round_robin")
                if fixture.proof is not None and not fixture.cancelled:
                    for key in club_keys:  # Two rows at one instant are one game.
                        seen[key].add(fixture.kickoff)
            approved.append(fixture)
        self._index(sorted(approved, key=_Fixture.key))

    def kind(self, league):
        if league in self._zone_leagues:
            return "league"
        return self._league_kinds.get(league, self._unknown_kind)

    def competition(self, league):
        return self._competition_names.get(league, league)

    def cup_season(self, kickoff, league):
        """The season a date falls in: a label, or its first year when editions are stored."""
        name = self.competition(league)
        calendar = name in self._calendar_cups
        if not self._stored_editions:
            return str(kickoff.year) if calendar else _cup_season(kickoff, name)
        if name in self._autumn_cups and kickoff >= _AUTUMN_START:
            calendar = False
        return kickoff.year - (not calendar and kickoff.month < 7)

    def cup_edition(self, fixture):
        """The provider's own season when it is stored, otherwise the one its date suggests."""
        if self._stored_editions and fixture.season is not None:
            return fixture.season
        return self.cup_season(fixture.kickoff, fixture.league)

    def competition_coverage(self, fixtures, *, direct_matches=()):
        counts = Counter(row["league"] for row in fixtures.values())
        rounds = self.rounds
        classified, unclassified = [], []
        for league, matches in sorted(counts.items()):
            kind = self.kind(league)
            if kind == "unknown":
                unclassified.append(dict(league=league, matches=matches))
            else:
                classified.append(dict(league=league, kind=kind, matches=matches))
        missing_rounds = sum(
            rounds.get(match_id) in (None, "conflicting archived rounds")
            for match_id in direct_matches
        )
        return dict(
            competitions=classified,
            unclassified=unclassified,
            direct_missing_rounds=missing_rounds,
        )

    def _index(self, fixtures):
        self._fixtures = fixtures
        self._by_id = {f.match_id: f for f in fixtures}
        teams, draws, cup_leagues = defaultdict(list), defaultdict(list), defaultdict(set)
        finals = defaultdict(list)
        for fixture in fixtures:
            league = self.competition(fixture.league)
            cup = self.kind(fixture.league) in _DRAW_KINDS
            for team in fixture.sides:
                teams[team].append(fixture)
                if cup:
                    draws[team, league].append(fixture)
                    cup_leagues[team].add(league)
            if self._stored_editions and cup and _round_order(fixture.round_name) == _FINAL:
                finals[league, self.cup_edition(fixture)].append(fixture.kickoff)
        self._teams = {key: ([f.kickoff for f in rows], rows) for key, rows in teams.items()}
        self._draws = {key: ([f.kickoff for f in rows], rows) for key, rows in draws.items()}
        self._cup_leagues = cup_leagues
        self._finals = {key: max(kickoffs) for key, kickoffs in finals.items()}

    def _row_fixture(self, match_id):
        return self._by_id.get(self._aliases.get(match_id, match_id))

    @property
    def rounds(self):
        return {
            alias: fixture.round_name
            for alias, key in self._aliases.items()
            if (fixture := self._by_id.get(key)) is not None and fixture.round_name is not None
        }

    def _first_of_cup(self, fixture, cutoff, team):
        stamps, rows = self._draws[team, self.competition(fixture.league)]
        index = bisect_left(stamps, cutoff)
        return index < len(rows) and rows[index].kickoff == fixture.kickoff

    def _proof(self, fixture, cutoff):
        kind = self.kind(fixture.league)
        if kind == "league":
            return fixture.proof
        if kind in _DRAW_KINDS and all(
            self._first_of_cup(fixture, cutoff, team) for team in fixture.sides
        ):
            return "no_intervening_same_competition"
        return None

    def clock(self, row, cutoff):
        """The cutoff, never later than the earliest kickoff stored for the row's own game."""
        at = min(utc(cutoff), utc(row["kickoff_utc"]))
        own = self._row_fixture(row["match_id"])
        return min(at, own.kickoff) if own else at

    def next_match(self, row, side, cutoff, *, domestic_league=None):
        kickoff = utc(row["kickoff_utc"])
        at = self.clock(row, cutoff)
        stamps, fixtures = self._teams.get(row[f"{side}_id"], ((), ()))
        lower, upper = bisect_right(stamps, kickoff), bisect_right(stamps, kickoff + _EIGHT_DAYS)
        home_league = domestic_league or row["league"]
        earliest = None
        for fixture in fixtures[lower:upper]:
            if earliest is not None and fixture.kickoff > earliest.kickoff:
                break
            # Even a frozen daily schedule cannot reinstate either of them.
            if fixture.superseded or fixture.called_off(at):
                continue
            if proof := self._proof(fixture, at):
                if earliest is not None:
                    if self.competition(earliest.league) == self.competition(fixture.league):
                        continue  # One game stored twice, once with an unnamed opponent.
                    return None  # Ambiguous simultaneously scheduled matches.
                earliest = fixture
                kind = self.kind(fixture.league)
                if kind == "tournament" or (kind == "league" and fixture.league != home_league):
                    kind = "other"
                result = {
                    "days": (fixture.kickoff - kickoff).total_seconds() / 86400,
                    "kind": kind,
                    "match_id": fixture.match_id,
                    "kickoff_utc": fixture.kickoff.isoformat(),
                    "league": fixture.league,
                    "proof": proof,
                }
        return result if earliest is not None else None

    def cup_over(self, league, edition, at):
        """Nobody is left in an edition whose final has kicked off."""
        final = self._finals.get((league, edition))
        return final is not None and final < at

    def next_draw(self, team, league, cutoff):
        stamps, rows = self._draws.get((team, league), ((), ()))
        index = bisect_left(stamps, cutoff)
        return rows[index] if index < len(rows) else None

    def known_future(self, team, league, edition, cutoff):
        first = self.next_draw(team, league, cutoff)
        if first and self.cup_edition(first) == edition and self._proof(first, cutoff):
            return first
        return None

    def truncated(self, cutoff):
        """Remove unproven future fixtures before the independent cutoff replay."""
        cutoff = utc(cutoff)
        cropped = object.__new__(MotivationSchedule)
        cropped._zones, cropped._league_kinds, cropped._aliases = (
            self._zones,
            self._league_kinds,
            self._aliases,
        )
        cropped._zone_leagues = self._zone_leagues
        cropped._unknown_kind = self._unknown_kind
        cropped._competition_names = self._competition_names
        cropped._calendar_cups = self._calendar_cups
        cropped._autumn_cups = self._autumn_cups
        cropped._stored_editions = self._stored_editions
        cropped._index([f for f in self._fixtures if f.kickoff < cutoff or self._proof(f, cutoff)])
        return cropped

    def cup_status(self, row, side, cutoff, known_results):
        return CupResultHistory(known_results, self).context(row, side, cutoff)


class CupResultHistory:
    """Keep timed competition progress and distinguish active, exited and uncertain."""

    def __init__(self, known_results, schedule):
        self.schedule = schedule
        events, teams = defaultdict(list), defaultdict(set)
        self._editions = defaultdict(dict)  # When each edition was first seen in a season.
        for row in known_results:
            league = schedule.competition(row["league"])
            if schedule.kind(league) not in {"uefa", "cup"} or row.get("available_utc") is None:
                continue
            kickoff, available = utc(row["kickoff_utc"]), utc(row["available_utc"])
            if pd.isna(available) or pd.isna(kickoff):
                continue
            fixture = schedule._row_fixture(row["match_id"])
            label = row.get("round_name") or (fixture.round_name if fixture else None)
            if fixture is None:
                fixture = _Fixture(
                    row["match_id"], kickoff, league, row["home_id"], row["away_id"], label
                )
            elif label != fixture.round_name:
                fixture = replace(fixture, round_name=label)
            edition = schedule.cup_edition(fixture)
            known = max(available, kickoff)
            seen = self._editions[league, schedule.cup_season(kickoff, league)]
            seen[edition] = min(known, seen.get(edition, known))
            events[league, edition].append((known, fixture))
            for team in fixture.sides:
                events[team, league, edition].append((known, fixture))
                teams[team].add(league)
        self._history = {}
        self._leagues = teams
        for key, rows in events.items():
            rows.sort(key=lambda event: (event[0], event[1].key()))
            self._history[key] = ([seen for seen, _ in rows], [fixture for _, fixture in rows])

    def _known(self, key, at):
        stamps, rows = self._history.get(key, ((), ()))
        return rows[: bisect_left(stamps, at)]

    def _current(self, team, league, kickoff, at):
        """Editions of the season this date falls in; one from the last season ends at its final."""
        season = self.schedule.cup_season(kickoff, league)
        editions = {season}
        editions.update(
            e for e, seen in self._editions.get((league, season), {}).items() if seen < at
        )
        first = self.schedule.next_draw(team, league, at)
        if first and self.schedule.cup_season(first.kickoff, league) == season:
            editions.add(self.schedule.cup_edition(first))
        return {e for e in editions if e == season or not self.schedule.cup_over(league, e, at)}

    def _yet_to_enter(self, team, league, edition, at):
        """The edition runs without a side of the last one: the FA Cup until January."""
        return (
            isinstance(edition, int)
            and bool(self._known((league, edition), at))
            and bool(self._known((team, league, edition - 1), at))
        )

    def _status(self, team, league, edition, at):
        if self.schedule.known_future(team, league, edition, at) is not None:
            return 1
        if self.schedule.cup_over(league, edition, at):
            return 0
        own = self._known((team, league, edition), at)
        if not own:
            return None
        last = max(own, key=_Fixture.key)
        latest_round = _round_order(last.round_name)
        if latest_round is None:
            return None
        label = last.round_name.strip().lower()
        league_phase = (
            league in _UEFA
            and label.startswith("league ")
            and _PHASE_ROUND.fullmatch(label) is not None
        )
        for other in self._known((league, edition), at):
            stage = _round_order(other.round_name)
            if league_phase and stage == 202:
                # After the UEFA league phase the top eight skip this play-off.
                stage = 99
            if (
                last.kickoff < other.kickoff
                and stage is not None
                and latest_round < stage
                and not (50 <= latest_round < stage < 100)
            ):
                return 0
        return 1 if _unfinished_group(last, latest_round) else None

    def context(self, row, side, cutoff):
        kickoff = utc(row["kickoff_utc"])
        at = self.schedule.clock(row, cutoff)
        team = row[f"{side}_id"]
        leagues = set(self._leagues.get(team, ())) | set(self.schedule._cup_leagues.get(team, ()))
        statuses = defaultdict(list)
        for league in leagues:
            kind = self.schedule.kind(league)
            if kind not in {"uefa", "cup"}:
                continue
            for edition in self._current(team, league, kickoff, at):
                own = self._known((team, league, edition), at)
                if self.schedule.cup_over(league, edition, at) and all(
                    _round_order(match.round_name) == _FINAL for match in own
                ):
                    continue  # A super cup already played says nothing about the other cups.
                if (
                    own
                    or self.schedule.known_future(team, league, edition, at)
                    or (kind == "cup" and self._yet_to_enter(team, league, edition, at))
                ):
                    statuses[kind].append(self._status(team, league, edition, at))

        def combine(states):
            if 1 in states:
                return 1
            return 0 if states and all(state == 0 for state in states) else None

        return {"europe": combine(statuses["uefa"]), "domestic_cup": combine(statuses["cup"])}


def conditional_schedule_audit():
    """Execute the replay's conditional future-fixture guard against an independent scenario."""

    def fixture(key, day, league, home, away, stage):
        return dict(
            match_id=key,
            league=league,
            kickoff_utc=f"2026-09-{day:02}T12:00Z",
            home_id=home,
            away_id=away,
            round_name=stage,
        )

    target = fixture("target", 1, "英超", 1, 2, "Regular Season - 4")
    playoff = fixture("playoff", 2, "英超", 1, 8, "Promotion Play-offs - Final")
    conditional = fixture("next-round", 5, "德国杯", 1, 9, "Semi-finals")
    # The next-round opponent must first play a qualifying tie. The target side
    # does not have a fixed cup fixture of its own before the conditional game.
    qualifier = fixture("qualification", 3, "德国杯", 9, 4, "Quarter-finals")
    schedule = MotivationSchedule((target, playoff, qualifier, conditional), {})
    at = "2026-09-01T11:30Z"
    context = CupResultHistory([], schedule).context(target, "home", at)
    return schedule.next_match(target, "home", at) is None and context["domestic_cup"] is None
