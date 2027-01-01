"""Technical identity for retained APIF matches whose fixture original is unavailable."""

import json
import re
from collections import defaultdict
from functools import cache
from types import SimpleNamespace

from sqlalchemy import select

from zucai.league_registry import provider_config
from zucai.match_rounds import session_seasons, stored_seasons
from zucai.models import Match, Team
from zucai.national_team_scope import RENAMED_NATIONAL_PREFIX, classified_senior_leagues
from zucai.sfc_notice_approvals import RENAMED_PREFIX
from zucai.sources.apif_stats import instant
from zucai.stats_link import provider_season
from zucai.stats_match_identity import has_current_linked_score, has_saved_linked_score

PREGAME_SUFFIX = "+t211-pregame"
DIRECT_PARSER_SUFFIX = "+t139-direct"
_DIRECT_FIXTURE = re.compile(r"apif:([1-9][0-9]*)")
_DIRECT_VERSION = re.compile(r"\+t139-direct:([0-9]{4})$")
_PROVIDER_ID = re.compile(r"[1-9][0-9]*")


@cache
def technical_competitions():
    from zucai.stats_scope import TECHNICAL_LEAGUES

    return {
        int(code): entry
        for code, entry in provider_config("apif").items()
        if int(code) in TECHNICAL_LEAGUES
    }


@cache
def _provider_league_ids():
    leagues = defaultdict(list)
    for code, entry in technical_competitions().items():
        leagues[entry["league"]].append(code)
    return {league: codes[0] for league, codes in leagues.items() if len(codes) == 1}


def technical_season(kickoff, league_id, recorded=None, *, catalogue_only=False):
    """Use the fixture page first, preserving the caller's legacy date fallback."""
    if recorded is not None:
        return recorded
    if not catalogue_only:
        try:
            return provider_season(kickoff, league_id)
        except ValueError:
            pass
    from zucai.stats_scope import catalogue_season

    return catalogue_season(league_id, kickoff)


class _ProviderTeams:
    def __init__(self, rows):
        self.teams = {}
        self.owners = defaultdict(set)
        for team_id, name, aliases in rows:
            self.teams[team_id] = (name, aliases)
            for token in (name, *aliases):
                if token.startswith("apif:"):
                    self.owners[token].add(team_id)

    def provider_id(self, team_id, league, *, evidence=()):
        name, aliases = self.teams.get(team_id, ("", []))
        league_prefix = f"apif:{league}:team:"
        scoped = [
            (token, token[len(league_prefix) :])
            for token in aliases
            if token.startswith(league_prefix)
        ]
        if name.startswith("apif:team:"):
            scoped.append((name, name.removeprefix("apif:team:")))
        scoped.extend(
            (token, token.removeprefix(RENAMED_NATIONAL_PREFIX))
            for token in aliases
            if token.startswith(RENAMED_NATIONAL_PREFIX) and league in classified_senior_leagues()
        )
        # A notice rename keeps the provisional row and its ID in every league.
        scoped.extend(
            (token, token.removeprefix(RENAMED_PREFIX))
            for token in aliases
            if token.startswith(RENAMED_PREFIX)
        )
        values = {str(key) for key in evidence}
        for token, key in scoped:
            if self.owners[token] != {team_id}:
                return None
            values.add(key)
        if len(values) != 1:
            return None
        key = values.pop()
        return int(key) if _PROVIDER_ID.fullmatch(key) else None

    def observed_ids(self, home_team_id, away_team_id, league, *, home=(), away=()):
        """A proposal or probe can use a single side, but never a self-match."""
        first = self.provider_id(home_team_id, league, evidence=home)
        second = self.provider_id(away_team_id, league, evidence=away)
        return (None, None) if first == second else (first, second)

    def sides(self, home_team_id, away_team_id, league):
        home, away = self.observed_ids(home_team_id, away_team_id, league)
        if home is None or away is None:
            return None
        return home, away


def stored_teams(rows):
    """Index all stored owners, including teams outside the selected matches."""
    return _ProviderTeams((team_id, name, json.loads(aliases)) for team_id, name, aliases in rows)


def direct_teams(session):
    if "t139_direct_teams" not in session.info:
        rows = session.execute(select(Team.id, Team.name, Team.aliases))
        session.info["t139_direct_teams"] = _ProviderTeams(rows)
    return session.info["t139_direct_teams"]


def direct_league_id(league):
    return _provider_league_ids().get(league)


