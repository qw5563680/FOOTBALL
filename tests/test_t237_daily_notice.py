"""The current archive is sufficient to explain every daily name decision."""

import csv
import json
import sqlite3
from datetime import UTC, date, datetime, timedelta

import pytest

from test_t119_identity_guard import _stock
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.db import get_engine, init_db
from zucai.digest_display import _day
from zucai.digest_teams import SHOW_LINES, team_lines
from zucai.identity_daily import _FIELDS
from zucai.identity_review import DAILY_FILE, write_review
from zucai.sources.apif_reconcile import reconcile

TODAY = date(2026, 12, 19)
AT = datetime(2026, 12, 19, 8, tzinfo=UTC)


def _db(tmp_path):
    path = tmp_path / "data/feeds.db"
    engine = get_engine(path)
    init_db(engine)
    engine.dispose()
    return path


def _rows(db, name, fields, rows):
    path = db.parent / f"state/audit/{name}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(fields.split())
        writer.writerows(rows)


def _show(db, **kwargs):
    with sqlite3.connect(db) as s:
        s.execute(
            "INSERT INTO results(match_id,home_goals,away_goals,available_utc,"
            "available_source) SELECT match_id,0,0,'2026-12-19T00:00:00Z','captured' "
            "FROM matches WHERE status='finished'"
        )
    write_review(db, TODAY, **kwargs)
    archive = db.parent.parent / "archive"
    meta = export_feeds(db, archive, TODAY, "offline")
    return "\n".join(team_lines(archive, meta, AT))


def test_empty_daily_group(tmp_path):
    assert "今天没有新冒出来的队" in _show(_db(tmp_path))


def test_decisions_are_dated_once_and_only_new_teams_count(tmp_path, monkeypatch):
    db, path = _stock(tmp_path, monkeypatch, "荷甲", "荷兰杯")
    aliases = json.loads(path.read_bytes())
    text = _show(db, apif_aliases=aliases)
    assert "今天新冒出来 2 支队：程序自己认了 0 支，要你看 0 支，等数据 2 支" in text
    for word in ("合成甲", "合成乙", "荷兰杯", "9101", "9102", "轮次", "不用", "apif:9100"):
        assert word in text
    archive = tmp_path / "archive"
    fresh = tmp_path / "restored" / "data" / "copy.db"
    restore_feeds(archive, fresh)
    write_review(fresh, TODAY + timedelta(days=1), apif_aliases=aliases)
    restored = tmp_path / "restored-archive"
    meta = export_feeds(fresh, restored, TODAY + timedelta(days=1), "tomorrow")
    again = "\n".join(team_lines(restored, meta, AT + timedelta(days=1)))
    assert "今天没有新冒出来的队" in again and again.count("第 2 天") == 2


def test_auto_proof_has_league_and_witness_after_reconcile(tmp_path, monkeypatch):
    db, path = _stock(tmp_path, monkeypatch, "荷甲", "荷乙")
    aliases = json.loads(path.read_bytes())
    before = _show(db, apif_aliases=aliases)
    assert "程序自己认了 2 支" in before
    reconcile(db, "test")
    text = _show(db, apif_aliases=aliases)
    for word in ("程序自己认了 2 支", "荷甲", "荷乙", "合成乙", "9102", "apif:9100"):
        assert word in text
    audit = db.parent / "state/audit/apif_auto_teams.csv"
    records = list(csv.DictReader(audit.read_text().splitlines()))
    assert len(records) == 2
    assert all(r["first_seen"] == str(TODAY) and "apif:9100" in r["example"] for r in records)
    write_review(db, TODAY + timedelta(days=1), apif_aliases=aliases)
    assert list(csv.DictReader(audit.read_text().splitlines())) == records


