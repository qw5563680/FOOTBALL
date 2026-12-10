"""Find remaining direct observations and fixtures needing a first batch answer."""

import sqlite3

from zucai.stats_scope import DETAILS

_DIRECT_FILTERS = {
    "match_stats": "endpoint='statistics'",
    "match_events": "endpoint='events'",
    "match_lineups": "endpoint IN ('lineups','players') AND NOT captured_before_kickoff",
}
_DIRECT = "parser_version GLOB '*+t139-direct:[0-9][0-9][0-9][0-9]'"


def _direct_tables(db):
    present = {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    return ((table, where) for table, where in _DIRECT_FILTERS.items() if table in present)


def unknown_direct_periods(database):
    """Count direct fixtures per endpoint still lacking any known API-Football period."""
    counts = dict.fromkeys(DETAILS, 0)
    with sqlite3.connect(database) as db:
        for table, where in _direct_tables(db):
            for endpoint, count in db.execute(
                "SELECT endpoint,count(*) FROM ("
                f"SELECT endpoint,provider_fixture_id FROM {table} "
                f"WHERE provider='apif' AND {where} "
                "GROUP BY endpoint,provider_fixture_id "
                f"HAVING max({_DIRECT})=1 AND max(period_basis <> 'unknown')=0"
                ") GROUP BY endpoint"
            ):
                counts[endpoint] = count
    return counts


def standalone_period_fixtures(database):
    """Only fixtures whose archived direct versions all came from standalone requests."""
    standalone, other = set(), set()
    with sqlite3.connect(database) as db:
        for table, where in _direct_tables(db):
            for fixture, endpoint, location, period in db.execute(
                f"SELECT DISTINCT provider_fixture_id,endpoint,raw_location,period_basis "
                f"FROM {table} WHERE provider='apif' AND {_DIRECT} AND {where}"
            ):
                name = location.rsplit("/", 1)[-1]
                if (
                    period == "unknown"
                    and name.startswith(f"stats-{endpoint}_")
                    and name.endswith(".json")
                    and "?" not in name
                ):
                    standalone.add(fixture)
                else:
                    other.add(fixture)
    return standalone - other
