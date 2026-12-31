"""The provider corrected one team of matches that already carry direct technical rows."""

import csv
import json
import sqlite3
from copy import deepcopy
from datetime import timedelta

import pytest
import responses

from test_stats_batch import NOW
from test_stats_batch import batch as batch
from test_stats_direct_period import direct_batch as direct_batch
from zucai import stats_rows
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.db import get_engine, session_scope
from zucai.models import Match, Team
from zucai.sources.api_football import API
from zucai.stats_batch import collect_batch
from zucai.stats_period_queue import unknown_direct_periods
from zucai.stats_rows import restore_rows
from zucai.stats_schedule import plan
from zucai.stats_scope import DETAILS
from zucai.stats_tail import TailBudget

OLD, NEW = 21137, 3463
LIST = [dict(match_id=f"apif:{n}", old=[1, OLD], new=[1, NEW]) for n in (201, 204, 205)]
TABLES = ("match_stats", "match_events", "match_lineups")


def _answer(sample, ids, away, details, status):
    data = deepcopy(sample)
    data["response"] = [row for row in data["response"] if str(row["fixture"]["id"]) in ids]
    for row in data["response"]:
        row["teams"]["away"]["id"] = away
        row["fixture"]["status"]["short"] = status or row["fixture"]["status"]["short"]
        for item in (x for key in DETAILS for x in row[key]):
            if item["team"]["id"] == 2:
                item["team"]["id"] = details
    data.update(parameters={"ids": "-".join(ids)}, results=len(data["response"]))
    return data


def _collect(database, box, now, *, away, details, status=None, corrections=(), **mode):
    archive, release, client, sample = box
    asked = []

    def reply(request):
        ids = request.params["ids"].split("-")
        asked.extend(ids)
        return 200, {}, json.dumps(_answer(sample, ids, away, details, status))

    client.clock[0] = now
    with responses.RequestsMock(assert_all_requests_are_fired=False) as http:
        http.add_callback(responses.GET, API + "/fixtures", callback=reply)
        report = collect_batch(
            database,
            archive,
            plan("2", "2025", ",".join(DETAILS), now),
            release=release,
            run_id=now.strftime("run-%H"),
            now=now,
            daily=True,
            client_factory=client,
            fixture_batch_charge=1,
            team_corrections=corrections,
            **mode,
        )
    return report, sorted(asked)


@pytest.fixture
def renumbered(direct_batch, tmp_path):
    """December: the fixture named the old number while its details used the new one."""
    (database, archive, release, client), sample = direct_batch
    engine = get_engine(database)
    with session_scope(engine) as session:
        team = session.get(Team, 2)
        team.name, team.aliases = f"apif:team:{OLD}", []
        session.add(Team(name=f"apif:team:{NEW}", aliases=[]))
        session.add(  # Not played yet: nothing but the match itself names the old team.
            Match(
                match_id="apif:205",
                source="apif",
                league="欧冠",
                home_team_id=1,
                away_team_id=2,
                kickoff_utc=NOW + timedelta(days=9),
                status="scheduled",
            )
        )
    engine.dispose()
    export_feeds(database, archive, NOW.date(), "temporary")
    box = archive, release, client, sample
    _collect(database, box, NOW, away=OLD, details=NEW)
    stored = _rows(box, tmp_path / "before/feeds.db")
    assert {row[2:4] for row in stored["match_stats"] if row[1] == "away"} == {(2, OLD)}
    assert not any(row[1] == "away" for row in stored["match_events"])
    return box


def _rows(box, path):
    archive, release, *_ = box
    restore_feeds(archive, path)
    restore_rows(path, archive, release=release)
    with sqlite3.connect(path) as db:
        return {
            table: db.execute(
                "SELECT match_id,side,team_id,provider_team_id,record_key,version,raw_value,id "
                f"FROM {table} WHERE match_id IN ('apif:201','apif:204') ORDER BY id"
            ).fetchall()
            for table in TABLES
        }


