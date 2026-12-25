"""T223 uses synthetic variations on the archived T139 match and offline batch fixtures."""

import hashlib
import json
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace

import pytest
import responses
from sqlalchemy import select

from test_stats_batch import NOW
from test_stats_batch import batch as batch
from test_t139_missing_player_id import (
    CAPTURE,
    FIXTURE_ID,
    _archive,
    _audit,
    _fixture,
    _lineup_rows,
    _lineups,
    _players,
)
from test_t139_missing_player_id import lineup_database as lineup_database
from test_t164_batch_backfill import CONSTRUCTED
from test_t219_store_all_four import _item, _seed, _tail
from zucai.db import get_engine, session_scope
from zucai.models import MatchEvent
from zucai.predict.goal_pricing.history import _events_by_side, _read_event_pages, _whole_event_page
from zucai.sources import apif_stats
from zucai.sources.api_football import API
from zucai.sources.apif_stats import instant, parse_endpoint
from zucai.stats_audit import AUDIT_FILE, audit_batch, audit_files, write_audit
from zucai.stats_cursor import CURSOR_FILE, empty_cursor, load_cursor
from zucai.stats_finished_fixtures import saved_endpoint_observations
from zucai.stats_probe import _detail_payload
from zucai.stats_schedule import due, record, requeue_rejected_rows
from zucai.stats_storage import _record_duplicate, ingest_apif, observation_clocks, read_audit


def _payload(endpoint, rows):
    return dict(
        get=f"fixtures/{endpoint}",
        parameters={"fixture": FIXTURE_ID},
        paging={"current": 1, "total": 1},
        results=len(rows),
        errors=[],
        response=rows,
    )


def _event(elapsed, kind="Card", extra=None, detail="Red Card"):
    return dict(
        team=_fixture()["teams"]["home"],
        time=dict(elapsed=elapsed, extra=extra),
        type=kind,
        detail=detail,
    )


def _events(database):
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            return list(session.scalars(select(MatchEvent).order_by(MatchEvent.record_key)))
    finally:
        engine.dispose()


def _model_event(event):
    return SimpleNamespace(
        side=event.side, value=(event.event_type, event.detail, event.elapsed, event.extra)
    ), None


@pytest.mark.parametrize("extra", [None, 0, 3])
def test_outside_cards_keep_original_minutes_without_changing_the_model(
    lineup_database, tmp_path, extra
):
    outside = _event(-5, extra=extra)
    rows = [outside, _event(26, "Goal", detail="Penalty"), _event(70, extra=1)]
    saved = _archive(tmp_path, "events", _payload("events", rows))
    assert ingest_apif(lineup_database, saved, endpoint="events")["inserted"] == 3
    card, goal, red = _events(lineup_database)
    assert (card.record_key, card.elapsed, card.extra) == ("event:0", -5, extra)
    assert card.raw_value == outside
    assert card.value == dict(outside, total_minute=None, outside_play=True)
    assert red.value == dict(rows[2], total_minute=71)
    inside = [_model_event(goal), _model_event(red)]
    assert _events_by_side([_model_event(card), *inside]) == _events_by_side(inside)
    assert _events_by_side([_model_event(card)]) == _events_by_side([])
    assert _events_by_side(inside)["home"]["red_minutes"] == (71,)


@pytest.mark.parametrize(
    "kind,elapsed,extra",
    [
        ("Goal", -1, None),
        ("subst", -1, 0),
        ("Card", -5, -1),
        ("Card", -5, True),
        ("Card", -5.0, None),
        ("Card", False, 0),
        ("Card", 1, -1),
    ],
)
def test_other_invalid_event_times_still_rejected(kind, elapsed, extra):
    rejected = []
    raw = json.dumps(_payload("events", [_event(elapsed, kind, extra), _event(None)])).encode()
    rows = parse_endpoint(
        raw, endpoint="events", fixture=_fixture(), captured_utc=CAPTURE, rejected=rejected
    )
    assert [r["row_number"] for r in rejected] == [1]
    assert [r["record_key"] for r in rows] == ["event:1"]
    assert rows[0]["value"]["total_minute"] is None