def direct_context(session, match, *, teams=None, linked_finished=None, seasons=None):
    fixture = _DIRECT_FIXTURE.fullmatch(match.match_id)
    league_id = direct_league_id(match.league)
    if match.source != "apif" or not fixture or league_id is None:
        return None
    if match.status != "finished" and not (
        match.status == "scheduled"
        and (
            linked_finished
            if linked_finished is not None
            else session is not None and has_current_linked_score(session, match.match_id)
        )
    ):
        return None
    if seasons is None:
        seasons = session_seasons(session)
    return _context(
        match,
        fixture,
        league_id,
        direct_teams(session) if teams is None else teams,
        seasons.get(match.match_id),
    )


def pregame_context(match, teams, recorded=None):
    """Only a retained APIF row can identify an unindexed pregame lineup."""
    fixture = _DIRECT_FIXTURE.fullmatch(match.match_id)
    league_id = direct_league_id(match.league)
    if match.source != "apif" or not fixture or league_id is None:
        return None
    return _context(match, fixture, league_id, teams, recorded)


def _context(match, fixture, league_id, teams, recorded):
    kickoff = instant(match.kickoff_utc)
    season = technical_season(kickoff, league_id, recorded)
    if season is None:
        return None
    sides = teams.sides(match.home_team_id, match.away_team_id, match.league)
    if sides is None:
        return None
    return {
        "direct": True,
        "fixture": {
            "id": int(fixture[1]),
            "date": match.kickoff_utc,
            "status": {"short": "UNKNOWN"},
        },
        "league": {"id": league_id, "season": season},
        "teams": {"home": {"id": sides[0]}, "away": {"id": sides[1]}},
    }


def validate_direct_context(session, fixture_id, context, *, verified_batch=False):
    match = session.get(Match, f"apif:{fixture_id}")
    expected = direct_context(session, match) if match is not None else None
    if expected and verified_batch:
        expected["fixture"]["status"]["short"] = context["fixture"]["status"]["short"]
    if expected is None or expected != context:
        raise ValueError("直连 fixture 缺少一致的已完赛身份、联赛季或主客编号")
    return match


def direct_parser_version(context, parser_version):
    return f"{parser_version}{DIRECT_PARSER_SUFFIX}:{context['league']['season']}"


def direct_row_season(row):
    version = row.get("parser_version")
    found = _DIRECT_VERSION.search(version) if isinstance(version, str) else None
    return int(found[1]) if found else None


def _check_row(row, fixture, match, team_ids, sides):
    if (
        row["provider"] != "apif"
        or not fixture
        or row["provider_fixture_id"] != fixture[1]
        or row["match_id"] != match
        or row["side"] not in ("home", "away")
        or direct_row_season(row) is None
        or sides is None
    ):
        raise ValueError("直连技术数据缺少一致的供应商身份")
    pos = int(row["side"] == "away")
    period = row["period_basis"]
    if (
        row["team_id"] != team_ids[pos]
        or row["provider_team_id"] != sides[pos]
        or period not in ("90", "incl_extra_time", "unknown")
        or row["eligible_90"] != (period == "90")
        or row["extra_time_included"] != (period == "incl_extra_time")
    ):
        raise ValueError("直连技术数据的主客身份或统计时段未核实")


def validate_pregame_context(session, fixture_id, receipt, captured):
    """Bind the saved request to today's match, never to a score or a name."""
    key = f"apif:{fixture_id}"
    match = session.get(Match, key)
    if not match or match.source != "apif" or receipt.get("match_id") != key:
        raise ValueError("找不到一致的接口比赛编号")
    if match.status not in ("scheduled", "finished"):
        raise ValueError("接口比赛状态无效")
    scope = receipt["direct"]
    if not isinstance(scope, dict) or any(
        type(scope.get(k)) is not int or scope[k] < 1
        for k in ("league_id", "season", "home_id", "away_id")
    ):
        raise ValueError("赛事、赛季或主客球队编号无效")
    league = direct_league_id(match.league)
    if not league or match.league != receipt.get("league") or scope["league_id"] != league:
        raise ValueError("接口赛事不符")
    kickoff = instant(match.kickoff_utc)
    if instant(receipt["kickoff_utc"]) != kickoff or instant(captured) >= kickoff:
        raise ValueError("开球时间不符或不是赛前采集")
    recorded = session_seasons(session).get(key)
    if technical_season(kickoff, league, recorded) != scope["season"]:
        raise ValueError("接口赛季不符")
    teams = direct_teams(session)
    if teams.sides(match.home_team_id, match.away_team_id, match.league) != (
        scope["home_id"],
        scope["away_id"],
    ):
        raise ValueError("主客球队编号不符")
    return match, pregame_context(match, teams, recorded)


