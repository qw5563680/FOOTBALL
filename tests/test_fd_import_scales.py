"""A weekly football-data file reads the team and match tables once, however many rows it has."""

import csv
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import event, select
from sqlalchemy.engine import Engine

from test_fd_ingest import DELAY, SEEN, WHEN, aliases, sample
from test_fd_ingest import fd_db as fd_db
from test_fd_stats_links import formal, mutate, save_raw
from test_fd_stats_links import ingest as ingest_statistics
from test_fd_stats_links import setup as setup
from zucai import fd_stats_links
from zucai.db import get_engine, session_scope
from zucai.models import Match, Team
from zucai.sources import fd_ingest
from zucai.sources.fd_counterpart import CounterpartConflict


@contextmanager
def whole_table_reads():
    """Count statements that read every team or every match."""
    seen = []

    def note(connection, cursor, statement, *rest):
        if re.search(r"FROM (teams|matches)\s*$", statement):
            seen.append(statement)

    event.listen(Engine, "before_cursor_execute", note)
    try:
        yield seen
    finally:
        event.remove(Engine, "before_cursor_execute", note)


def import_results(session, games, mapping):
    leagues = {"E0": {"league": "英超"}, "E1": {"league": "英冠"}}
    return fd_ingest.import_fd_games(
        session, games, seen=SEEN, assume=DELAY, aliases=mapping, leagues=leagues
    )


def test_result_import_reads_the_teams_once_per_file(fd_db):
    reads = []
    with session_scope(fd_db) as session:
        for first, count in ((0, 2), (2, 6)):
            games = [
                sample(kickoff_utc=WHEN + timedelta(days=7 * n))
                for n in range(first, first + count)
            ]
            with whole_table_reads() as seen:
                assert import_results(session, games, aliases())["inserted"] == count
            reads.append(len(seen))
    assert reads[0] == reads[1]


def test_new_team_and_alias_only_match_do_not_rescan_teams(fd_db):
    mapping = aliases()
    mapping["英超"]["Home FC"]["canonical"] = "主方别称"
    mapping["英超"]["Away"]["canonical"] = "新客方"
    games = [sample(), sample(kickoff_utc=WHEN + timedelta(days=7))]
    with session_scope(fd_db) as session:
        home = session.scalar(select(Team).where(Team.name == "主方"))
        home.aliases.append("主方别称 FC")
        with whole_table_reads() as seen:
            assert import_results(session, games, mapping)["inserted"] == 2
        assert len(seen) == 1
        away = session.scalar(select(Team).where(Team.name == "新客方"))
        assert home.aliases == ["主方别称 FC", "主方别称", "Home FC"]
        assert away.aliases == ["Away"]
        assert {(m.home_team_id, m.away_team_id) for m in session.scalars(select(Match))} == {
            (home.id, away.id)
        }
    with Path("data/unmatched_teams.csv").open(encoding="utf-8", newline="") as audit:
        assert [(row["source"], row["raw_name"]) for row in csv.DictReader(audit)] == [
            ("fd", "新客方")
        ]


@pytest.mark.parametrize("first_row", ["kept", "rejected", "conflict"])
def test_spelling_belongs_to_the_team_that_kept_it(fd_db, monkeypatch, first_row):
    # Both leagues write "Home FC", for two different teams.
    mapping = aliases()
    mapping["英冠"] = {
        "Home FC": {"canonical": "另一方", "status": "approved"},
        "Away": {"canonical": "客方", "status": "approved"},
    }
    games = [sample(), sample(div_code="E1", kickoff_utc=WHEN + timedelta(days=7))]
    real = fd_ingest.apif_candidate

    def conflict(session, match, **known):
        if match.league == "英超":
            raise CounterpartConflict("合成冲突", [])
        return real(session, match, **known)

    if first_row == "conflict":
        monkeypatch.setattr(fd_ingest, "apif_candidate", conflict)
    with session_scope(fd_db) as session:
        if first_row == "rejected":
            session.connection().exec_driver_sql(
                "CREATE TRIGGER reject_one BEFORE INSERT ON results "
                "WHEN NEW.match_id LIKE 'fd:E0:%' "
                "BEGIN SELECT RAISE(ABORT, 'fixture rejection'); END"
            )
        result = import_results(session, games, mapping)
        owners = [t.name for t in session.scalars(select(Team)) if "Home FC" in t.aliases]
    assert result["inserted"] == 1
    assert owners == ["主方" if first_row == "kept" else "另一方"]
    if first_row == "conflict":
        assert result["suspected_duplicates"] == 1 and result["rejected_rows"] == 0
    else:
        reason = {"kept": "全局别名指向另一球队", "rejected": "fixture rejection"}[first_row]
        assert [reason in row["reason"] for row in result["rejected"]] == [True]


