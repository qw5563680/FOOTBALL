"""Verified index and direct API-Football fixture bindings for injuries."""

from datetime import timedelta

from sqlalchemy import select

from zucai.match_rounds import session_seasons
from zucai.models import Match, MatchInjury
from zucai.sources.apif_stats import identifier, instant
from zucai.stats_direct import direct_league_id, direct_teams, technical_season

KICKOFF_TOLERANCE = timedelta(hours=3)
SIDES = ("home", "away")
MATCH_FIELDS = ("match_id", "source", "league", "kickoff_utc", "home_team_id", "away_team_id")
INDEX_FIELDS = (
    "match_id",
    "provider_fixture_id",
    "league",
    "provider_league_id",
    "season",
    "kickoff_utc",
    "home_team_id",
    "away_team_id",
    "home_provider_id",
    "away_provider_id",
)


def direct_injury_binding(match, teams, recorded=None):
    """Resolve the exact APIF match and both approved teams, including scheduled games."""
    fixture = match["match_id"].removeprefix("apif:")
    league = match["league"]
    if (
        match["source"] != "apif"
        or match["match_id"] != f"apif:{fixture}"
        or not fixture.isascii()
        or not fixture.isdecimal()
        or fixture.startswith("0")
        or (league_id := direct_league_id(league)) is None
    ):
        return None
    kickoff = instant(match["kickoff_utc"])
    season = technical_season(kickoff, league_id, recorded)
    home, away = match["home_team_id"], match["away_team_id"]
    sides = teams.sides(home, away, league)
    if season is None or sides is None:
        return None
    return dict(
        direct=True,
        match_id=match["match_id"],
        provider_fixture_id=fixture,
        league=league,
        provider_league_id=league_id,
        season=season,
        kickoff_utc=kickoff,
        home_team_id=home,
        away_team_id=away,
        home_provider_id=sides[0],
        away_provider_id=sides[1],
    )


def compatible_injury_bindings(left, right):
    return (
        all(
            left[key] == right[key]
            for key in INDEX_FIELDS
            if key not in ("match_id", "kickoff_utc")
        )
        and abs(instant(left["kickoff_utc"]) - instant(right["kickoff_utc"])) <= KICKOFF_TOLERANCE
    )


def direct_injury_bindings(session):
    """Find bound injury fixtures the official index may not cover."""
    seasons = session_seasons(session)
    query = select(*(getattr(Match, key) for key in MATCH_FIELDS)).where(
        Match.source == "apif", Match.match_id.in_(select(MatchInjury.match_id))
    )
    return {
        row["match_id"]: binding
        for row in session.execute(query).mappings()
        if (
            binding := direct_injury_binding(
                row, direct_teams(session), seasons.get(row["match_id"])
            )
        )
        is not None
    }


def injury_kickoff(
    current, recorded, previous, *, league_id=None, season=None, recorded_season=None
):
    """A provider page may still show a kickoff close to a proven earlier value."""
    recorded = instant(recorded)
    if abs(instant(current) - recorded) <= KICKOFF_TOLERANCE:
        return True
    if league_id is not None and recorded_season is not None:
        return recorded_season == season and any(
            abs(old - recorded) <= KICKOFF_TOLERANCE for old in previous
        )
    return any(
        abs(old - recorded) <= KICKOFF_TOLERANCE
        and (league_id is None or technical_season(old, league_id, recorded_season) == season)
        for old in previous
    )


def after_earlier_kickoff(current, previous, captured):
    if not previous:
        return False
    current = instant(current)
    return any(current < old for old in previous) and instant(captured) >= current


def binding_side(
    binding, *, league, league_id, season, kickoff, team, previous=(), recorded_season=None
):
    if (
        (binding["league"], binding["provider_league_id"]) != (league, league_id)
        or (
            binding["season"] != season
            and not (
                binding.get("direct")
                and abs(instant(binding["kickoff_utc"]) - instant(kickoff)) > KICKOFF_TOLERANCE
            )
        )
        or not injury_kickoff(
            binding["kickoff_utc"],
            kickoff,
            previous,
            league_id=league_id,
            season=season,
            recorded_season=recorded_season,
        )
    ):
        return None, "direct_fixture_mismatch" if binding.get(
            "direct"
        ) else "fixture_index_mismatch"
    for side in SIDES:
        if team == binding[side + "_provider_id"]:
            return side, None
    return None, "provider_team_id_not_in_fixture"


def retained_injury_league_id(raw, fixture, season, kickoff, team):
    """Check the unchanged row fields against their stored provider identity."""
    try:
        if (
            str(identifier(raw["fixture"]["id"])) != fixture
            or instant(raw["fixture"]["date"]) != instant(kickoff)
            or identifier(raw["league"]["season"]) != season
            or identifier(raw["team"].get("id"), nullable=True) != team
        ):
            raise ValueError("伤停原行身份不一致")
        return identifier(raw["league"]["id"])
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("伤停原行身份不完整") from exc