def _pregame_row(row, match):
    return (
        row["endpoint"] == "lineups"
        and PREGAME_SUFFIX + DIRECT_PARSER_SUFFIX in row["parser_version"]
        and row["raw_location"].startswith("release:pregame-lineups-")
        and row.get("captured_before_kickoff")
        and instant(row["captured_utc"]) < instant(match.kickoff_utc)
        and match.status == "scheduled"
        and direct_league_id(match.league) is not None
        and direct_row_season(row) is not None
    )


def validate_direct_row(session, row, *, match=None, teams=None):
    match = match if match is not None else session.get(Match, row["match_id"])
    if (
        match is None
        or match.source != "apif"
        or (
            match.status != "finished"
            and not _pregame_row(row, match)
            and not (
                match.status == "scheduled" and has_current_linked_score(session, match.match_id)
            )
        )
    ):
        raise ValueError("直连技术数据须附着已完赛的 API-Football 场次")
    team_ids = match.home_team_id, match.away_team_id
    teams = direct_teams(session) if teams is None else teams
    _check_row(
        row,
        _DIRECT_FIXTURE.fullmatch(match.match_id),
        match.match_id,
        team_ids,
        teams.sides(*team_ids, match.league),
    )


class DirectArchiveIdentity:
    """Validate direct attachments during checked export and restore."""

    _MATCH_FIELDS = ("source", "league", "home_team_id", "away_team_id", "kickoff_utc", "status")

    def __init__(self, database):
        self.database = database
        self.seasons = stored_seasons(database)
        self.teams = stored_teams(database.execute("SELECT id,name,aliases FROM teams"))
        self.matches = {}
        self.indexes = {}
        self.periods = {}
        self.linked_finished = {}
        self.sides = {}  # Millions of rows share tens of thousands of matches.

    def _match(self, match_id):
        if match_id not in self.matches:
            values = self.database.execute(
                f"SELECT {','.join(self._MATCH_FIELDS)} FROM matches WHERE match_id=?",
                (match_id,),
            ).fetchone()
            self.matches[match_id] = (
                SimpleNamespace(
                    match_id=match_id, **dict(zip(self._MATCH_FIELDS, values, strict=True))
                )
                if values is not None
                else None
            )
        return self.matches[match_id]

    def context(self, fixture_id):
        match = self._match(f"apif:{fixture_id}")
        return (
            direct_context(
                None,
                match,
                teams=self.teams,
                linked_finished=self._linked_finished(match),
                seasons=self.seasons,
            )
            if match is not None
            else None
        )

    def _linked_finished(self, match):
        if match.status != "scheduled":
            return False
        key = match.match_id
        if key not in self.linked_finished:
            self.linked_finished[key] = has_saved_linked_score(self.database, key)
        return self.linked_finished[key]

    def validate(self, row):
        match_id = row["match_id"]
        match = self._match(match_id)
        # Status is checked once, when a row enters the database (validate_direct_row).
        # A saved row stays true after its match is voided, moved or loses its linked score.
        if match is None or match.source != "apif":
            raise ValueError("直连技术数据分片缺少接口来源的比赛")
        team_ids = match.home_team_id, match.away_team_id
        if match_id not in self.sides:
            self.sides[match_id] = self.teams.sides(*team_ids, match.league)
        sides = self.sides[match_id]
        _check_row(
            row,
            _DIRECT_FIXTURE.fullmatch(match_id),
            match_id,
            team_ids,
            sides,
        )
        key = row["provider_fixture_id"]
        if key not in self.indexes:
            self.indexes[key] = self.database.execute(
                "SELECT league,season,home_provider_id,away_provider_id,kickoff_utc "
                "FROM apif_fixture_index WHERE provider_fixture_id=?",
                (key,),
            ).fetchone()
        index = self.indexes[key]
        if index is not None and (
            index[:4] != (match.league, direct_row_season(row), *sides)
            or abs(instant(index[4]) - instant(match.kickoff_utc)).total_seconds() > 10800
        ):
            raise ValueError("直连技术数据与后续 fixture 索引身份冲突")
        period = row["period_basis"]
        if self.periods.setdefault((match_id, row["raw_sha256"]), period) != period:
            raise ValueError("同一场直连技术数据原件的统计时段矛盾")