def test_untyped_event_is_skipped_and_audited_in_place(lineup_database, tmp_path):
    shootout = dict(_event(120, None, detail=None), comments="Penalty Shootout")
    rows = [shootout, _event(71)]
    assert _detail_payload("fixtures/events", rows, {})[0] == "ok"
    assert _detail_payload("fixtures/events", [shootout], {})[0] == "empty"
    for bad in (1, "", " ", False, []):
        assert _detail_payload("fixtures/events", [dict(shootout, type=bad)], {})[0] == "error"
    assert (
        _detail_payload(
            "fixtures/events", [{"team": shootout["team"], "time": shootout["time"]}], {}
        )[0]
        == "error"
    )
    saved = _archive(tmp_path, "events", _payload("events", rows))
    assert ingest_apif(lineup_database, saved, endpoint="events") == dict(
        inserted=1, rejected=0, empty=False
    )
    (card,) = _events(lineup_database)
    assert card.record_key == "event:1"
    skip, receipt = read_audit(_audit(lineup_database))
    assert (skip["outcome"], skip["reason"], skip["record_key"]) == (
        "skipped",
        "事件没有类型",
        "event:0",
    )
    assert json.loads(skip["detail"])["comments"] == "Penalty Shootout"
    assert receipt["record_key"].startswith("partial:")
    assert json.loads(receipt["detail"])["record_keys"] == ["event:1"]
    assert ingest_apif(lineup_database, saved, endpoint="events")["duplicate"]


@pytest.mark.parametrize("endpoint", ["lineups", "players"])
@pytest.mark.parametrize("across", [False, True])
def test_skip_every_copy_of_a_shared_number(lineup_database, tmp_path, endpoint, across):
    if endpoint == "lineups":
        payload = _lineups()
        home, away = payload["response"]
        first = home["startXI"][0]
        other = away if across else home
        target = other["substitutes"]
        expected = 38
    else:
        payload = _players()
        (home,) = payload["response"]
        first = home["players"][0]
        home["players"].append(deepcopy(first))
        home["players"][-1]["player"]["id"] = 98765
        if across:
            payload["response"].append(dict(team=_fixture()["teams"]["away"], players=[]))
            payload["results"] += 1
        target = payload["response"][-1]["players"]
        expected = 1
    pid = first["player"]["id"]
    target.append(deepcopy(first))
    target[-1]["player"]["name"] = "Another player"
    saved = _archive(tmp_path, endpoint, payload)
    assert ingest_apif(lineup_database, saved, endpoint=endpoint) == dict(
        inserted=expected, rejected=0, empty=False
    )
    stored = _lineup_rows(lineup_database)
    assert pid not in {r.player_id for r in stored}
    if endpoint == "lineups":
        teams = {r.side: r.value for r in stored if r.role == "team"}
        assert teams["home"]["skipped_start"] == 1
        assert teams["home"]["skipped_bench"] == (1 if across else 2)
        assert teams["away"].get("skipped_bench", 0) == int(across)
    else:
        assert [r.player_id for r in stored] == [98765]
    audit = read_audit(_audit(lineup_database))
    repeated = [r for r in audit if r["reason"] == "球员编号重复"]
    assert len(repeated) == 2 and all(r["outcome"] == "skipped" for r in repeated)
    detail = [json.loads(r["detail"]) for r in repeated]
    assert [p["player_id"] for p in detail] == [pid, pid]
    assert [p["side"] for p in detail] == ["home", "away" if across else "home"]
    assert [p["name"] for p in detail] == [first["player"]["name"], "Another player"]
    assert sum(r["reason"] == "球员没有供应商编号" for r in audit) == 1
    assert audit[-1]["record_key"] == "partial:missing-player-id"
    assert json.loads(audit[-1]["detail"])["rejected"] == 0


def _receipt(fid, endpoint, stamp, sha, rejected=0, **changes):
    row = dict(
        provider_fixture_id=fid,
        endpoint=endpoint,
        league="挪超",
        season=2026,
        captured_utc=stamp,
        raw_sha256=sha,
        raw_location="synthetic.json",
        outcome="ingested",
        detail=dict(rejected=rejected, record_keys=["event:0"], valid_keys=["event:0"]),
    )
    return dict(row, **changes)


