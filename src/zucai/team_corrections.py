"""Follow a provider's corrected team in matches that already carry direct technical rows.

Only reviewed decisions are applied. Raw answers, raw values, row IDs and versions stay.
"""

import csv
import json
import re
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from zucai.sources.football_data import CONFIG_ROOT
from zucai.stats_direct import DIRECT_PARSER_SUFFIX, stored_teams
from zucai.stats_schedule import record
from zucai.stats_schema import STATS_COLUMNS

SIDES = ("home", "away")
TABLES = ("match_stats", "match_events", "match_lineups")
_COLUMNS = ("team_id", "provider_team_id")
_POSITIONS = {
    table: {
        key: STATS_COLUMNS[table].index(key)
        for key in (
            "provider",
            "provider_fixture_id",
            "parser_version",
            "match_id",
            "side",
            *_COLUMNS,
        )
    }
    for table in TABLES
}


def read_decisions(path=CONFIG_ROOT / "team_corrections.json"):
    """Only the approved file authorizes a change. Reviewers verify the cited original."""
    rows = json.loads(path.read_bytes())
    if not isinstance(rows, list):
        raise ValueError("换队清单须为列表")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not all(
            isinstance(row.get(k), str) and row[k].strip()
            for k in ("match_id", "location", "sha256", "captured_utc", "reason")
        ):
            raise ValueError("换队清单缺少比赛或凭据")
        if (
            not re.fullmatch("[0-9a-f]{64}", row["sha256"])
            or datetime.fromisoformat(row["captured_utc"]).utcoffset() is None
            or row["match_id"] in seen
            or any(
                not isinstance(pair, list)
                or len(pair) != 2
                or not all(type(n) is int and n > 0 for n in pair)
                or pair[0] == pair[1]
                for pair in (row.get("old"), row.get("new"))
            )
            or row["old"] == row["new"]
        ):
            raise ValueError("换队清单凭据、主客编号无效或比赛重复")
        seen.add(row["match_id"])
    return rows


@dataclass(frozen=True)
class TeamCorrections:
    """The two-column changes this run made to rows of earlier snapshots."""

    changes: Mapping[tuple[str, str], tuple[tuple[int, int], tuple[int, int]]]
    skipped: Mapping[str, str]

    def corrected(self, table, row):
        pos = _POSITIONS.get(table)
        if not pos or row[pos["provider"]] != "apif":
            return None
        old, new = self.changes.get((row[pos["match_id"]], row[pos["side"]]), (None, None))
        if (
            old is None
            or tuple(row[pos[key]] for key in _COLUMNS) != old
            or f"apif:{row[pos['provider_fixture_id']]}" != row[pos["match_id"]]
            or f"{DIRECT_PARSER_SUFFIX}:" not in (row[pos["parser_version"]] or "")
        ):
            return None
        row = list(row)
        for key, value in zip(_COLUMNS, new, strict=True):
            row[pos[key]] = value
        return row

    def audit(self, state, run_id, decisions):
        if not self.changes:
            return
        path = state / "audit/apif_team_corrections.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            if not stream.tell():
                writer.writerow(
                    ("run_id", "match_id", "old_home", "old_away", "new_home", "new_away", "sha256")
                )
            for row in decisions:
                key = row["match_id"]
                if any((key, side) in self.changes for side in SIDES):
                    writer.writerow((run_id, key, *row["old"], *row["new"], row.get("sha256", "")))


def _owner(teams, league, number):
    """The one stored team that already owns this provider number in this competition."""
    owners = [team for team in teams.teams if teams.provider_id(team, league) == number]
    if len(owners) != 1:
        raise ValueError(f"接口编号 {number} 在库里对上 {len(owners)} 支队")
    return owners[0]


def _correct(db, teams, decision):
    match, old, new = decision["match_id"], tuple(decision["old"]), tuple(decision["new"])
    found = db.execute(
        "SELECT source,league,home_team_id,away_team_id FROM matches WHERE match_id=?", (match,)
    ).fetchone()
    if found is None or found[0] != "apif" or not re.fullmatch(r"apif:[1-9][0-9]*", match):
        raise ValueError(f"{match} 不是接口自己的比赛")
    _, league, *rows = found
    numbers = teams.sides(*rows, league)
    if numbers == new:
        return {}  # Applied by an earlier run.
    if numbers != old:
        raise ValueError(f"{match} 库里现在的编号是 {numbers}，和清单不符")
    swap, sides = new == old[::-1], [pos for pos in (0, 1) if old[pos] != new[pos]]
    if not swap and len(sides) != 1:
        raise ValueError(f"{match} 只支持换一边的球队，或者主客对调")
    fixture = match.removeprefix("apif:")
    for table, where, key in (
        ("apif_fixture_index", "provider_fixture_id=? OR match_id=?", (fixture, match)),
        ("match_injuries", "provider_fixture_id=? OR match_id=?", (fixture, match)),
        ("result_source_links", "provider_match_id=? OR counterpart_id=?", (match, match)),
        ("result_source_identities", "match_id=?", (match,)),
        *((table, "match_id=?", (match,)) for table in TABLES if swap),
    ):
        if db.execute(f"SELECT 1 FROM {table} WHERE {where} LIMIT 1", key).fetchone():
            raise ValueError(f"{match} 在 {table} 里还有行，这一步不改")
    changes, teams_now = {}, list(rows)
    for pos in sides:
        side = SIDES[pos]
        target = rows[1 - pos] if swap else _owner(teams, league, new[pos])
        before, after = (rows[pos], old[pos]), (target, new[pos])
        for table in TABLES:
            other = db.execute(
                f"SELECT count(*) FROM {table} WHERE match_id=? AND side=? AND NOT ("
                "provider IS 'apif' AND provider_fixture_id IS ? "
                "AND team_id IS ? AND provider_team_id IS ? "
                f"AND instr(coalesce(parser_version,''),'{DIRECT_PARSER_SUFFIX}:')>0)",
                (match, side, fixture, *before),
            ).fetchone()[0]
            if other:
                raise ValueError(f"{match} 的 {table} 有 {other} 行不是这个编号存的")
            db.execute(
                f"UPDATE {table} SET team_id=?,provider_team_id=? WHERE match_id=? AND side=?",
                (*after, match, side),
            )
        teams_now[pos] = target
        changes[match, side] = before, after
    db.execute(
        "UPDATE matches SET home_team_id=?,away_team_id=? WHERE match_id=?", (*teams_now, match)
    )
    return changes


def correct_teams(database, decisions, *, cursor, now):
    """Change the match, its rows and its queue together; the caller saves them together.

    A decision that no longer fits is reported and leaves its match alone.
    """
    changes, skipped = {}, {}
    with sqlite3.connect(database) as db:
        db.execute("PRAGMA foreign_keys=ON")
        teams = stored_teams(db.execute("SELECT id,name,aliases FROM teams"))
        db.execute("BEGIN IMMEDIATE")
        for decision in decisions:
            db.execute("SAVEPOINT decision")
            try:
                changes.update(_correct(db, teams, decision))
            except (ValueError, sqlite3.IntegrityError) as exc:
                db.execute("ROLLBACK TO decision")
                skipped[decision["match_id"]] = str(exc)
            db.execute("RELEASE decision")
    fixtures = {match.removeprefix("apif:") for match, _ in changes}
    for entry in list(cursor["records"].values()):
        if entry["unit"].get("fixture_id") in fixtures:
            record(cursor, entry["unit"], "pending", now, reason="TEAM_CORRECTED")
    return TeamCorrections(changes, skipped)
