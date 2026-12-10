"""T177 reuses signed national approvals without changing any stored football rows."""

import json
import sqlite3
from copy import deepcopy
from datetime import UTC, datetime

import pytest

from zucai import nations
from zucai.db import get_engine, init_db
from zucai.jc_candidate_queue import QUEUE, resolve_pending
from zucai.national_team_scope import RENAMED_NATIONAL_PREFIX

NOW = datetime(2026, 12, 9, 12, tzinfo=UTC)
JC_LEAGUE = "国际赛"
KICKOFF = "2026-11-10T16:00:00.000000Z"
CAPTURED = "2026-11-09T10:00:00.000000Z"
SENIOR_BINDINGS = ("世预赛亚洲区", "亚洲杯", "国际友谊赛")


def _bindings(provider):
    return [f"apif:{league}:team:{provider}" for league in SENIOR_BINDINGS]


def _candidate(match_id, team_id):
    return {
        "source": "jc",
        "status": "pending",
        "team_id": team_id,
        "evidence": [
            {
                "match_id": match_id,
                "side": "home",
                "kickoff_utc": KICKOFF,
                "captured_utc": CAPTURED,
            }
        ],
    }


def _match(db, match_id, league, home):
    db.execute(
        "INSERT INTO matches(match_id,source,league,home_team_id,away_team_id,kickoff_utc,status) "
        "VALUES(?,'jc',?,?,1,?,'scheduled')",
        (match_id, league, home, KICKOFF),
    )


