"""Exercise saved batch witnesses and the normal, budgeted period queue offline."""

import hashlib
import json
from datetime import UTC, datetime

import pytest
import responses

from test_stats_batch import NOW
from test_stats_batch import batch as batch
from test_stats_period_relabel import PERIOD, _flags, _original, _rows, _sample, _store
from test_stats_period_relabel import replay as replay
from test_stats_t180_pipeline import (
    _collect,
    _coverage,
    _fixture,
    _register_batch,
    _requested_ids,
    _seed_legacy,
)
from zucai.cloud_feeds import export_feeds
from zucai.stats_cursor import CURSOR_FILE, empty_cursor, load_cursor, save_cursor
from zucai.stats_period_queue import (
    history_entries,
    period_inventory,
    standalone_period_fixtures,
)
from zucai.stats_period_relabel import relabel_periods
from zucai.stats_schedule import EMPTY_CIRCUIT_REASON, record, unit
from zucai.stats_scope import DETAILS


def _single(database, member, endpoint):
    name = f"stats-{endpoint}_single.json"
    path = f"release:stats-raw-202612/stats-raw-old.zip#api-football/2026-12-05/{name}"
    digest = hashlib.sha256(json.dumps(member[endpoint]).encode()).hexdigest()
    _store(database, member, path, digest, endpoints=[endpoint])


def _without_period(rows):
    return [
        {key: value for key, value in row.items() if key not in PERIOD}
        for table in rows.values()
        for row in table
    ]


def _receipt(cursor, fixture, endpoint, location, digest):
    item = unit(endpoint, 39, 2026, fixture, league="英超", period_recheck=True)
    return record(
        cursor,
        item,
        "unsupported",
        NOW,
        requested=True,
        received=True,
        reason=EMPTY_CIRCUIT_REASON,
        raw_location=f"{location}?fixture={fixture}/{endpoint}",
        raw_sha256=digest,
    )


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("FT", ("90", 1, 0)),
        ("AET", ("incl_extra_time", 0, 1)),
        ("PEN", ("incl_extra_time", 0, 1)),
        ("ABD", ("unknown", 0, 0)),
    ],
)
def test_saved_empty_block_uses_only_verified_status(replay, status, expected):
    database, release = replay
    member = _sample(3001, status)
    _single(database, member, "statistics")
    before = _rows(database)
    asset, location, digest = _original(release, "empty", [dict(member, statistics=[])])
    cursor = empty_cursor()
    entry = _receipt(cursor, "3001", "statistics", location, digest)
    assert period_inventory(database, cursor)["unsupported_with_rows"] == {
        "recheck/statistics/实测为空": 1
    }
    result = relabel_periods(database, raw_archives=[asset], release=release, cursor=cursor)
    after = _rows(database)
    assert _flags(after) == {"3001": {expected}}
    assert _without_period(after) == _without_period(before)
    if status == "ABD":
        assert not result.changes and after == before
        assert result.summary["audit_reasons"] == {"unrecognized_status": 1}
    else:
        assert result.summary["updated_rows"] == len(before["match_stats"]) > 0
        assert entry["outcome"] == "ok" and status in entry["reason"]
        assert entry["period_evidence"]["raw_sha256"] == digest
        assert entry["attempts"] == 1
    again = relabel_periods(database, raw_archives=[asset], release=release, cursor=cursor)
    assert not again.changes and _rows(database) == after


def test_mixed_lineups_prove_events_only_and_are_unchanged(replay):
    database, release = replay
    member = _sample(1497630)
    asset, location, digest = _original(release, "mixed", [member])
    _store(database, member, location, digest, endpoints=["lineups"])
    relabel_periods(database, raw_archives=[asset], release=release)
    _single(database, member, "events")
    before = _rows(database)
    assert standalone_period_fixtures(database) == {("1497630", "events")}
    cursor = empty_cursor()
    assert period_inventory(database, cursor)["mixed"] == ["1497630"]
    result = relabel_periods(database, raw_archives=[asset], release=release, cursor=cursor)
    after = _rows(database)
    assert result.summary["updated_rows"] == len(before["match_events"]) > 0
    assert _flags(after) == {"1497630": {("90", 1, 0)}}
    assert after["match_lineups"] == before["match_lineups"]
    assert _without_period(after) == _without_period(before)
    assert not period_inventory(database, cursor)["unresolved"]