@pytest.mark.parametrize("endpoint", ["statistics", "events"])
@pytest.mark.parametrize("later", [False, True])
def test_reparse_identical_bytes_yields_one_clean_receipt(
    lineup_database, tmp_path, endpoint, later
):
    stamp = "2026-11-11T00:00:00Z" if later else CAPTURE
    rows = (
        [_event(-5), _event(26, "Goal", detail="Penalty")]
        if endpoint == "events"
        else [
            dict(team=_fixture()["teams"][side], statistics=[dict(type="Total Shots", value=7)])
            for side in ("home", "away")
        ]
    )
    raw = json.dumps(_payload(endpoint, rows)).encode()
    sha = hashlib.sha256(raw).hexdigest()
    saved = _archive(tmp_path, endpoint, raw, capture=stamp)
    path = _audit(lineup_database)
    write_audit(path, [_receipt(FIXTURE_ID, endpoint, CAPTURE, sha, 1)])
    meta = dict(raw_sha256=sha, captured_utc=stamp, raw_location=str(saved))
    assert not _record_duplicate(path, FIXTURE_ID, endpoint, meta)
    with audit_batch(path) as batch_state:
        assert batch_state.latest(FIXTURE_ID, endpoint, sha) is None
        result = ingest_apif(lineup_database, saved, endpoint=endpoint)
        assert result["inserted"] > 0 and result["rejected"] == 0
        first, second = read_audit(path)
        assert json.loads(first["detail"])["rejected"] == 1
        assert second["reason"] == "解析规则更新后重读" and not second["record_key"]
        assert instant(second["captured_utc"]) == instant(stamp)
        detail = json.loads(second["detail"])
        assert detail["rejected"] == 0 and detail["valid_keys"]
        assert batch_state.latest(FIXTURE_ID, endpoint, sha) == second
        batch_state.flush()
    assert _record_duplicate(path, FIXTURE_ID, endpoint, meta)
    key = FIXTURE_ID, endpoint
    assert saved_endpoint_observations(path, instant(stamp))[key] == instant(stamp)
    assert observation_clocks(path)[(*key, detail["valid_keys"][0])] == instant(stamp)
    if endpoint == "events":
        assert _read_event_pages(lineup_database.parent)[FIXTURE_ID] == [
            (instant(stamp), frozenset({"event:0", "event:1"}))
        ]
    before = [part.read_bytes() for part in audit_files(path)]
    assert ingest_apif(lineup_database, saved, endpoint=endpoint) == dict(
        inserted=0, rejected=0, duplicate=True
    )
    assert before == [part.read_bytes() for part in audit_files(path)]


def test_latest_receipt_gates_seen_and_reopens_only_history_ok(tmp_path):
    path = tmp_path / AUDIT_FILE
    now = instant(CAPTURE)

    def row(fid, n, **kw):
        return _receipt(fid, "events", CAPTURE, str(n) * 64, **kw)

    write_audit(
        path,
        [
            row("1", 1),
            row("1", 2, rejected=1),
            row("1", 3, outcome="skipped", record_key="event:0"),
            row("1", 4, outcome="rejected", reason="解析拒绝", detail="数据不符"),
            row("1", 5, captured_utc=(now + timedelta(seconds=1)).isoformat()),
            row("2", 1, rejected=1),
            row("2", 2),
            row("2", 3, rejected=1, captured_utc=(now - timedelta(days=1)).isoformat()),
            row("3", 1),
            row("3", 2, outcome="rejected", reason="响应无效", detail="整份不收"),
            row("4", 1),
            row("4", 2, record_key="partial:missing-event-type"),
            row("5", 1, record_key="partial:missing-event-type"),
            row("6", 1),
            row("7", 1, rejected=1, record_key="capture:" + CAPTURE),
        ],
    )
    blocked = set()
    seen = saved_endpoint_observations(path, now, rejected_rows=blocked)
    assert seen == {(fid, "events"): now for fid in ("2", "4", "6")}
    assert blocked == {("1", "events"), ("7", "events")}
    assert ("1", "events") in saved_endpoint_observations(path, now + timedelta(seconds=1))
    cursor = empty_cursor()
    for fid in ("1", "2", "3", "4", "5", "6", "7"):
        record(cursor, _item("events", fid), "ok", now, requested=True, raw_sha256="f" * 64)
    record(cursor, _item("lineups", "1"), "ok", now)
    record(cursor, _item("events", "8"), "error", now)
    record(cursor, _item("events", "9"), "unsupported", now)
    pregame = _item("lineups", "10", phase="pregame")
    record(cursor, pregame, "ok", now)
    blocked.update({("8", "events"), ("9", "events"), ("10", "lineups")})
    expected = deepcopy(cursor)
    for fid in ("1", "7"):
        expected["records"][_item("events", fid)["key"]]["outcome"] = "pending"
    assert requeue_rejected_rows(cursor, blocked) == 2
    assert requeue_rejected_rows(cursor, blocked) == 0 and cursor == expected