@pytest.mark.parametrize("finished", [False, True])
def test_late_clash_visible_only_after_both_played(tmp_path, monkeypatch, finished):
    db, path = _stock(tmp_path, monkeypatch, "荷甲", "荷乙")
    reconcile(db, "test")
    with sqlite3.connect(db) as s:
        s.execute("UPDATE matches SET status='finished'")
        s.execute("insert into teams values (60,'又一队','[]')")
        s.execute(
            "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) SELECT 'apif:other','apif','荷甲',1,60,"
            "strftime('%Y-%m-%dT%H:%M:%SZ',kickoff_utc,'+20 hours'),? "
            "FROM matches WHERE match_id='apif:91002'",
            ("finished" if finished else "scheduled",),
        )
    note = _show(db, apif_aliases=json.loads(path.read_bytes()))
    assert "认过以后出现撞车" in (db.parent / "state/audit/apif_identity_review.csv").read_text()
    assert ("撞车" in note) == finished
    assert ("要你看 1 支" in note) == finished


@pytest.mark.parametrize("mode", ["same_minute", "late", "wrong_side", "held"])
def test_unapproved_jc_uses_same_minute_and_known_side_not_league(tmp_path, mode):
    db = _db(tmp_path)
    aliases = {
        "荷甲": {
            "10": dict(name="Town", canonical="甲队", status="auto_verified"),
            "11": dict(name="Rovers", canonical="老队", status="auto_verified"),
        }
    }
    with sqlite3.connect(db) as s:
        s.executemany(
            "insert into teams values(?,?,?)",
            [
                (1, "甲队", json.dumps(["apif:荷甲:team:10"])),
                (2, "新乙", "[]"),
                (3, "apif:team:12", "[]"),
                (4, "老队", "[]"),
            ],
        )
        s.execute(
            "insert into matches(match_id,source,league,home_team_id,away_team_id,"
            "kickoff_utc,status) values "
            "('jc:4','jc','杯赛',1,2,'2026-12-19T15:00:00Z','scheduled')"
        )
        if mode != "held":
            home, away = (3, 1) if mode == "wrong_side" else (1, 3)
            ko = "2026-12-19T15:01:00Z" if mode == "late" else "2026-12-19T15:00:29Z"
            s.execute(
                "insert into matches(match_id,source,league,home_team_id,away_team_id,"
                "kickoff_utc,status) values ('apif:8','apif','荷兰杯',?,?,?,'scheduled')",
                (home, away, ko),
            )
    if mode == "held":
        _rows(
            db,
            "apif_held_unbound",
            "league provider_match_id home_provider_id away_provider_id home away "
            "kickoff_utc status",
            [["荷兰杯", 8, 10, 12, "Town", "Rovers", "2026-12-19T15:00:50Z", "NS"]],
        )
    _rows(
        db,
        "apif_unmatched_teams",
        "league team_id english_name first_seen_utc",
        [["荷兰杯", 12, "Rovers", AT.isoformat()]],
    )
    text = _show(db, apif_aliases=aliases)
    if mode in {"late", "wrong_side"}:
        assert "今天没有新冒出来的队" in text and "新乙" not in text
        assert "荷兰杯 1 支" in text
    else:
        for word in (
            "要你看 1 支",
            "甲队",
            "新乙",
            "荷兰杯",
            "杯赛",
            "12",
            "jc:4",
            "apif:8",
            "看证据",
            "名字和老队（接口编号 11）一样，编号不一样",
        ):
            assert word in text
        assert "例子 2026-12-19 杯赛 甲队 对 新乙（jc:4、apif:8）" in text


