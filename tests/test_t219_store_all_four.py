"""T219 uses the same local archives and API fixtures as the daily and tail collectors."""

import json
from copy import deepcopy
from datetime import timedelta

import pytest
import responses

from test_stats_batch import NOW
from test_stats_batch import batch as batch
from test_t139_missing_player_id import FIXTURE_ID, _archive, _audit, _fixture, _lineups
from test_t139_missing_player_id import lineup_database as lineup_database
from test_t143_pregame import GAME, KICK, _projection
from test_t143_pregame import observe as observe
from test_t164_batch_backfill import CONSTRUCTED, _collect, table
from zucai import stats_client, stats_schedule
from zucai.cloud_feeds import export_feeds, restore_feeds
from zucai.pregame_schedule import schedule
from zucai.sources.api_football import API
from zucai.sources.apif_stats import parse_endpoint
from zucai.sources.base import RawStore
from zucai.stats_audit import AUDIT_FILE
from zucai.stats_batch import collect_batch
from zucai.stats_cursor import CURSOR_FILE, empty_cursor, load_cursor, save_cursor
from zucai.stats_probe import parse_response
from zucai.stats_rows import restore_rows
from zucai.stats_schedule import (
    EMPTY_CIRCUIT_REASON,
    plan,
    record,
    requeue_batch_exclusions,
    scope_key,
    unit,
    unsupported,
)
from zucai.stats_scope import DETAILS
from zucai.stats_storage import ingest_apif, read_audit
from zucai.stats_tail import TailBudget

OBSERVED = "T30 实测 unsupported；待人工复核"
CATALOGUE = "目录标注不提供"


def _item(endpoint, fixture="103", **kwargs):
    return unit(endpoint, 2, 2024, fixture, league="欧冠", **kwargs)


def _seed(batch, cursor):
    database, archive, _, _ = batch
    save_cursor(database.parent / CURSOR_FILE, cursor)
    export_feeds(database, archive, NOW.date(), "t219-seed")


def _tail(batch, name, endpoints="statistics,events,lineups,players"):
    report = _collect(
        batch, name, 1, endpoints, phase="tail", tail_budget=TailBudget(NOW, lambda: False)
    )
    assert not report.get("archive_failed"), report
    return report


def _blocked(reason):
    cursor = empty_cursor()
    for fixture in ("103", "102"):
        for endpoint in DETAILS:
            item = _item(endpoint, fixture)
            record(cursor, item, "unsupported", NOW, reason=reason)
            if reason == EMPTY_CIRCUIT_REASON:
                cursor.setdefault("empty_circuits", {})[scope_key(item)] = {
                    "fixture_ids": [str(i) for i in range(1, 11)],
                    "tripped_utc": NOW.isoformat(),
                }
    return cursor


@pytest.mark.parametrize("reason", [OBSERVED, CATALOGUE, EMPTY_CIRCUIT_REASON])
def test_batch_reopens_all_four_manual_and_injuries_still_obey_exclusions(
    batch, monkeypatch, tmp_path, reason
):
    cursor = _blocked(reason)
    if reason != EMPTY_CIRCUIT_REASON:
        monkeypatch.setattr(stats_schedule, "unsupported_reason", lambda *args, **kw: reason)
        assert unsupported(_item("injuries", ""), cursor, permission_only=True) == reason
    _seed(batch, cursor)
    database, archive, release, client = batch
    with responses.RequestsMock() as http:
        manual = collect_batch(
            database,
            archive,
            plan("2", "2024", ",".join(DETAILS), NOW),
            release=release,
            run_id="t219-manual",
            now=NOW,
            client_factory=client,
        )
        assert manual["requests"] == len(http.calls) == 0
        assert load_cursor(archive / CURSOR_FILE)["records"] == cursor["records"]
        http.get(API + "/fixtures?ids=103-102", body=CONSTRUCTED.read_bytes())
        report = _tail(batch, "t219-four")
        assert report["requests"] == len(http.calls) == 1
    assert sum(report["fixtures_by_beijing_day"].values()) == 2
    assert report["stats_progress"]["history"]["pending"] == 0
    state = load_cursor(archive / CURSOR_FILE)
    assert len(state["records"]) == 8 and all(
        x["outcome"] == "ok" for x in state["records"].values()
    )
    assert all(unsupported(_item(e), state) == reason for e in DETAILS)
    restored = tmp_path / "restored" / database.name
    restore_feeds(archive, restored)
    restore_rows(restored, archive, release=release)
    stored = set()
    for name in ("match_stats", "match_events", "match_lineups"):
        rows = table(database, name)
        stored.update((r["provider_fixture_id"], r["endpoint"]) for r in rows)
        assert [dict(r) for r in rows] == [dict(r) for r in table(restored, name)]
    assert stored == {(f, e) for f in ("103", "102") for e in DETAILS}


