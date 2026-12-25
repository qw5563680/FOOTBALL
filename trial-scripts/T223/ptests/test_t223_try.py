"""T223 写单时的试做测试（不进仓库）：同一份回答里有一张负分钟的牌，老回执记着「挡了 1 行」。"""

import hashlib
import json
import os

from sqlalchemy import select

from test_t139_missing_player_id import (  # noqa: F401  (lineup_database 是夹具)
    CAPTURE,
    FIXTURE_ID,
    _archive,
    _audit,
    _fixture,
    lineup_database,
)
from zucai.db import get_engine, session_scope
from zucai.models import MatchEvent
from zucai.predict.goal_pricing.history import _read_event_pages
from zucai.sources.apif_stats import parse_endpoint
from zucai.stats_storage import ingest_apif, read_audit, store_rows, transaction, write_audit

PROTO = os.environ.get("T223_TREE") == "proto"
LATER = "2026-11-20T08:00:00.000000Z"


def _events_raw():
    teams = _fixture()["teams"]

    def event(side, minute, kind, detail, player):
        return {
            "time": {"elapsed": minute, "extra": None},
            "team": {"id": teams[side]["id"], "name": teams[side]["name"], "logo": None},
            "player": {"id": player, "name": f"P{player}"},
            "assist": {"id": None, "name": None},
            "type": kind,
            "detail": detail,
            "comments": None,
        }

    body = {
        "get": "fixtures/events",
        "parameters": {"fixture": FIXTURE_ID},
        "errors": [],
        "results": 3,
        "paging": {"current": 1, "total": 1},
        "response": [
            event("home", -5, "Card", "Red Card", 101),
            event("home", 10, "Goal", "Normal Goal", 102),
            event("away", 50, "Card", "Yellow Card", 201),
        ],
    }
    return json.dumps(body).encode()


def _legacy(database, raw, saved):
    """照主干现在的样子摆好：牌被挡、另外两行入库、回执记着 rejected=1。"""
    rejected = []
    rows = parse_endpoint(
        raw, endpoint="events", fixture=_fixture(), captured_utc=CAPTURE, rejected=rejected
    )
    kept = [
        dict(row, match_id=f"apif:{FIXTURE_ID}", team_id=1 if row["side"] == "home" else 2)
        for row in rows
        if row["elapsed"] >= 0
    ]
    assert len(kept) == 2
    metadata = dict(
        captured_utc=CAPTURE, raw_sha256=hashlib.sha256(raw).hexdigest(), raw_location=str(saved)
    )
    keys = [row["record_key"] for row in kept]
    base = dict(provider_fixture_id=FIXTURE_ID, endpoint="events", league="挪超", season=2026)
    with transaction(database, "stats_ingest_audit.csv") as (session, audit):
        assert store_rows(session, kept, metadata) == 2
        write_audit(
            audit,
            [
                dict(base, outcome="rejected", reason="解析拒绝", record_key="1",
                     detail="事件时间须为非负整数或 null", **metadata),
                dict(base, outcome="ingested",
                     detail=dict(empty=False, inserted=2, rejected=1, record_keys=keys, valid_keys=keys),
                     **metadata),
            ],
        )
    return metadata


def _event_rows(database):
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            return [
                (row.record_key, row.event_type, row.elapsed)
                for row in session.scalars(select(MatchEvent).order_by(MatchEvent.id))
            ]
    finally:
        engine.dispose()


def _plain_receipts(database):
    return [
        row
        for row in read_audit(_audit(database))
        if row["endpoint"] == "events" and row["outcome"] == "ingested" and not row["record_key"]
    ]


def _check(lineup_database, tmp_path, capture):
    raw = _events_raw()
    saved = _archive(tmp_path, "events", raw)
    _legacy(lineup_database, raw, saved)
    again = saved if capture == CAPTURE else _archive(tmp_path / "later", "events", raw, capture=capture)
    result = ingest_apif(lineup_database, again, endpoint="events")
    rows = _event_rows(lineup_database)
    pages = _read_event_pages(lineup_database.parent)
    if not PROTO:
        # 主干：当成「读过了」，不解析、牌没存、没有完整的一页。
        assert result == {"inserted": 0, "rejected": 0, "duplicate": True}
        assert len(rows) == 2 and not pages.get(FIXTURE_ID)
        return
    assert result == {"inserted": 1, "rejected": 0, "empty": False}
    assert sorted(rows) == [("event:0", "Card", -5), ("event:1", "Goal", 10), ("event:2", "Card", 50)]
    old, new = _plain_receipts(lineup_database)
    assert json.loads(old["detail"])["rejected"] == 1 and old["reason"] == ""
    detail = json.loads(new["detail"])
    assert new["reason"] == "解析规则更新后重读" and detail["rejected"] == 0
    assert detail["record_keys"] == detail["valid_keys"] == ["event:0", "event:1", "event:2"]
    assert len(pages[FIXTURE_ID]) == 1 and len(pages[FIXTURE_ID][0][1]) == 3
    # 第三次读同一份：这回才算读过；库和审计都不再变。
    before = len(read_audit(_audit(lineup_database)))
    assert ingest_apif(lineup_database, again, endpoint="events")["duplicate"]
    assert len(_event_rows(lineup_database)) == 3
    assert len(read_audit(_audit(lineup_database))) == before


def test_same_capture_is_read_again(lineup_database, tmp_path):
    _check(lineup_database, tmp_path, CAPTURE)


def test_later_capture_of_same_bytes_is_read_again(lineup_database, tmp_path):
    _check(lineup_database, tmp_path, LATER)