def test_unsold_unknowns_group_history_only_and_keep_names_off_digest(tmp_path):
    db = _db(tmp_path)
    with sqlite3.connect(db) as s:
        s.executemany(
            "insert into teams values(?,?,'[]')", [(1, "apif:team:5555"), (2, "apif:team:5556")]
        )
        for i, league in enumerate(["荷兰杯", "英乙"]):
            s.execute(
                "insert into matches(match_id,source,league,home_team_id,away_team_id,"
                "kickoff_utc,status) values (?,'apif',?,1,2,'2026-12-19T15:00:00Z',"
                "'finished')",
                (f"apif:{i + 1}", league),
            )
    _rows(
        db,
        "apif_unmatched_teams",
        "league team_id english_name first_seen_utc",
        [
            [league, pid, name, AT.isoformat()]
            for league in ("荷兰杯", "英乙")
            for pid, name in [(5555, "Alpha"), (5556, "Beta")]
        ],
    )
    text = _show(db, apif_aliases={})
    assert "荷兰杯 2 支" in text and "只补历史的赛事共 2 支" in text
    assert "英乙" not in text and "Alpha" not in text
    assert "state/audit/apif_daily_teams.csv" in text


def test_football_data_and_fdorg_unmatched_names(tmp_path):
    db = _db(tmp_path)
    with sqlite3.connect(db) as s:
        s.executemany(
            "insert into teams values(?,?,'[]')", [(1, "Fjord"), (2, "对手"), (3, "fdorg:team:42")]
        )
        for source, tid in [("fd", 1), ("fdorg", 3)]:
            s.execute(
                "insert into matches(match_id,source,league,home_team_id,away_team_id,"
                "kickoff_utc,status) values (?,?,'荷甲',?,2,'2026-12-19T15:00:00Z','finished')",
                (f"{source}:4", source, tid),
            )
    _rows(
        db,
        "fd_unmatched_teams",
        "source raw_name normalized created_utc",
        [["fd", "Fjord", "Fjord", AT.isoformat()]],
    )
    _rows(
        db,
        "fdorg_unmatched_teams",
        "league team_id english_name first_seen_utc",
        [["荷甲", 42, "Cloud", AT.isoformat()]],
    )
    note = _show(db, fd_aliases={}, fdorg_aliases={})
    for word in ("要你看 2 支", "Fjord", "Cloud", "42", "荷甲", "fd:4", "fdorg:4", "看证据"):
        assert word in note


def test_preexisting_groups_do_not_become_news_on_upgrade(tmp_path, monkeypatch):
    from zucai.identity_review import before_first_collection

    db, path = _stock(tmp_path, monkeypatch, "荷甲", "荷乙")
    monkeypatch.setattr("zucai.identity_inventory.ALIASES", path)
    known = before_first_collection(db)
    assert len(known) == 2
    text = _show(db, previously_known=known)
    assert "今天没有新冒出来的队" in text and "程序自己认了" not in text
    assert not before_first_collection(db)


def test_a_broken_daily_list_costs_neither_the_collection_nor_the_matches(
    tmp_path, monkeypatch, caplog
):
    from zucai.identity_review import before_first_collection

    db, path = _stock(tmp_path, monkeypatch, "荷甲", "荷乙")
    monkeypatch.setattr("zucai.identity_inventory.ALIASES", path)
    review = write_review(db, TODAY)
    lists = {path: path.read_bytes() for path in (db.parent / "state/audit").glob("*.csv")}
    assert db.parent / DAILY_FILE in lists

    def broken(*_):
        raise ValueError("坏了")

    monkeypatch.setattr("zucai.identity_daily._decisions", broken)
    # The same answer as ever, and the daily list of the run before.
    assert write_review(db, TODAY + timedelta(days=1)) == review
    assert {path: path.read_bytes() for path in lists} == lists
    assert "没写成（ValueError：坏了）" in caplog.text
    (db.parent / DAILY_FILE).unlink()
    assert before_first_collection(db) == set() and "没清点成（ValueError：坏了）" in caplog.text