def test_clean_capture_after_blocked_page_stops_retries(lineup_database, tmp_path):
    saved = _archive(tmp_path, "events", _payload("events", [_event(50)]))
    assert ingest_apif(lineup_database, saved, endpoint="events")["inserted"] == 1
    path = _audit(lineup_database)
    later = instant(CAPTURE) + timedelta(days=1)
    write_audit(path, [_receipt(FIXTURE_ID, "events", later.isoformat(), "b" * 64, 1)])
    key = FIXTURE_ID, "events"
    blocked = set()
    assert key not in saved_endpoint_observations(path, later, rejected_rows=blocked)
    cursor = empty_cursor()
    item = _item("events", FIXTURE_ID)
    record(cursor, item, "ok", later)
    assert requeue_rejected_rows(cursor, blocked) == 1
    stamp = later + timedelta(days=7)
    again = _archive(
        tmp_path, "events", _payload("events", [_event(50)]), capture=stamp.isoformat()
    )
    assert ingest_apif(lineup_database, again, endpoint="events")["duplicate"]
    first, _, last = read_audit(path)
    assert last["record_key"].startswith("capture:") and last["detail"] == first["detail"]
    record(cursor, item, "ok", stamp)
    blocked = set()
    assert saved_endpoint_observations(path, stamp, rejected_rows=blocked)[key] == instant(CAPTURE)
    assert requeue_rejected_rows(cursor, blocked) == 0
    assert not due(item, cursor, stamp + timedelta(days=8), review_errors=True)
    assert len(_read_event_pages(lineup_database.parent)[FIXTURE_ID]) == 1


def test_repaired_page_removes_stale_rows_from_model(lineup_database, tmp_path):
    penalty = _event(26, "Goal", detail="Penalty")
    first, blocked, complete = [instant(CAPTURE) + timedelta(days=n) for n in (0, 1, 8)]

    def send(rows, stamp):
        saved = _archive(tmp_path, "events", _payload("events", rows), capture=stamp.isoformat())
        return ingest_apif(lineup_database, saved, endpoint="events")

    def inputs(cut):
        latest = {
            r.record_key: r for r in sorted(_events(lineup_database), key=lambda r: r.version)
        }
        rows = []
        for k, event in latest.items():
            item, _ = _model_event(event)
            item.key = k
            item.captured = instant(event.captured_utc)
            rows.append((item, None))
        pages = _read_event_pages(lineup_database.parent)[FIXTURE_ID]
        return _whole_event_page(rows, pages, cut + timedelta(seconds=1))

    assert send([penalty, _event(50), _event(52)], first)["rejected"] == 0
    assert send([_event(-5, "Goal"), penalty], blocked)["rejected"] == 1
    mixed, page = inputs(blocked)
    assert page is None and _events_by_side(mixed)["home"]["penalties"] == 2
    assert (FIXTURE_ID, "events") not in saved_endpoint_observations(
        _audit(lineup_database), blocked
    )
    assert send([_event(-5), penalty], complete)["rejected"] == 0
    clean, page = inputs(complete)
    assert page == complete
    assert {item.key for item, _ in clean} == {"event:0", "event:1"}
    assert _events_by_side(clean)["home"]["penalties"] == 1
    assert (
        saved_endpoint_observations(_audit(lineup_database), complete)[FIXTURE_ID, "events"]
        == complete
    )


@pytest.mark.parametrize("bad", [True, False])
def test_tail_retries_latest_block_only_when_due_and_ok_only_once(batch, bad):
    database, archive, _, _ = batch
    cursor = empty_cursor()
    receipts = []
    for fid, outcome, days in (("103", "error", 7), ("102", "ok", 10)):
        when = NOW - timedelta(days=days)
        item = _item("events", fid)
        entry = record(
            cursor,
            item,
            outcome,
            when,
            requested=True,
            received=True,
            raw_location="synthetic.json",
            raw_sha256="b" * 64,
        )
        if outcome == "error":
            entry.update(response_errors=3, attempts=3, last_response_error_utc=when.isoformat())
            assert not due(item, cursor, NOW - timedelta(seconds=1), review_errors=True)
            assert due(item, cursor, NOW, review_errors=True)
            receipts.append(
                _receipt(fid, "events", (when - timedelta(days=1)).isoformat(), "a" * 64)
            )
        receipts.append(_receipt(fid, "events", when.isoformat(), "b" * 64, 1))
    write_audit(database.parent / AUDIT_FILE, receipts)
    _seed(batch, cursor)
    body = json.loads(CONSTRUCTED.read_bytes())
    for member in body["response"]:
        event = member["events"][0]
        invalid = bad and member["fixture"]["id"] == 103
        member["events"].insert(
            0,
            dict(
                event,
                type="Goal" if invalid else "Card",
                time={"elapsed": -5, "extra": None},
                detail="Red Card",
            ),
        )
    with responses.RequestsMock() as http:
        http.get(API + "/fixtures?ids=103-102", json=body)
        assert _tail(batch, "t223-due", "events")["requests"] == len(http.calls) == 1
    after = load_cursor(archive / CURSOR_FILE)
    for fid in ("103", "102"):
        item = _item("events", fid)
        entry = after["records"][item["key"]]
        assert entry["outcome"] == ("error" if bad and fid == "103" else "ok")
        assert not due(item, after, NOW, review_errors=True)
    with responses.RequestsMock() as http:
        assert _tail(batch, "t223-recheck", "events")["requests"] == len(http.calls) == 0


