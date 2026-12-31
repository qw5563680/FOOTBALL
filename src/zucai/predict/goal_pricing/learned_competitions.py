"""Competitions imported for their old results alone: who learns from them, who is asked."""

from functools import cache

from zucai.league_registry import load_registry


@cache
def learn_only():
    """Registered with ``history_only``. Only the full version reads them and no replay asks.

    The older versions rate every league alike, so thousands of old matches from lower leagues
    would make their forecasts worse. Importing them has to move none of those numbers.
    """
    routes = load_registry()["providers"]["apif"].values()
    return frozenset(route["config"]["league"] for route in routes if route.get("history_only"))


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