def test_sibling_cursor_receipt_can_prove_a_single_even_without_any_batch_rows(replay):
    database, release = replay
    member = _sample(3002)
    _single(database, member, "events")
    asset, location, digest = _original(release, "sibling", [dict(member, lineups=[])])
    cursor = empty_cursor()
    _receipt(cursor, "3002", "lineups", location, digest)
    result = relabel_periods(database, raw_archives=[asset], release=release, cursor=cursor)
    assert result.changes and _flags(_rows(database)) == {"3002": {("90", 1, 0)}}


@pytest.mark.parametrize("fault", ["hash", "identity", "conflict"])
def test_bad_or_contradictory_witness_never_licenses_an_update(replay, fault):
    database, release = replay
    member = _sample(3003)
    _single(database, member, "events")
    before = _rows(database)
    if fault == "identity":
        member["teams"]["home"]["id"] = 999
    asset, location, digest = _original(release, "fault", [member])
    archives = [asset]
    cursor = empty_cursor()
    _receipt(cursor, "3003", "events", location, digest if fault != "hash" else "0" * 64)
    if fault == "conflict":
        other, path, sha = _original(release, "other", [_sample(3003, "PEN")])
        archives.append(other)
        _receipt(cursor, "3003", "players", path, sha)
    pending = {}
    result = relabel_periods(
        database, raw_archives=archives, release=release, cursor=cursor, pending=pending
    )
    assert not result.changes and result.audit and not pending
    assert _rows(database) == before


@pytest.mark.parametrize("circuit", [False, True])
def test_tail_consumes_one_answer_at_checkpoint_without_replacing_single_rows(
    batch, tmp_path, circuit
):
    database, archive, release, _ = batch
    member = _fixture(3101, datetime(2026, 2, 3, 19, tzinfo=UTC))
    _seed_legacy(batch, tmp_path, [member], bundled=False)
    before = _rows(database)
    path = database.parent / CURSOR_FILE
    if circuit:
        cursor = load_cursor(path)
        for endpoint in DETAILS:
            entry = history_entries(cursor)["3101", endpoint]
            entry["unit"]["period_recheck"] = True
            entry.update(outcome="unsupported", reason=EMPTY_CIRCUIT_REASON)
            cursor.setdefault("empty_circuits", {})[f"39:2025:{endpoint}"] = dict(
                fixture_ids=[str(i) for i in range(1, 11)], tripped_utc=NOW.isoformat()
            )
        save_cursor(path, cursor)
        export_feeds(database, archive, NOW.date(), "t187-circuit")
    else:
        member.update(dict.fromkeys(DETAILS, []))

    with responses.RequestsMock() as http:
        _register_batch(http, member)
        report = _collect(batch, "t187-one-answer", max_requests=1)
        assert report["requests"] == len(http.calls) == 1
        assert _requested_ids(http) == ["3101"]
    after = _rows(database)
    assert _without_period(after) == _without_period(before)
    assert _flags(after) == {"3101": {("90", 1, 0)}}
    assert _coverage(archive) == dict.fromkeys(DETAILS, 0)
    entries = history_entries(load_cursor(path))
    for endpoint in DETAILS:
        entry = entries["3101", endpoint]
        assert entry["outcome"] == "ok" and entry["period_evidence"]["status"] == "FT"
        assert entry["batch_attempts"] == 1
    uploads = release.uploads.copy()
    with responses.RequestsMock() as http:
        report = _collect(batch, "t187-repeat")
        assert report["requests"] == len(http.calls) == 0
    assert _rows(database) == after
    assert release.uploads == uploads


def test_missing_receipt_is_not_a_status_or_an_authorization(batch, tmp_path):
    database, archive, _, _ = batch
    member = _fixture(3102, datetime(2026, 2, 3, 19, tzinfo=UTC))
    _seed_legacy(batch, tmp_path, [member], bundled=False)
    path = database.parent / CURSOR_FILE
    cursor = load_cursor(path)
    cursor["unsupported"]["39:2025:*"] = "没有权限"
    for entry in history_entries(cursor).values():
        entry["unit"]["period_recheck"] = True
        entry.update(outcome="unsupported", reason=EMPTY_CIRCUIT_REASON)
    save_cursor(path, cursor)
    export_feeds(database, archive, NOW.date(), "t187-denied")
    before = _rows(database)
    with responses.RequestsMock() as http:
        report = _collect(batch, "t187-unauthorized")
        assert report["requests"] == len(http.calls) == 0
    assert report["period_relabel"]["audit_reasons"]["no_batch_receipt"] == 4
    assert _rows(database) == before