@pytest.mark.parametrize("tail", [False, True])
def test_match_rows_and_queue_follow_the_corrected_team(renumbered, tmp_path, tail):
    def mode(now):
        budget = TailBudget(now, lambda: False)
        return dict(phase="tail", tail_budget=budget) if tail else {}

    before = _rows(renumbered, tmp_path / "a/feeds.db")
    assert unknown_direct_periods(tmp_path / "a/feeds.db")["statistics"] == 1
    path, now = tmp_path / "tail/feeds.db", NOW + timedelta(hours=5)
    restore_feeds(renumbered[0], path)
    answers = dict(away=NEW, details=NEW, status="FT", corrections=LIST)
    report, asked = _collect(path, renumbered, now, **answers, **mode(now))
    assert not report.get("archive_failed"), report
    assert report["team_corrections"] == dict(changed=[r["match_id"] for r in LIST], skipped={})
    audit = renumbered[0] / "state/audit/apif_team_corrections.csv"
    evidence = audit.read_bytes()
    records = list(csv.DictReader(evidence.decode().splitlines()))
    assert [(row["match_id"], row["old_away"], row["new_away"]) for row in records] == [
        (r["match_id"], str(OLD), str(NEW)) for r in LIST
    ]
    assert {"201", "204"} <= set(asked)
    after = _rows(renumbered, tmp_path / "b/feeds.db")
    for table in TABLES:
        new = {row[-1]: row for row in after[table]}
        for row in before[table]:  # Every earlier row keeps its ID, version and raw value.
            team = (3, NEW) if row[1] == "away" else row[2:4]
            assert new[row[-1]] == (*row[:2], *team, *row[4:])
        assert {row[2:4] for row in after[table] if row[1] == "away"} == {(3, NEW)}
    remaining = unknown_direct_periods(tmp_path / "b/feeds.db")
    assert remaining["statistics"] == remaining["events"] == 0
    with sqlite3.connect(tmp_path / "b/feeds.db") as db:
        teams = "SELECT match_id,home_team_id,away_team_id FROM matches WHERE source='apif'"
        assert db.execute(teams + " ORDER BY match_id").fetchall() == [
            ("apif:201", 1, 3),
            ("apif:202", 1, 2),
            ("apif:203", 1, 2),
            ("apif:204", 1, 3),
            ("apif:205", 1, 3),
        ]

    path, now = tmp_path / "again/feeds.db", NOW + timedelta(hours=9)
    restore_feeds(renumbered[0], path)
    _, asked = _collect(path, renumbered, now, **answers, **mode(now))
    assert not {"201", "204"} & set(asked)
    assert audit.read_bytes() == evidence
    assert _rows(renumbered, tmp_path / "c/feeds.db") == after


def test_publication_still_refuses_a_change_without_the_list(renumbered, tmp_path, monkeypatch):
    publish = stats_rows.publish_rows
    monkeypatch.setattr(
        "zucai.stats_batch.publish_rows",
        lambda *args, team_corrections=None, **kwargs: publish(*args, **kwargs),
    )
    tail = tmp_path / "tail/feeds.db"
    restore_feeds(renumbered[0], tail)
    before = _rows(renumbered, tmp_path / "a/feeds.db")
    now = NOW + timedelta(hours=5)
    report, _ = _collect(tail, renumbered, now, away=NEW, details=NEW, corrections=LIST)
    assert report["archive_failed"]
    assert _rows(renumbered, tmp_path / "b/feeds.db") == before


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (dict(old=[1, 99]), "和清单不符"),
        (dict(new=[1, 99]), "对上 0 支队"),
        (dict(new=[NEW, 1]), "只支持换一边"),
        (dict(new=[OLD, 1]), "match_stats 里还有行"),
        (dict(match_id="jc:1"), "不是接口自己的比赛"),
    ],
)
def test_a_decision_that_does_not_fit_leaves_only_its_match(renumbered, tmp_path, change, message):
    tail = tmp_path / "tail/feeds.db"
    restore_feeds(renumbered[0], tail)
    decision = dict(LIST[1], **change)
    now = NOW + timedelta(hours=5)
    report, _ = _collect(
        tail, renumbered, now, away=NEW, details=NEW, corrections=[LIST[0], decision]
    )
    assert not report.get("archive_failed"), report
    assert report["team_corrections"]["changed"] == ["apif:201"]
    assert message in report["team_corrections"]["skipped"].pop(decision["match_id"])
    assert not report["team_corrections"]["skipped"]
    away = {row[:4] for row in _rows(renumbered, tmp_path / "b/feeds.db")["match_stats"]}
    assert {row for row in away if row[1] == "away"} == {
        ("apif:201", "away", 3, NEW),
        ("apif:204", "away", 2, OLD),
    }


