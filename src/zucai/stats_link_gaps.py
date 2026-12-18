"""Unresolved fixture and injury identities in the technical archive."""

import sqlite3
from collections import Counter
from contextlib import closing
from itertools import islice
from pathlib import Path

from zucai.sources.apif_stats import instant
from zucai.stats_audit import read_audit
from zucai.stats_direct import technical_competitions
from zucai.stats_scope import INJURY_INDEX_SEASONS

LINK_AUDIT = "state/audit/stats_link_audit.csv"


def latest_fixture_audit(database, cutoff):
    latest = {}
    for row in read_audit(Path(database).parent / LINK_AUDIT):
        fixture_id = row["provider_fixture_id"]
        if row["endpoint"] != "fixtures" or not fixture_id.isascii() or not fixture_id.isdecimal():
            continue
        if row["captured_utc"] and instant(row["captured_utc"]) <= cutoff:
            latest[fixture_id] = row
    return latest


def injury_index_units(database, selection, now):
    """One eligible season page for each requested scope with a never-matched injury."""
    from zucai.stats_schedule import unit

    attempted = latest_fixture_audit(database, now)
    competitions = technical_competitions()
    allowed = set(selection["leagues"]) & INJURY_INDEX_SEASONS.keys()
    by_league = {competitions[league_id]["league"]: league_id for league_id in allowed}
    scopes = set()
    with closing(sqlite3.connect(database)) as db:
        for fixture, league, season in db.execute("""
            SELECT DISTINCT r.provider_fixture_id,r.league,r.provider_season
            FROM match_injuries r
            WHERE r.provider='apif' AND r.match_id IS NULL
            AND NOT EXISTS (SELECT 1 FROM apif_fixture_index i
                WHERE i.provider_fixture_id=r.provider_fixture_id)
            AND NOT EXISTS (SELECT 1 FROM matches m
                WHERE m.match_id='apif:' || r.provider_fixture_id)
            """):
            league_id = by_league.get(league)
            if (
                fixture not in attempted
                and season in INJURY_INDEX_SEASONS.get(league_id, ())
                and season in selection["seasons"]
                and season <= now.year
            ):
                scopes.add((league_id, season, league))
    for league_id, season, league in sorted(scopes, key=lambda item: (-item[1], item[0])):
        yield unit(
            "index", league_id, season, league=league, phase="injury_index", injury_index=True
        )


def registered_fixtures(db, candidates):
    """Resolve only the fixture keys being rechecked, within SQLite's parameter limit."""
    keys = iter(candidates)
    found = set()
    while batch := tuple(islice(keys, 500)):
        markers = ",".join("?" for _ in batch)
        found.update(
            key
            for (key,) in db.execute(
                "SELECT provider_fixture_id FROM apif_fixture_index "
                f"WHERE provider_fixture_id IN ({markers})",
                batch,
            )
        )
    return found


def link_gaps(database, now):
    latest = latest_fixture_audit(database, now)
    with closing(sqlite3.connect(database)) as db:
        linked = registered_fixtures(
            db, (key for key, row in latest.items() if row["outcome"] == "rejected")
        )
        (injuries,) = db.execute(
            "SELECT count(DISTINCT provider_fixture_id) FROM match_injuries "
            "WHERE provider='apif' AND match_id IS NULL AND julianday(captured_utc)<=julianday(?)",
            (now.isoformat(),),
        ).fetchone()
    reasons = Counter(
        row["reason"] or "待核"
        for fixture, row in latest.items()
        if fixture not in linked and row["outcome"] == "rejected"
    )
    return dict(
        unlinked_fixtures=sum(reasons.values()),
        unlinked_fixtures_by_reason=dict(sorted(reasons.items())),
        unlinked_injury_fixtures=injuries,
    )
