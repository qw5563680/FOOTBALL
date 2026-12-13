"""Read-only inventory of source records, separate from prediction inputs."""

import json
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from datetime import UTC, datetime
from itertools import combinations, pairwise

from zucai.predict.base import utc
from zucai.stats_link_gaps import LINK_AUDIT, latest_fixture_audit

TECHNICAL = ("match_stats", "match_events", "match_lineups")


def coach_key(name):
    words = "".join(
        char
        for char in unicodedata.normalize("NFD", name or "").lower()
        if char != "." and not unicodedata.combining(char)
    ).split()
    return (words[0][0], words[-1]) if words else None


def _coaches(db):
    identities = defaultdict(set)
    by_team = defaultdict(list)
    latest = {}
    for team, stamp, match, coach, name in db.execute("""
        SELECT t.team_id, m.kickoff_utc, m.match_id,
               json_extract(t.value,'$.coach.id'),json_extract(t.value,'$.coach.name')
        FROM match_lineups t JOIN matches m USING(match_id)
        WHERE t.endpoint='lineups' AND t.role='team'
        ORDER BY t.team_id,m.kickoff_utc,m.match_id,t.version
    """):
        if type(coach) is not int or coach <= 0:
            continue
        latest[team, stamp, match] = coach, name
    for (team, stamp, _), (coach, name) in latest.items():
        key = coach_key(name)
        if key:
            identities[team, key].add(coach)
        by_team[team].append((coach, key, stamp[:4]))
    changes = Counter()
    equivalent = Counter()
    for records in by_team.values():
        for (previous, old, _), (coach, name, year) in pairwise(records):
            if previous != coach:
                changes[year] += 1
                if old and old == name:
                    equivalent[year] += 1
    return dict(
        records=sum(map(len, by_team.values())),
        same_name_id_pairs=sum(len(ids) * (len(ids) - 1) // 2 for ids in identities.values()),
        transitions=changes.total(),
        same_name_transitions=equivalent.total(),
        transitions_by_year=changes,
        same_name_by_year=equivalent,
    )


def duplicate_games(history):
    by_day = defaultdict(list)
    for row in history:
        teams = tuple(sorted((row["home_id"], row["away_id"])))
        by_day[row["kickoff_utc"].date(), teams].append(row)
    pairs = {"same_order": [], "reversed": []}
    for group in by_day.values():
        for left, right in combinations(group, 2):
            kind = "same_order" if left["home_id"] == right["home_id"] else "reversed"
            pairs[kind].append([left["match_id"], right["match_id"]])
    return {key: dict(count=len(items), pairs=sorted(items)) for key, items in pairs.items()}


def _identity(db, cutoff, technical, any_detail):
    temporary = {}
    formal = set()
    for team, name, aliases in db.execute("SELECT id,name,aliases FROM teams"):
        if match := re.fullmatch(r"apif:team:([1-9]\d*)", name):
            temporary[team] = match[1]
        elif not name.startswith(("apif:", "fdorg:", "fd:", "jc:")):
            for alias in json.loads(aliases or "[]"):
                if match := re.fullmatch(r"apif:.+:team:([1-9]\d*)", alias):
                    formal.add(match[1])
    split = {team for team, code in temporary.items() if code in formal}
    by_year = defaultdict(Counter)
    by_league = defaultdict(Counter)
    for match, home, away, league, kickoff in db.execute("""
        SELECT match_id,home_team_id,away_team_id,league,kickoff_utc
        FROM matches JOIN results USING(match_id) WHERE status='finished'
    """):
        if (home in split or away in split) and utc(kickoff) < cutoff:
            for counts in (by_year[kickoff[:4]], by_league[league]):
                counts["matches"] += 1
                counts["technical"] += int(match in technical)
                counts["any_detail"] += int(match in any_detail)
    return dict(
        temporary=len(temporary),
        split=len(split),
        matches=sum(c["matches"] for c in by_year.values()),
        technical=sum(c["technical"] for c in by_year.values()),
        any_detail=sum(c["any_detail"] for c in by_year.values()),
        by_year=by_year,
        by_league=by_league,
    )


def _links(db, database):
    registered = {
        row[0] for row in db.execute("SELECT provider_fixture_id FROM apif_fixture_index")
    }
    groups = {
        kind: dict(by_reason=Counter(), by_league=Counter(), temporary_by_league=Counter())
        for kind in ("unresolved", "since_registered")
    }
    # Like the daily tally, use the latest row of the archive, not the training clock.
    for fixture, row in latest_fixture_audit(database, datetime.max.replace(tzinfo=UTC)).items():
        if row["outcome"] != "rejected":
            continue
        counts = groups["since_registered" if fixture in registered else "unresolved"]
        counts["by_reason"][row["reason"] or "待核"] += 1
        counts["by_league"][row["league"]] += 1
        if row["reason"] == "身份临时":
            counts["temporary_by_league"][row["league"]] += 1
    for counts in groups.values():
        counts["total"] = counts["by_reason"].total()
        counts["temporary"] = counts["by_reason"]["身份临时"]
    return dict(audit_present=(database.parent / LINK_AUDIT).is_file(), **groups)


def inventory(db, database, cutoff, linked_inputs):
    """Count the archived supply, including unlinked and ineligible observations."""
    years = defaultdict(Counter)
    incorrect = {}
    technical = set()
    any_detail = set()
    for table in TECHNICAL:
        incorrect[table] = db.execute(f"""
            SELECT count(*) FROM {table} t LEFT JOIN matches m USING(match_id)
            WHERE m.match_id IS NULL OR t.team_id NOT IN (m.home_team_id,m.away_team_id)
        """).fetchone()[0]

    # Split-team coverage counts match_stats. Keep the union (including
    # event-only and lineup-only matches) separately, without counting revisions.
    any_detail.update(row[0] for row in db.execute("SELECT DISTINCT match_id FROM match_lineups"))
    for match, year, api, xg, fd, linked in db.execute("""
        SELECT t.match_id,substr(m.kickoff_utc,1,4),max(t.provider='apif'),
               max(t.provider='apif' AND t.stat_key='expected_goals' AND t.value IS NOT NULL),
               max(t.provider='fd'),max(t.team_id IN (m.home_team_id,m.away_team_id))
        FROM match_stats t JOIN matches m USING(match_id) GROUP BY t.match_id
    """):
        tier = "xg" if xg else "api" if api else "fd" if fd else "none"
        technical.add(match)
        any_detail.add(match)
        years[year]["stats"] += 1
        years[year][tier] += 1
        years[year]["stats_linked"] += linked
        years[year][tier + "_linked"] += linked
        if linked:
            linked_inputs[year, "stats"].add(match)
            linked_inputs[year, tier].add(match)
    for key, table, condition in (
        ("events", "match_events", "1"),
        ("coach", "match_lineups", "role='team' AND json_extract(t.value,'$.coach.id')>0"),
        ("players", "match_lineups", "role='player_stats'"),
        ("lineup", "match_lineups", "role='start'"),
        (
            "pregame",
            "match_lineups",
            "role='start' AND t.captured_before_kickoff=1 AND t.captured_utc<m.kickoff_utc",
        ),
        ("postgame", "match_lineups", "role='start' AND t.captured_utc>=m.kickoff_utc"),
    ):
        for year, match, linked in db.execute(f"""
            SELECT substr(m.kickoff_utc,1,4), t.match_id,
                   max(t.team_id IN (m.home_team_id,m.away_team_id))
            FROM {table} t JOIN matches m USING(match_id) WHERE {condition} GROUP BY t.match_id
        """):
            any_detail.add(match)
            years[year][key] += 1
            if linked:
                years[year][key + "_linked"] += 1
                linked_inputs[year, key].add(match)
    for year, _, match in db.execute("""
        SELECT substr(fixture_kickoff_utc,1,4), provider_fixture_id, max(match_id)
        FROM match_injuries GROUP BY 1,2
    """):
        years[year]["absence"] += 1
        if match is not None:
            years[year]["absence_linked"] += 1
            linked_inputs[year, "absence"].add(match)
    for counts in years.values():
        for name in (
            "stats",
            "xg",
            "api",
            "fd",
            "events",
            "players",
            "coach",
            "pregame",
            "postgame",
            "lineup",
            "absence",
        ):
            counts.setdefault(name, 0)
            counts.setdefault(name + "_linked", 0)
    missing = {
        league: dict(matches=n, rows=count)
        for league, n, count in db.execute("""
        SELECT league,count(DISTINCT provider_fixture_id),count(*) FROM match_injuries
        WHERE match_id IS NULL GROUP BY league
    """)
    }
    unlinked = dict(
        by_league=missing,
        matches=sum(v["matches"] for v in missing.values()),
        rows=sum(v["rows"] for v in missing.values()),
    )
    return dict(
        years=years,
        incorrect_teams=incorrect,
        teams=_identity(db, cutoff, technical, any_detail),
        coaches=_coaches(db),
        links=_links(db, database),
        unlinked_injuries=unlinked,
    )


def open_database(path):
    db = sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro&immutable=1", uri=True)
    db.execute("PRAGMA query_only=ON")
    return db
