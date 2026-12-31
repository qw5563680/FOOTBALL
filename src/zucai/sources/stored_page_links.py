"""Recognize a stored-page fixture when an official or fdorg observation arrives later."""

import json
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path

from sqlalchemy import select

from zucai.models import Match, MatchRound, Team

RULES = Path(__file__).resolve().parents[3] / "data/api_football/stored_page_imports.json"


@cache
def _hashes():
    return tuple(p["sha256"] for p in json.loads(RULES.read_bytes()))


def stored_candidates(session, league, kickoff, pair):
    if league not in {"欧冠", "意甲", "德甲", "法甲", "荷甲", "葡超"}:
        return []
    if isinstance(kickoff, str):
        kickoff = datetime.fromisoformat(kickoff)
    window = timedelta(hours=3)
    query = (
        select(Match)
        .join(MatchRound)
        .where(
            Match.source == "apif",
            Match.league == league,
            Match.kickoff_utc.between(kickoff - window, kickoff + window),
            MatchRound.provider == "apif",
            MatchRound.origin_sha256.in_(_hashes()),
        )
    )
    # A partial identity can veto insertion. It is never evidence for a positive link.
    found = []
    for other in session.scalars(query):
        teams = other.home_team_id, other.away_team_id
        if (
            set(pair).intersection(teams)
            or None in pair
            or any(session.get(Team, key).name.startswith("apif:team:") for key in teams)
        ):
            found.append(other.match_id)
    return sorted(found)