@pytest.mark.parametrize("scope", ["*", "events"])
def test_requeue_is_selective_repeatable_and_keeps_denied_scopes(tmp_path, scope):
    c = _blocked(CATALOGUE)
    c["unsupported"][f"2:2024:{scope}"] = "没有权限"
    for endpoint, reason in (
        ("injuries", OBSERVED),
        ("index", CATALOGUE),
        ("players", "待查其他原因"),
    ):
        record(c, _item(endpoint, ""), "unsupported", NOW, reason=reason)
    record(c, _item("lineups", "99"), "error", NOW, reason=OBSERVED)
    record(c, _item("events", "98"), "ok", NOW, reason=CATALOGUE)
    before = deepcopy(c)
    changed = requeue_batch_exclusions(c)
    assert changed == (0 if scope == "*" else 6)
    for entry in before["records"].values():
        if (
            scope != "*"
            and entry["unit"]["fixture_id"] in {"102", "103"}
            and entry["unit"]["endpoint"] != scope
        ):
            entry.update(outcome="pending", reason="")
    assert c == before
    path = tmp_path / CURSOR_FILE
    save_cursor(path, c)
    saved = load_cursor(path)
    assert requeue_batch_exclusions(saved) == 0 and saved == before


def test_denied_scope_does_not_trigger_batch(batch):
    c = _blocked(EMPTY_CIRCUIT_REASON)
    c["unsupported"]["2:2024:*"] = "没有权限"
    _seed(batch, c)
    with responses.RequestsMock() as http:
        result = _collect(batch, "t219-denied", 1)
        assert result["requests"] == len(http.calls) == 0
    assert result["stats_progress"]["history"]["pending"] == 0
    assert load_cursor(batch[1] / CURSOR_FILE)["records"] == c["records"]


def _empty(c, fixture, endpoint, age, attempts):
    row = _item(endpoint, fixture)
    entry = record(
        c,
        row,
        "empty",
        NOW - age,
        requested=True,
        received=True,
        batched=True,
        batch_empty=True,
        reason="响应为空",
    )
    entry.update(empty_attempts=attempts, attempts=attempts, batch_attempts=attempts)
    return row["key"]


def test_incidental_late_block_saved_and_empty_receipt_unchanged(batch):
    c = empty_cursor()
    late = _empty(c, "103", "events", timedelta(days=1), 3)
    empty = _empty(c, "102", "events", timedelta(days=1), 1)
    placeholders = _empty(c, "103", "lineups", timedelta(days=1), 1)
    _seed(batch, c)
    body = json.loads(CONSTRUCTED.read_bytes())
    for member in body["response"]:
        if member["fixture"]["id"] == 102:
            member.pop("events")
        else:
            member["lineups"] = [dict(team=team["team"]) for team in member["lineups"]]
    with responses.RequestsMock() as http:
        http.get(API + "/fixtures?ids=103-102", json=body)
        result = _collect(batch, "t219-side", 1)
        assert result["requests"] == len(http.calls) == 1
    after = load_cursor(batch[1] / CURSOR_FILE)["records"]
    assert after[late]["outcome"] == "ok" and not after[late]["batch_empty"]
    assert {r["provider_fixture_id"] for r in table(batch[0], "match_events")} == {"103"}
    for key in (empty, placeholders):
        assert after[key] == c["records"][key]


def test_only_tail_retries_due_empty_not_for_eta(batch):
    c = empty_cursor()
    due = _empty(c, "103", "events", timedelta(days=7), 2)
    early = _empty(c, "102", "events", timedelta(days=7) - timedelta(seconds=1), 1)
    done = _empty(c, "102", "players", timedelta(days=20), 3)
    unknown = _item("players", "103", period_recheck=True)
    record(c, unknown, "empty", NOW - timedelta(days=9), batch_empty=True, reason="结束方式未识别")
    c["records"][unknown["key"]].pop("last_empty_utc")
    _seed(batch, c)
    body = json.loads(CONSTRUCTED.read_bytes())
    body["parameters"] = {"ids": "103"}
    body["response"] = [m for m in body["response"] if m["fixture"]["id"] == 103]
    body["results"] = 1
    body["response"][0]["events"] = []
    with responses.RequestsMock() as http:
        assert (
            _collect(batch, "t219-daily", 1, "events,players")["requests"] == len(http.calls) == 0
        )
        http.get(API + "/fixtures?ids=103", json=body)
        report = _tail(batch, "t219-due", "events,players")
        assert report["requests"] == len(http.calls) == 1
    assert sum(report["fixtures_by_beijing_day"].values()) == 0
    after = load_cursor(batch[1] / CURSOR_FILE)["records"]
    assert after[due]["empty_attempts"] == 3 and after[due]["last_empty_utc"] == NOW.isoformat()
    for key in (early, done, unknown["key"]):
        assert after[key] == c["records"][key]
    with responses.RequestsMock() as http:
        assert _tail(batch, "t219-limit", "events,players")["requests"] == len(http.calls) == 0