def test_sides_swap_only_while_no_technical_rows_are_stored(renumbered, tmp_path):
    path, now = tmp_path / "tail/feeds.db", NOW + timedelta(hours=5)
    restore_feeds(renumbered[0], path)
    swap = [dict(match_id="apif:205", old=[1, OLD], new=[OLD, 1])]
    report, _ = _collect(path, renumbered, now, away=OLD, details=NEW, corrections=swap)
    assert not report.get("archive_failed"), report
    assert report["team_corrections"] == dict(changed=["apif:205"], skipped={})
    _rows(renumbered, tmp_path / "b/feeds.db")
    with sqlite3.connect(tmp_path / "b/feeds.db") as db:
        sides = "SELECT home_team_id,away_team_id FROM matches WHERE match_id='apif:205'"
        assert db.execute(sides).fetchone() == (2, 1)


def test_approved_list_format_and_citations(tmp_path):
    from zucai.team_corrections import read_decisions

    decisions = read_decisions()
    assert len(decisions) == 8
    assert decisions[-1]["new"] == [97, 3196]
    valid = decisions[0]
    path = tmp_path / "list.json"
    for invalid in (
        [valid, valid],
        [dict(valid, sha256="g" * 64)],
        [dict(valid, sha256="a" * 63)],
        [dict(valid, new=valid["old"])],
        [dict(valid, location="")],
    ):
        path.write_text(json.dumps(invalid))
        with pytest.raises(ValueError, match="换队清单"):
            read_decisions(path)


@pytest.mark.parametrize(
    "block",
    [
        "apif_fixture_index",
        "match_injuries",
        "result_source_links",
        "result_source_identities",
        "ambiguous",
        "non_direct",
        "null_team",
    ],
)
def test_guarded_match_has_no_partial_writes(tmp_path, block):
    from zucai.team_corrections import correct_teams

    db = tmp_path / "guard.db"
    with sqlite3.connect(db) as conn:
        conn.executescript("""
            CREATE TABLE matches(match_id,source,league,home_team_id,away_team_id);
            INSERT INTO matches VALUES ('apif:8','apif','英甲',1,2),('apif:9','apif','英甲',1,2);
            CREATE TABLE teams(id,name,aliases);
            INSERT INTO teams VALUES
                (1,'apif:team:11','[]'),(2,'apif:team:22','[]'),(3,'apif:team:33','[]');
            CREATE TABLE apif_fixture_index(provider_fixture_id,match_id);
            CREATE TABLE match_injuries(provider_fixture_id,match_id);
            CREATE TABLE result_source_links(provider_match_id,counterpart_id);
            CREATE TABLE result_source_identities(match_id);
        """)
        for table in TABLES:
            conn.execute(
                f"CREATE TABLE {table}(match_id,provider,provider_fixture_id,"
                "side,team_id,provider_team_id,parser_version)"
            )
        if block == "ambiguous":
            conn.execute("""INSERT INTO teams VALUES (4,'另一个','["apif:英甲:team:33"]')""")
        elif block in {"non_direct", "null_team"}:
            conn.execute(
                "INSERT INTO match_stats VALUES "
                "('apif:8','apif','8','home',1,11,'v+t139-direct:2026')"
            )
            conn.execute(
                "INSERT INTO match_events VALUES ('apif:8','apif','8','home',1,?,?)",
                (
                    None if block == "null_team" else 11,
                    "v+t139-direct:2026" if block == "null_team" else "normal",
                ),
            )
        elif block == "result_source_links":
            conn.execute("INSERT INTO result_source_links VALUES ('apif:8','jc:1')")
        elif block == "result_source_identities":
            conn.execute("INSERT INTO result_source_identities VALUES ('apif:8')")
        else:
            conn.execute(f"INSERT INTO {block} VALUES ('999','apif:8')")
    decisions = [dict(match_id=f"apif:{n}", old=[11, 22], new=[33, 22]) for n in (8, 9)]
    report = correct_teams(db, decisions, cursor={"records": {}}, now=NOW)
    assert "apif:8" in report.skipped
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT home_team_id FROM matches ORDER BY match_id").fetchall() == [
            (1,),
            (1 if block == "ambiguous" else 3,),
        ]
        assert not conn.execute("SELECT * FROM match_stats WHERE team_id!=1").fetchall()