@pytest.mark.parametrize("recognised", [True, False])
def test_jc_name_and_its_witness_count_once(tmp_path, recognised):
    from zucai.digest_aliases import pending_name_lines
    from zucai.predict.goal_pricing.new_teams import LIST_FIELDS

    root = tmp_path
    db = root / "feeds.db"
    queue = root / "state/alias_candidates/jc.json"
    queue.parent.mkdir(parents=True)
    entry = {
        "team_id": 5,
        "status": "pending",
        "evidence": [{"match_id": "jc:1", "captured_utc": AT.isoformat()}],
    }
    queue.write_text(json.dumps({"杯赛": {"同城": entry}}))
    feed = {"run": "offline", "files": {"state/alias_candidates/jc.json": ""}}
    if recognised:
        row = dict(
            team_id=5,
            run_id="offline",
            league="杯赛",
            name="同城",
            reason="",
            provider="apif",
            number=3,
            borrowed_name="apif:team:3",
            rival="客队",
            side="home",
            kickoff_utc=AT.isoformat(),
        )
        _rows(db, "jc_new_teams", " ".join(LIST_FIELDS), [[row.get(k, "") for k in LIST_FIELDS]])
        feed["files"]["state/audit/jc_new_teams.csv"] = ""

    def report(at):
        return "\n".join(
            team_lines(root, feed, at) + pending_name_lines(root, feed, at, daily=True)
        )

    note = report(AT)
    assert "今天新冒出来 1 支队" in note and note.count("同城") == 1 and "jc:1" in note
    if recognised:
        assert "程序自己认了 1 支" in note and "接口 3 号" in note and "客队" in note
    else:
        assert "要你看 1 支" in note
        later = report(AT + timedelta(days=1))
        assert "第 2 天" in later and "今天没有新冒出来的队" in later
        (detail,) = [line for line in later.splitlines() if "同城" in line]
        assert all(word in detail for word in ("从未处置", "jc:1", "第 2 天", "请看证据"))


def test_veto_after_recognition_does_not_delete_evidence_or_move_matches(tmp_path, monkeypatch):
    from test_t119_identity_guard import _pairs
    from zucai import identity_veto
    from zucai.sources import apif_reconcile as rec

    db, path = _stock(tmp_path, monkeypatch, "荷甲", "荷乙")
    aliases = json.loads(path.read_bytes())
    assert "程序自己认了 2 支" in _show(db, apif_aliases=aliases)
    evidence = db.parent / "state/audit/apif_auto_teams.csv"
    before = evidence.read_bytes()
    monkeypatch.setattr(identity_veto, "EXCLUDED", frozenset({("apif", "荷乙", "9101")}))
    monkeypatch.setattr(rec, "DAILY_AUTO_MERGE", True)
    assert not rec.merge_daily(db, "next")
    assert _pairs(db)[0][1:] == ("apif:team:9101", "合成乙")
    review = write_review(db, TODAY + timedelta(days=1), apif_aliases=aliases)
    assert all(r["provider_team_id"] != "9101" for r in review["rows"])
    assert evidence.read_bytes() == before


def _list(root, *rows):
    """A stored list as the collection leaves it, without a database behind it."""
    blank = dict(provider="apif", league="荷兰杯", kind="review", reason="撞车", example="apif:1")
    table = [[(blank | row).get(field, "") for field in _FIELDS] for row in rows]
    _rows(root / "feeds.db", "apif_daily_teams", " ".join(_FIELDS), table)
    return {"files": {DAILY_FILE: ""}}


def _team(n, **row):
    return dict(number=n, name=f"队{n}号", team_id=n, first_seen=TODAY, recognised=TODAY) | row


def test_questions_older_than_a_week_share_one_line(tmp_path):
    days = [TODAY - timedelta(days=ago) for ago in (0, 6, 7, 20)]
    feed = _list(tmp_path, *(_team(n, first_seen=day) for n, day in enumerate(days)))
    text = "\n".join(team_lines(tmp_path, feed, AT))
    assert "今天新冒出来 1 支队" in text and "队0号" in text
    assert "（第 7 天），队1号" in text
    assert "队2号" not in text and "队3号" not in text
    assert "还没解决的 2 支，最久的第 21 天" in text