def _queue_file(database, queue):
    path = database.parent / QUEUE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(queue, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.fixture
def candidate_state(tmp_path):
    database = tmp_path / "feeds.db"
    engine = get_engine(database)
    init_db(engine)
    engine.dispose()
    with sqlite3.connect(database) as db:
        db.executemany(
            "INSERT INTO teams(id,name,aliases) VALUES(?,?,?)",
            [
                (1, "对手", "[]"),
                (7063, "巴林", json.dumps([*_bindings("1547"), RENAMED_NATIONAL_PREFIX + "1547"])),
                (1182, "马来西亚", json.dumps(_bindings("1538"))),
                (7080, "托卢卡", "[]"),
            ],
        )
        _match(db, "jc:2042829", JC_LEAGUE, 7063)
        _match(db, "jc:2042754", JC_LEAGUE, 1182)
        _match(db, "jc:2043360", "杯赛", 7080)
    return database, {
        JC_LEAGUE: {
            "巴林": _candidate("jc:2042829", 7063),
            "马来西亚": _candidate("jc:2042754", 1182),
        },
        "杯赛": {"托卢卡": _candidate("jc:2043360", 7080)},
    }


def test_approved_bahrain_and_malaysia_leave_queue_with_proof(candidate_state):
    database, original = candidate_state
    queue = _queue_file(database, original)
    before = database.read_bytes()
    assert resolve_pending(database, "t177-test", recorded=NOW, aliases={}) == 2
    result = json.loads(queue.read_bytes())
    accepted, _ = nations.senior_approval_records()
    for name, row_id, provider_id, pull in (
        ("巴林", 7063, "1547", 365),
        ("马来西亚", 1182, "1538", 371),
    ):
        resolved = result[JC_LEAGUE][name]
        assert resolved == dict(
            original[JC_LEAGUE][name],
            status="resolved",
            resolution={
                "basis": "approved_national_identity",
                "source": "apif",
                "approval_pr": f"https://github.com/qw5563680/FOOTBALL/pull/{pull}",
                "approved_utc": accepted[provider_id]["approved_utc"],
                "approved_by": "qw5563680",
                "bindings": sorted(_bindings(provider_id)),
                "run_id": "t177-test",
                "recorded_utc": NOW.isoformat(),
                "canonical": name,
                "canonical_team_id": row_id,
            },
        )
    assert result["杯赛"]["托卢卡"] == original["杯赛"]["托卢卡"]
    assert database.read_bytes() == before
    resolved_bytes = queue.read_bytes()
    assert resolve_pending(database, "repeat", recorded=NOW, aliases={}) == 0
    assert queue.read_bytes() == resolved_bytes and database.read_bytes() == before


@pytest.mark.parametrize(
    ("case", "changes"),
    [
        ("missing_id", None),
        ("not_approved", {"status": "proposed"}),
        ("wrong_approver", {"approved_by": "unapproved-reviewer"}),
        ("future_approval", {"approved_utc": "2026-12-10T12:00:00Z"}),
        ("name_mismatch", {"canonical": "一个没有关联的新队名"}),
        ("invalid_pr", {"approval_pr": "invalid"}),
        ("invalid_provider_name_evidence", {"evidence": []}),
    ],
)
def test_national_approval_must_pass_existing_validation(
    candidate_state, monkeypatch, case, changes
):
    database, original = candidate_state
    document = deepcopy(nations.senior_approval_document())
    entries = document["senior_approvals"]
    target = next(row for row in entries if row["provider_team_id"] == "1547")
    if case == "missing_id":
        entries.remove(target)
    else:
        target.update(changes)
    monkeypatch.setattr(nations, "senior_approval_document", lambda: document)
    queue = _queue_file(database, original)
    before = database.read_bytes()
    assert resolve_pending(database, "t177-test", recorded=NOW, aliases={}) == 1
    result = json.loads(queue.read_bytes())
    assert result[JC_LEAGUE]["巴林"] == original[JC_LEAGUE]["巴林"]
    assert result[JC_LEAGUE]["马来西亚"]["status"] == "resolved"
    assert database.read_bytes() == before


@pytest.mark.parametrize(
    "case",
    [
        "mixed_binding_ids",
        "shared_binding",
        "shared_approved_name",
        "outside_jc_national_scope",
        "outside_binding_scope",
        "changed_original_team",
        "mixed_observation_owners",
        "raw_name_not_on_team",
        "non_jc_candidate",
        "already_resolved",
        "missing_competition_bindings",
    ],
)
def test_national_resolution_needs_same_teams_and_exact_scoped_bindings(candidate_state, case):
    database, original = candidate_state
    league, raw_name = JC_LEAGUE, "巴林"
    entry = original[league][raw_name]
    with sqlite3.connect(database) as db:
        labels = _bindings("1547")
        if case == "mixed_binding_ids":
            labels[0] = "apif:世预赛亚洲区:team:10000001"
        if case == "shared_binding":
            db.execute("UPDATE teams SET aliases=? WHERE id=1", (json.dumps(labels[:1]),))
        if case == "shared_approved_name":
            db.execute("UPDATE teams SET aliases=? WHERE id=1", (json.dumps(["巴林队"]),))
        if case == "outside_jc_national_scope":
            original[league].pop(raw_name)
            league = "女足世界杯"
            original[league] = {raw_name: entry}
            db.execute("UPDATE matches SET league=? WHERE match_id='jc:2042829'", (league,))
        if case == "outside_binding_scope":
            labels.append("apif:非洲杯:team:1547")
        if case == "changed_original_team":
            entry["team_id"] = 1
        if case == "mixed_observation_owners":
            _match(db, "jc:10000001", league, 1182)
            entry["evidence"].extend(_candidate("jc:10000001", 7063)["evidence"])
        if case == "raw_name_not_on_team":
            original[league].pop(raw_name)
            raw_name = "巴林的其他写法"
            original[league][raw_name] = entry
        if case == "non_jc_candidate":
            entry["source"] = "fd"
        if case == "already_resolved":
            entry["status"] = "resolved"
            entry["resolution"] = {"basis": "existing_review"}
        if case == "missing_competition_bindings":
            labels = [RENAMED_NATIONAL_PREFIX + "1547"]
        db.execute("UPDATE teams SET aliases=? WHERE id=7063", (json.dumps(labels),))
    queue = _queue_file(database, original)
    before = database.read_bytes()
    assert resolve_pending(database, "t177-test", recorded=NOW, aliases={}) == 1
    result = json.loads(queue.read_bytes())
    assert result[league][raw_name] == entry
    assert result[JC_LEAGUE]["马来西亚"]["status"] == "resolved"
    assert result["杯赛"] == original["杯赛"]
    assert database.read_bytes() == before