def test_reparse_can_still_reject_a_row_without_claiming_a_complete_page(lineup_database, tmp_path):
    raw = json.dumps(_payload("events", [_event(-5), _event(-1, "Goal")])).encode()
    sha = hashlib.sha256(raw).hexdigest()
    path = _audit(lineup_database)
    write_audit(path, [_receipt(FIXTURE_ID, "events", CAPTURE, sha, 2)])
    saved = _archive(tmp_path, "events", raw)
    assert ingest_apif(lineup_database, saved, endpoint="events") == dict(
        inserted=1, rejected=1, empty=False
    )
    latest = read_audit(path)[-1]
    assert latest["reason"] == "解析规则更新后重读，还挡着 1 行"
    assert not latest["record_key"]
    assert json.loads(latest["detail"])["rejected"] == 1
    assert not _read_event_pages(lineup_database.parent)
    assert not saved_endpoint_observations(path, instant(CAPTURE))
    before = [part.read_bytes() for part in (lineup_database, *audit_files(path))]
    assert ingest_apif(lineup_database, saved, endpoint="events") == dict(
        inserted=0, rejected=1, empty=False
    )
    assert [part.read_bytes() for part in (lineup_database, *audit_files(path))] == before


@pytest.mark.parametrize("blocked_reads", [1, 2, 3])
def test_first_clean_reparse_after_repeated_rejections_stops_requeue(
    lineup_database, tmp_path, monkeypatch, blocked_reads
):
    payload = _payload("events", [_event(-5), _event(-2), _event(26, "Goal", detail="Penalty")])
    saved = _archive(tmp_path, "events", payload)
    path = _audit(lineup_database)
    parse_events = apif_stats._events

    # Replay the same capture under the old rule, then lift only that restriction.
    def reject_outside_cards(rows, *args, **kwargs):
        if any(row["time"]["elapsed"] < 0 for row in rows):
            raise ValueError("事件分钟不得为负")
        return parse_events(rows, *args, **kwargs)

    with monkeypatch.context() as old:
        old.setattr(apif_stats, "_events", reject_outside_cards)
        for _ in range(blocked_reads):
            assert ingest_apif(lineup_database, saved, endpoint="events")["rejected"] == 2
    assert not _read_event_pages(lineup_database.parent)
    if blocked_reads > 1:
        assert read_audit(path)[-1]["reason"] == "解析规则更新后重读，还挡着 2 行"

    assert ingest_apif(lineup_database, saved, endpoint="events") == dict(
        inserted=2, rejected=0, empty=False
    )
    latest = read_audit(path)[-1]
    assert latest["reason"] == "解析规则更新后重读" and not latest["record_key"]
    assert json.loads(latest["detail"])["rejected"] == 0
    stamp = instant(CAPTURE)
    assert _read_event_pages(lineup_database.parent)[FIXTURE_ID] == [
        (stamp, frozenset({"event:0", "event:1", "event:2"}))
    ]
    cursor = empty_cursor()
    record(cursor, _item("events", FIXTURE_ID), "ok", stamp)
    blocked = set()
    seen = saved_endpoint_observations(path, stamp, rejected_rows=blocked)
    assert seen[FIXTURE_ID, "events"] == stamp
    assert requeue_rejected_rows(cursor, blocked) == 0

    before = [part.read_bytes() for part in audit_files(path)]
    assert ingest_apif(lineup_database, saved, endpoint="events")["duplicate"]
    assert [part.read_bytes() for part in audit_files(path)] == before


def test_duplicate_filter_does_not_change_csv(tmp_path):
    path = tmp_path / AUDIT_FILE
    sha = "e" * 64
    write_audit(path, [_receipt("fd:1", "csv", CAPTURE, sha, 1)])
    meta = dict(captured_utc=CAPTURE, raw_sha256=sha, raw_location="synthetic.csv")
    assert _record_duplicate(path, "fd:1", "csv", meta)
    with audit_batch(path):
        assert _record_duplicate(path, "fd:1", "csv", meta)