@pytest.mark.parametrize("kind", ["auto", "review"])
@pytest.mark.parametrize("more", [0, 1])
def test_a_long_list_takes_one_line(tmp_path, kind, more):
    count = SHOW_LINES + more
    feed = _list(tmp_path, *(_team(n, kind=kind) for n in range(count)))
    head, *lines = team_lines(tmp_path, feed, AT)
    assert f"今天新冒出来 {count} 支队" in head
    assert len(lines) == (1 if more else count)
    assert f"荷兰杯 {count} 支" in lines[0] if more else "队0号" in lines[0]


def test_unsold_numbers_are_news_only_on_their_first_day(tmp_path):
    before = TODAY - timedelta(days=1)
    feed = _list(
        tmp_path,
        _team(1, kind="unsold"),
        _team(2, kind="unsold", league="挪威杯", first_seen=before),
        _team(3, kind="history", league="英乙", first_seen=before),
    )
    _, line = team_lines(tmp_path, feed, AT)
    assert "今天新来的荷兰杯 1 支，连以前的一共 3 支" in line and "挪威杯" not in line
    _, line = team_lines(tmp_path, feed, AT + timedelta(days=1))
    assert "今天没有新的，连以前的一共 3 支" in line


@pytest.mark.parametrize("jc_hours", [0, 9])
def test_a_report_written_after_midnight_keeps_the_day_of_the_collection(tmp_path, jc_hours):
    late = AT + timedelta(hours=10)
    jc = AT + timedelta(hours=jc_hours)
    known = _team(1, kind="auto"), _team(2)
    collection = {
        key: {"run_id": "night", "observed_utc": seen.isoformat()}
        for key, seen in (("apif", AT), ("jc", jc))
    }
    feed = _list(tmp_path, *known, _team(3, first_seen=_day(jc))) | {"collection": collection}
    head, *lines = team_lines(tmp_path, feed, late, run_id="night")
    assert "今天新冒出来 3 支队：程序自己认了 1 支，要你看 2 支" in head
    assert "队1号" in "".join(lines) and "第 2 天" not in "".join(lines)
    # A later run that collects nothing itself has already told this news.
    feed = _list(tmp_path, *known) | {"collection": collection}
    head, *lines = team_lines(tmp_path, feed, late, run_id="morning")
    assert "今天没有新冒出来的队" in head
    assert "队1号" not in "".join(lines) and "（第 2 天），队2号" in "".join(lines)


@pytest.mark.parametrize("ended", [0, 9])
def test_a_lottery_name_seen_before_midnight_is_still_new_in_that_report(tmp_path, ended):
    from zucai.digest_aliases import pending_name_lines

    queue = tmp_path / "state/alias_candidates/jc.json"
    queue.parent.mkdir(parents=True)
    seen = [{"match_id": "jc:1", "captured_utc": AT.isoformat()}]
    entry = {"team_id": 5, "status": "pending", "evidence": seen}
    queue.write_text(json.dumps({"杯赛": {"同城": entry}}))
    feed = {"files": {"state/alias_candidates/jc.json": ""}, "collection": {}}
    for key, hours in (("apif", 0), ("jc", ended)):
        when = AT + timedelta(hours=hours)
        feed["collection"][key] = {"run_id": "night", "observed_utc": when.isoformat()}
    late = AT + timedelta(hours=10)
    for run_id, new in (("night", True), ("morning", False)):
        lines = team_lines(tmp_path, feed, late, run_id=run_id)
        lines += pending_name_lines(tmp_path, feed, late, run_id=run_id, daily=True)
        text = "\n".join(lines)
        assert ("今天新冒出来 1 支队" in text) == new
        assert ("第 2 天" in text) != new


def test_a_question_is_put_in_plain_words_with_the_match_itself(tmp_path, monkeypatch):
    db, path = _stock(tmp_path, monkeypatch, "荷甲", "荷兰杯")
    text = _show(db, apif_aliases=json.loads(path.read_bytes()))
    assert "轮次不知道（查不出它是不是已经淘汰）" in text
    assert "例子 2024-08-21 合成甲 对 apif:team:9102（apif:91001）" in text
