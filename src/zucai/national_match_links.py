"""Exact senior national fixture links and read-only approval witnesses."""

import argparse
import json
import re
import sqlite3
import sys
from collections import defaultdict
from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from sqlalchemy import or_, select
from sqlalchemy.orm import aliased

from zucai.models import Match, Team
from zucai.national_team_scope import jc_national_competitions, senior_competitions
from zucai.nations import SENIOR_CATEGORY, senior_approval, senior_approval_records
from zucai.sources.apif_aliases import binding_scope_allows
from zucai.sources.fd_counterpart import CounterpartConflict

_NUMBER = re.compile(r"[1-9][0-9]*")


def _utc(value):
    value = datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("国家队同场核对需要明确时区的开球时间")
    return value.astimezone(UTC)


def compatible_national_league(jc, apif):
    # The lottery sells every World Cup qualifier under one label.
    return apif in senior_competitions().values() and (
        jc in {"国际赛", apif} or (jc == "世预赛" and apif.startswith("世预赛"))
    )


def current_national_pair(jc, apif, *, sides=("home_team_id", "away_team_id"), fixtures=()):
    """Verify the saved pointer still identifies the same kickoff and oriented teams."""
    if not (
        apif
        and jc.get("source") == "jc"
        and apif.get("source") == "apif"
        and re.fullmatch(r"apif:[1-9][0-9]*", apif["match_id"])
        and jc.get("counterpart_id") == apif["match_id"]
        and compatible_national_league(jc["league"], apif["league"])
        and all(jc.get(key) is not None and jc[key] == apif.get(key) for key in sides)
        and _utc(jc["kickoff_utc"]) == _utc(apif["kickoff_utc"])
        and apif.get("status") != "cancelled"
    ):
        return False
    leagues = senior_competitions().values()
    pair = {apif[side] for side in sides}
    kickoff = _utc(apif["kickoff_utc"])
    return not any(
        row["match_id"] != apif["match_id"]
        and row["source"] == "apif"
        and row["league"] in leagues
        and row.get("status") != "cancelled"
        and {row.get(side) for side in sides} == pair
        and _utc(row["kickoff_utc"]) == kickoff
        for row in fixtures
    )


def provider_number(name, aliases, league):
    """An exact ID in a provisional name or the known competition's binding."""
    prefix = f"apif:{league}:team:"
    values = [label[len(prefix) :] for label in aliases or () if label.startswith(prefix)]
    if name.startswith("apif:team:"):
        values.append(name.removeprefix("apif:team:"))
    return values[0] if len(values) == 1 and _NUMBER.fullmatch(values[0]) else None


def national_jc_candidate(session, game):
    """Require identical UTC kickoff, oriented IDs and an uncontested JC/API pair."""
    if game.status == "cancelled" or game.source != "apif":
        return None
    pair = game.home_team_id, game.away_team_id
    same_instant = Match.kickoff_utc == game.kickoff_utc
    shared_team = or_(Match.home_team_id.in_(pair), Match.away_team_id.in_(pair))
    choices = list(
        session.scalars(
            select(Match)
            .where(
                Match.source == "jc",
                Match.league.in_(jc_national_competitions()),
                Match.status != "cancelled",
                same_instant,
                shared_team,
            )
            .order_by(Match.match_id)
        )
    )
    claims = list(
        session.scalars(
            select(Match.match_id)
            .where(Match.counterpart_id == game.match_id)
            .order_by(Match.match_id)
        )
    )
    if not choices and not claims:
        return None
    ids = [m.match_id for m in choices]
    if len(choices) != 1:
        raise CounterpartConflict("国家队赛事同一时刻的竞彩候选缺失或不唯一", ids or claims)
    (target,) = choices
    if (target.home_team_id, target.away_team_id) != pair or not compatible_national_league(
        target.league, game.league
    ):
        raise CounterpartConflict("国家队竞彩候选的主客或赛事不一致", ids)
    if (
        game.counterpart_id is not None
        or target.counterpart_id not in (None, game.match_id)
        or (claims and claims != ids)
        or session.scalar(select(Match.match_id).where(Match.counterpart_id == target.match_id))
    ):
        raise CounterpartConflict("国家队同场编号已被其他比赛声明", ids + claims)
    teams = [session.get(Team, team_id) for team_id in pair]
    numbers = [provider_number(team.name, team.aliases, game.league) for team in teams]
    if None in numbers or numbers[0] == numbers[1]:
        raise CounterpartConflict("两侧国家队缺少唯一的已核实接口编号", ids)
    old_ids = dict(
        session.execute(
            select(Team.name, Team.id).where(
                Team.name.in_([f"apif:team:{number}" for number in numbers])
            )
        ).all()
    )
    team_ids = set(pair) | set(old_ids.values())
    rivals = list(
        session.scalars(
            select(Match.match_id)
            .where(
                Match.source == "apif",
                Match.match_id != game.match_id,
                Match.league.in_(senior_competitions().values()),
                Match.status != "cancelled",
                same_instant,
                or_(Match.home_team_id.in_(team_ids), Match.away_team_id.in_(team_ids)),
            )
            .order_by(Match.match_id)
        )
    )
    if rivals:
        raise CounterpartConflict("国家队同一时刻存在其他接口比赛，不能唯一对应", rivals)
    return target


