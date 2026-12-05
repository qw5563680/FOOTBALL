"""Technical identity for retained APIF matches whose fixture original is unavailable."""

import json
import re
from collections import defaultdict
from functools import cache

from sqlalchemy import select

from zucai.league_registry import provider_config
from zucai.models import Match, Team
from zucai.national_team_scope import RENAMED_NATIONAL_PREFIX, classified_senior_leagues
from zucai.sources.apif_stats import instant
from zucai.stats_link import provider_season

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


def technical_season(kickoff, league_id):
    """Use existing provider-season conversions or an unambiguous archived interval."""
    try:
        return provider_season(kickoff, league_id)
    except ValueError:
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

    def provider_id(self, team_id, league):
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
        values = {
            int(key)
            for token, key in scoped
            if _PROVIDER_ID.fullmatch(key) and self.owners[token] == {team_id}
        }
        if len(values) != 1 or any(
            not _PROVIDER_ID.fullmatch(key) or self.owners[token] != {team_id}
            for token, key in scoped
        ):
            return None
        return values.pop()

    def sides(self, home_team_id, away_team_id, league):
        home = self.provider_id(home_team_id, league)
        away = self.provider_id(away_team_id, league)
        if home is None or away is None or home == away:
            return None
        return home, away


def direct_teams(session):
    if "t139_direct_teams" not in session.info:
        rows = session.execute(select(Team.id, Team.name, Team.aliases))
        session.info["t139_direct_teams"] = _ProviderTeams(rows)
    return session.info["t139_direct_teams"]


def direct_league_id(league):
    return _provider_league_ids().get(league)


def direct_context(session, match, *, teams=None):
    fixture = _DIRECT_FIXTURE.fullmatch(match.match_id)
    league_id = direct_league_id(match.league)
    if match.source != "apif" or match.status != "finished" or not fixture or league_id is None:
        return None
    kickoff = instant(match.kickoff_utc)
    season = technical_season(kickoff, league_id)
    if season is None:
        return None
    teams = direct_teams(session) if teams is None else teams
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


def validate_direct_context(session, fixture_id, context):
    match = session.get(Match, f"apif:{fixture_id}")
    if match is None or direct_context(session, match) != context:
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
    if (
        row["team_id"] != team_ids[pos]
        or row["provider_team_id"] != sides[pos]
        or row["period_basis"] != "unknown"
        or row["eligible_90"]
        or row["extra_time_included"]
    ):
        raise ValueError("直连技术数据的主客身份或统计时段未核实")


def validate_direct_row(session, row, *, match=None, teams=None):
    match = match if match is not None else session.get(Match, row["match_id"])
    if match is None or match.source != "apif" or match.status != "finished":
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

    def __init__(self, database):
        self.database = database
        self.teams = _ProviderTeams(
            (team_id, name, json.loads(aliases))
            for team_id, name, aliases in database.execute("SELECT id,name,aliases FROM teams")
        )
        self.matches = {}

    def validate(self, row):
        match_id = row["match_id"]
        if match_id not in self.matches:
            self.matches[match_id] = self.database.execute(
                "SELECT source,league,home_team_id,away_team_id,kickoff_utc "
                "FROM matches WHERE match_id=?",
                (match_id,),
            ).fetchone()
        match = self.matches[match_id]
        if match is None or match[0] != "apif":
            raise ValueError("直连技术数据分片缺少接口来源比赛")
        _source, league, home, away, kickoff = match
        sides = self.teams.sides(home, away, league)
        _check_row(
            row,
            _DIRECT_FIXTURE.fullmatch(match_id),
            match_id,
            (home, away),
            sides,
        )
        key = "index:" + row["provider_fixture_id"]
        if key not in self.matches:
            self.matches[key] = self.database.execute(
                "SELECT league,season,home_provider_id,away_provider_id,kickoff_utc "
                "FROM apif_fixture_index WHERE provider_fixture_id=?",
                (row["provider_fixture_id"],),
            ).fetchone()
        index = self.matches[key]
        if index is not None and (
            index[:4] != (league, direct_row_season(row), *sides)
            or abs(instant(index[4]) - instant(kickoff)).total_seconds() > 10800
        ):
            raise ValueError("直连技术数据与后续 fixture 索引身份冲突")