@pytest.mark.parametrize(
    "shape,outcome",
    [
        ("team_only", "empty"),
        ("one_team", "empty"),
        ("three_teams", "empty"),
        ("no_bench", "ok"),
        ("no_starters", "error"),
        ("bad_bench", "error"),
        ("bad_starters", "error"),
        ("full", "ok"),
    ],
)
def test_lineup_audit_and_ingest_agree(shape, outcome, lineup_database, tmp_path):
    doc = _lineups()
    for team in doc["response"]:
        if shape in {"team_only", "one_team", "three_teams", "no_bench"}:
            team.pop("substitutes")
        if shape in {"team_only", "one_team", "three_teams", "no_starters"}:
            team.pop("startXI")
        if shape == "bad_bench":
            team["substitutes"] = None
        if shape == "bad_starters":
            team["startXI"] = {}
    if shape == "one_team":
        doc["response"].pop()
    if shape == "three_teams":
        doc["response"].append(deepcopy(doc["response"][0]))
    doc["results"] = len(doc["response"])
    raw = json.dumps(doc).encode()
    assert parse_response(raw, "fixtures/lineups", {"fixture": FIXTURE_ID})["outcome"] == outcome

    def parse():
        return parse_endpoint(raw, endpoint="lineups", fixture=_fixture(), captured_utc=KICK)

    if outcome == "error":
        with pytest.raises(ValueError):
            parse()
        result = ingest_apif(
            lineup_database, _archive(tmp_path, "lineups", doc), endpoint="lineups"
        )
        assert result == {"inserted": 0, "rejected": 1}
        assert [r["outcome"] for r in read_audit(_audit(lineup_database))] == ["rejected"]
    elif outcome == "empty":
        assert parse() == []
    else:
        rows = parse()
        assert sum(row["role"] == "start" for row in rows) == 22
        assert any(row["role"] == "bench" for row in rows) == (shape == "full")


def test_pregame_ignores_catalogue_and_counts_starters_without_bench(
    tmp_path, monkeypatch, observe
):
    feed = _projection(tmp_path)
    monkeypatch.setattr(stats_schedule, "unsupported_reason", lambda *args, **kw: CATALOGUE)
    monkeypatch.setattr(stats_client, "unsupported_reason", lambda *args, **kw: CATALOGUE)
    monkeypatch.setattr(stats_client, "ALLOWED_LEAGUES", ())
    selected = schedule(tmp_path, feed, KICK - timedelta(minutes=40))
    assert GAME["fixture_id"] in {x["fixture_id"] for x in selected}
    doc = _lineups()
    for team in doc["response"]:
        team.pop("substitutes")
    attempt = observe(40, json.dumps(doc).encode())["attempts"][0]
    assert attempt["requested"] and not attempt["reason"]
    assert (attempt["home"], attempt["away"]) == (11, 11)


def test_daily_lineup_explicit_kickoff_only_bypasses_catalogue(batch, tmp_path, monkeypatch):
    monkeypatch.setattr(stats_client, "unsupported_reason", lambda *args, **kw: CATALOGUE)
    monkeypatch.setattr(stats_client, "ALLOWED_LEAGUES", ())
    client = batch[3](
        store=RawStore(tmp_path / "raw"),
        quota_path=batch[0].parent / "state/api_football_quota.json",
    )
    scope = dict(league_id=103, season=2026, fixture_id=FIXTURE_ID)
    with responses.RequestsMock() as http:
        with pytest.raises(ValueError, match=CATALOGUE):
            client.fetch("lineups", **scope)
        with pytest.raises(ValueError, match="lineups"):
            client.fetch("players", **scope, pregame=True)
        with pytest.raises(ValueError, match="超出允许范围"):
            client.fetch("lineups", **dict(scope, league_id=999999), pregame=True)
        with pytest.raises(stats_client.LineupWindowMissed):
            client.fetch("lineups", **scope, kickoff_utc=NOW + timedelta(minutes=29))
        http.get(f"{API}/fixtures/lineups?fixture={FIXTURE_ID}", json=_lineups())
        client.fetch("lineups", **scope, kickoff_utc=NOW + timedelta(minutes=45))
        assert len(http.calls) == 1


def test_invalid_batch_lineup_is_audited_before_storage(batch):
    body = json.loads(CONSTRUCTED.read_bytes())
    for member in body["response"]:
        member["lineups"][0].pop("startXI")
    with responses.RequestsMock() as http:
        http.get(API + "/fixtures?ids=103-102", json=body)
        report = _collect(batch, "t219-bad-rosters", 1, "lineups")
        assert report["requests"] == len(http.calls) == 1
    assert report["rejected_rows"] == 2 and not table(batch[0], "match_lineups")
    receipts = read_audit(batch[0].parent / AUDIT_FILE)
    assert {row["provider_fixture_id"] for row in receipts if row["outcome"] == "rejected"} == {
        "102",
        "103",
    }
    assert all(row["raw_location"].endswith("/lineups") for row in receipts)