def link_late_national_sales(database, observed):
    """A later JC row may use an already stored binding. Only its pointer is written."""
    if not senior_approval_records()[0]:
        return None
    from zucai.db import get_engine, session_scope
    from zucai.sources.apif_command import ALIASES
    from zucai.sources.apif_ingest import _Teams
    from zucai.sources.apif_national_identity import (
        conflicting_national_ids,
        scoped_national_aliases,
    )
    from zucai.sources.jc_counterpart import _write_audit

    source = ALIASES.read_bytes()
    aliases, national = scoped_national_aliases(json.loads(source), sha256(source).hexdigest())
    new = {(league, key) for league, key in national if senior_approval(aliases[league][key])}
    if not new:
        return None
    report, audit = {"linked": 0, "unresolved": []}, []
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            jc = aliased(Match)
            games = list(
                session.scalars(
                    select(Match)
                    .where(
                        Match.source == "apif",
                        Match.league.in_({league for league, _ in new}),
                        Match.kickoff_utc > _utc(observed),
                        Match.status == "scheduled",
                        select(jc.match_id)
                        .where(
                            jc.source == "jc",
                            jc.counterpart_id.is_(None),
                            jc.status == "scheduled",
                            jc.league.in_(jc_national_competitions()),
                            jc.kickoff_utc == Match.kickoff_utc,
                            jc.home_team_id == Match.home_team_id,
                            jc.away_team_id == Match.away_team_id,
                        )
                        .exists(),
                    )
                    .order_by(Match.match_id)
                )
            )
            if not games:
                return report
            teams = _Teams(session, aliases)
            conflicts = conflicting_national_ids(session, national)
            for game in games:
                pair = [session.get(Team, key) for key in (game.home_team_id, game.away_team_id)]
                numbers = [provider_number(team.name, team.aliases, game.league) for team in pair]
                if None in numbers or not any((game.league, key) in new for key in numbers):
                    continue
                try:
                    _require_existing_bindings(
                        session, teams, aliases, national, conflicts, game, pair, numbers
                    )
                    target = national_jc_candidate(session, game)
                except ValueError as exc:
                    report["unresolved"].append(
                        {"apif_match_id": game.match_id, "reason": str(exc)}
                    )
                    continue
                if target is None or target.counterpart_id is not None:
                    continue
                target.counterpart_id = game.match_id
                report["linked"] += 1
                audit.append(
                    {
                        "api_id": game.match_id,
                        "jc_id": target.match_id,
                        "league": game.league,
                        "api_kickoff_utc": game.kickoff_utc,
                        "jc_kickoff_utc": target.kickoff_utc,
                        "outcome": "linked",
                        "reason": "t156_national_late_jc",
                        "candidates": [target.match_id],
                    }
                )
            if audit:
                session.flush()
                _write_audit(Path(database).parent / "state/audit/jc_relink.csv", audit)
    finally:
        engine.dispose()
    return report