def test_team_added_by_a_rejected_row_is_forgotten(fd_db):
    mapping = aliases()
    mapping["英超"]["Home FC"]["canonical"] = "新方"
    with session_scope(fd_db) as session:
        session.connection().exec_driver_sql(
            "CREATE TRIGGER reject_one BEFORE INSERT ON results "
            "WHEN NEW.match_id LIKE '%:20260901:%' "
            "BEGIN SELECT RAISE(ABORT, 'fixture rejection'); END"
        )
        games = [sample(), sample(kickoff_utc=WHEN + timedelta(days=7))]
        result = import_results(session, games, mapping)
        assert result["inserted"] == result["rejected_rows"] == 1
        added = session.scalars(select(Team).where(Team.name == "新方")).all()
        assert [t.id for t in added] == [session.scalar(select(Match)).home_team_id]


@pytest.mark.parametrize("name", ["主方", "主方 FC"])
def test_spelling_of_two_teams_is_refused(fd_db, name):
    with session_scope(fd_db) as session:
        other = session.scalar(select(Team).where(Team.name == "另一方"))
        other.aliases.append(name)
        result = import_results(session, [sample()], aliases())
        assert result["inserted"] == 0 and result["rejected_rows"] == 1
        assert "规范队名存在歧义：主方" in result["rejected"][0]["reason"]


def test_team_added_by_an_earlier_row_counts_for_later_ones(fd_db):
    mapping = {"英冠": {"Second": {"canonical": "First", "status": "approved"}}}
    games = [
        sample(home_raw="First"),
        sample(div_code="E1", home_raw="Second", kickoff_utc=WHEN + timedelta(days=7)),
    ]
    with session_scope(fd_db) as session:
        other = session.scalar(select(Team).where(Team.name == "另一方"))
        other.aliases.append("First")
        result = import_results(session, games, mapping)
        assert result["inserted"] == result["rejected_rows"] == 1
        assert "规范队名存在歧义：First" in result["rejected"][0]["reason"]


def test_unreadable_spelling_refuses_every_row(fd_db):
    with session_scope(fd_db) as session:
        other = session.scalar(select(Team).where(Team.name == "另一方"))
        other.aliases.append("FC")
        games = [sample(), sample(kickoff_utc=WHEN + timedelta(days=7))]
        result = import_results(session, games, aliases())
        assert result["inserted"] == 0
        assert [row["reason"] for row in result["rejected"]] == ["队名不能为空"] * 2


@pytest.fixture
def statistics(setup, tmp_path):
    """Eight lottery matches, their football-data rows and the approved names."""
    database, raw, path = setup
    header, row = raw.read_bytes().decode().splitlines()[:2]
    names, rows = {"英超": {}}, []
    engine = get_engine(database)
    with session_scope(engine) as session:
        session.query(Match).delete()
        for n in range(8):
            home, away = 10 + 2 * n, 11 + 2 * n
            session.add_all(
                [
                    Team(id=home, name=f"主{n}", aliases=[f"主{n} FC"] * (n % 2)),
                    Team(id=away, name=f"客{n}", aliases=[f"别名{n}"]),
                ]
            )
            session.flush()
            session.add(
                Match(
                    match_id=f"jc:{n}",
                    source="jc",
                    league="英超",
                    home_team_id=home,
                    away_team_id=away,
                    kickoff_utc="2024-10-01T19:00:00Z",
                    status="finished",
                )
            )
            names["英超"] |= {f"Home{n}": formal(f"主{n}"), f"Away{n}": formal(f"别名{n}")}
            rows.append(row.replace("Home,Away", f"Home{n},Away{n}"))
    engine.dispose()
    path.write_text(json.dumps(names))

    def run(count, **change):
        text = "\n".join([header, *rows[:count]]) + "\n"
        return ingest_statistics((database, save_raw(tmp_path, text.encode(), **change), path))

    return database, run


def test_statistics_import_reads_teams_and_matches_once_per_file(statistics):
    _, run = statistics
    with whole_table_reads() as initial:
        assert run(8)["inserted"] == 8 * 16
    assert sum("FROM teams" in query for query in initial) == 1
    assert sum("FROM matches" in query for query in initial) == 1
    reads = []
    for day, count in ((5, 2), (6, 8)):
        with whole_table_reads() as seen:
            assert run(count, capture=f"2026-11-0{day}T12:00:00Z")["rejected"] == 0
        reads.append(len(seen))
    assert reads[0] == reads[1]


def test_link_check_spells_each_team_once(statistics, monkeypatch):
    database, run = statistics
    run(8)
    calls = []
    real = fd_stats_links.normalize_team

    def count(name):
        calls.append(name)
        return real(name)

    monkeypatch.setattr(fd_stats_links, "normalize_team", count)
    seen = []
    for left in (8, 2):
        mutate(
            database,
            "DELETE FROM fd_stats_links WHERE rowid NOT IN "
            "(SELECT rowid FROM fd_stats_links ORDER BY rowid LIMIT ?)",
            (left,),
        )
        calls.clear()
        with sqlite3.connect(database) as db:
            assert len(fd_stats_links.validate_fd_links(db)) == left
            teams = db.execute("SELECT COUNT(*) FROM teams").fetchone()[0]
        seen.append(len(calls))
    # Six more links may cost a few spellings each, not another pass over every team.
    assert seen[0] - seen[1] < 2 * teams
