"""Route a sold national fixture without changing training, names, or kickoff."""

import re

from zucai.national_match_links import compatible_national_league, current_national_pair
from zucai.national_team_scope import NATIONS, jc_national_competitions

ROUTE = "national_competition"
UNMATCHED = "赛事口径未对上"


def route_national_target(fixture, fixtures):
    if (
        not fixture
        or fixture["source"] != "jc"
        or fixture["league"] not in jc_national_competitions()
        or fixture["league"] == NATIONS
    ):
        return fixture, None
    current = fixtures[fixture["match_id"]]
    other = fixtures.get(current["counterpart_id"])
    if not current_national_pair(
        current, other, sides=("home_id", "away_id"), fixtures=fixtures.values()
    ):
        return fixture, {
            "status": "unmatched",
            "model_league": fixture["league"],
            "counterpart_id": None,
            "reason": UNMATCHED,
        }
    return {**fixture, "league": other["league"]}, {
        "status": "matched",
        "model_league": other["league"],
        "counterpart_id": other["match_id"],
        "reason": None,
    }


def valid_national_route(match_id, league, route):
    if (
        not match_id.startswith("jc:")
        or league not in jc_national_competitions() - {NATIONS}
        or not isinstance(route, dict)
        or route.keys() != {"status", "model_league", "counterpart_id", "reason"}
    ):
        return False
    if route["status"] == "matched":
        counterpart = route["counterpart_id"]
        return bool(
            isinstance(counterpart, str)
            and re.fullmatch(r"apif:[1-9][0-9]*", counterpart)
            and compatible_national_league(league, route["model_league"])
            and route["reason"] is None
        )
    return (
        route["status"] == "unmatched"
        and route["model_league"] == league
        and route["counterpart_id"] is None
        and route["reason"] == UNMATCHED
    )
