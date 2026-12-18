"""Find remaining direct observations and fixtures needing a first batch answer."""

import sqlite3
from collections import Counter, defaultdict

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
    """Return fixture/endpoint pairs with only unknown, standalone direct versions."""
    standalone, other = set(), set()
    with sqlite3.connect(database) as db:
        for table, where in _direct_tables(db):
            for fixture, endpoint, location, period, direct in db.execute(
                f"SELECT DISTINCT provider_fixture_id,endpoint,raw_location,period_basis,{_DIRECT} "
                f"FROM {table} WHERE provider='apif' AND {where}"
            ):
                name = location.rsplit("/", 1)[-1]
                pair = fixture, endpoint
                if (
                    direct
                    and period == "unknown"
                    and name.startswith(f"stats-{endpoint}_")
                    and name.endswith(".json")
                    and "?" not in name
                ):
                    standalone.add(pair)
                else:
                    other.add(pair)
    return standalone - other


def history_entries(cursor):
    return {
        (unit["fixture_id"], unit["endpoint"]): entry
        for entry in cursor["records"].values()
        if (unit := entry["unit"]).get("provider") == "apif"
        and unit["endpoint"] in DETAILS
        and unit.get("phase") == "history"
    }


def period_inventory(database, cursor):
    """Offline cross-check of cursor outcomes against actual post-match observations."""
    entries = history_entries(cursor)
    unsupported = Counter()
    reasons = {endpoint: Counter() for endpoint in DETAILS}
    single, batch = defaultdict(set), defaultdict(set)
    unresolved = {}
    mixed_unknown = defaultdict(list)
    with sqlite3.connect(database) as db:
        for table, where in _direct_tables(db):
            for fixture, endpoint, direct, known, bundled, individual, count in db.execute(
                f"SELECT provider_fixture_id,endpoint,max({_DIRECT}),max(period_basis!='unknown'),"
                "max(instr(raw_location,'?fixture=')>0),"
                "max(raw_location GLOB '*/stats-' || endpoint || '_*.json'),count(*) "
                f"FROM {table} WHERE provider='apif' AND {where} "
                "GROUP BY provider_fixture_id,endpoint"
            ):
                entry = entries.get((fixture, endpoint), {})
                if bundled:
                    batch[fixture].add(endpoint)
                if individual:
                    single[fixture].add(endpoint)
                outcome = entry.get("outcome", "no_cursor")
                reason = entry.get("reason") or outcome
                if outcome == "unsupported":
                    kind = "recheck" if entry["unit"].get("period_recheck") else "other"
                    unsupported[f"{kind}/{endpoint}/{reason}"] += 1
                if direct and not known:
                    origin = "batch" if bundled else "single" if individual else "other"
                    key = f"{origin}/{outcome}/{reason}"
                    reasons[endpoint][key] += 1
                    unresolved[f"{fixture}/{endpoint}"] = {"rows": count, "reason": key}
                    if individual and not bundled:
                        mixed_unknown[fixture].append(endpoint)
    mixed = sorted(
        fixture
        for fixture in single.keys() & batch.keys()
        if single[fixture] - batch[fixture]
    )
    return dict(
        unsupported_with_rows=dict(unsupported),
        remaining_by_reason={key: dict(values) for key, values in reasons.items()},
        mixed_count=len(mixed),
        mixed=mixed,
        mixed_unknown={key: mixed_unknown[key] for key in mixed if key in mixed_unknown},
        unresolved=unresolved,
    )