def _require_existing_bindings(session, teams, aliases, national, conflicts, game, pair, numbers):
    from zucai.sources.apif_national_identity import validate_national_binding

    for team, key in zip(pair, numbers, strict=True):
        league = game.league
        entry = aliases.get(league, {}).get(key, {})
        if (
            (league, key) not in national
            or (league, key) in teams.collisions
            or entry.get("canonical") != team.name
            or entry["binding_scope"]["category"] != SENIOR_CATEGORY
            or f"apif:{league}:team:{key}" not in team.aliases
            or not binding_scope_allows(entry, league, kickoff_utc=game.kickoff_utc)
        ):
            raise ValueError("两侧国家队尚未存有该赛事的有效球队对应")
        validate_national_binding(teams, key, entry, conflicts, session=session)


def national_witnesses(database):
    """Show observed time-and-score coincidences, with no authority to bind a team."""
    database = Path(database).resolve(strict=True)
    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        teams = {
            row["id"]: (row["name"], json.loads(row["aliases"]))
            for row in db.execute("SELECT id, name, aliases FROM teams")
        }
        claimed_api_ids = {
            row[0]
            for row in db.execute(
                "SELECT DISTINCT counterpart_id FROM matches WHERE counterpart_id LIKE 'apif:%'"
            )
        }
        rows = db.execute(
            """
            SELECT m.match_id,m.source,m.league,m.kickoff_utc,m.home_team_id,m.away_team_id,
                   m.counterpart_id,r.home_goals,r.away_goals
            FROM matches m JOIN results r USING (match_id)
            WHERE m.source IN ('jc','apif') AND m.status='finished'
            ORDER BY m.kickoff_utc,m.match_id
            """
        )
        scopes = {"jc": jc_national_competitions(), "apif": set(senior_competitions().values())}
        matches = defaultdict(lambda: defaultdict(list))
        skipped_linked = dict.fromkeys(scopes, 0)
        for row in rows:
            source = row["source"]
            if row["league"] not in scopes[source]:
                continue
            if source == "jc":
                linked = row["counterpart_id"] is not None
            else:
                linked = row["match_id"] in claimed_api_ids
            if linked:
                skipped_linked[source] += 1
                continue
            stamp = _utc(row["kickoff_utc"])
            matches[stamp, row["home_goals"], row["away_goals"]][source].append(row)

    witnesses, ambiguous = [], []
    for (stamp, home, away), sources in sorted(matches.items()):
        jc, apif = sources.get("jc", []), sources.get("apif", [])
        if not jc or not apif:
            continue
        evidence = {"kickoff_utc": stamp.isoformat(), "score": [home, away]}
        if len(jc) != 1 or len(apif) != 1:
            ambiguous.append(
                {
                    **evidence,
                    "jc_match_ids": [row["match_id"] for row in jc],
                    "apif_match_ids": [row["match_id"] for row in apif],
                }
            )
            continue
        jc_match, apif_match = jc[0], apif[0]
        if not compatible_national_league(jc_match["league"], apif_match["league"]):
            continue
        for side in ("home", "away"):
            key = f"{side}_team_id"
            name, aliases = teams[apif_match[key]]
            evidence[side] = {
                "jc_name": teams[jc_match[key]][0],
                "apif_name": name,
                "provider_team_id": provider_number(name, aliases, apif_match["league"]),
            }
        if all(evidence[side]["provider_team_id"] for side in ("home", "away")) and (
            evidence["home"]["provider_team_id"] != evidence["away"]["provider_team_id"]
        ):
            witnesses.append(
                {
                    **evidence,
                    "jc_match_id": jc_match["match_id"],
                    "jc_league": jc_match["league"],
                    "apif_match_id": apif_match["match_id"],
                    "apif_league": apif_match["league"],
                }
            )
    return {"witnesses": witnesses, "ambiguous": ambiguous, "skipped_linked": skipped_linked}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    args = parser.parse_args(argv)
    sys.stdout.write(json.dumps(national_witnesses(args.db), ensure_ascii=False, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
