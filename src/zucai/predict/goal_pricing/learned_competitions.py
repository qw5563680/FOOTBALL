"""Competitions imported for their old results alone: who learns from them, who is asked."""

from functools import cache

from zucai.league_registry import load_registry


@cache
def _routes():
    routes = load_registry()["providers"]["apif"].values()
    return tuple(route for route in routes if route.get("history_only"))


@cache
def learn_only():
    """Registered with ``history_only``. Only the full version reads them and no replay asks.

    The older versions rate every league alike, so thousands of old matches from lower leagues
    would make their forecasts worse. Importing them has to move none of those numbers.
    """
    return frozenset(route["config"]["league"] for route in _routes())


@cache
def extra_competitions():
    """Those between countries (T279), under the switch the exam turns. Domestic ones stay on."""
    extra = {"extra_nations": set(), "extra_clubs": set()}
    for route in _routes():
        if route["config"]["api_country"] == "World":
            switch = "extra_nations" if route.get("identity_national") else "extra_clubs"
            extra[switch].add(route["config"]["league"])
    return {switch: frozenset(leagues) for switch, leagues in extra.items()}


def switched_off(parameters):
    """The competitions one configuration of the full version does without."""
    return frozenset().union(
        *(
            leagues
            for switch, leagues in extra_competitions().items()
            if not getattr(parameters, switch, True)
        )
    )


def without(rows, leagues):
    """Leave out what API-Football alone reports about these leagues. A match on sale stays."""
    if not leagues:
        return rows
    return [
        row
        for row in rows
        if row["league"] not in leagues
        or any(not key.startswith("apif:") for key in row.get("member_ids", (row["match_id"],)))
    ]
