"""T75-2 offline originals, storage contract, retry boundaries and season circuit."""

import hashlib
import json
from collections import Counter
from datetime import timedelta
from types import SimpleNamespace

import pytest

from test_t75_half_statistics import CAPTURED, INDEX, fixture, raw, set_stat
from zucai.sources.apif_stats import STAT_TYPES, instant, parse_half_statistics
from zucai.stats_halves import HalfStore, collect_halves, observation, read_halves


def install(changes):
    for path, data in changes.items():
        if data is None:
            path.unlink()
        else:
            path.write_bytes(data)


def sample(case="epl2026", *, document=None):
    data = raw(case) if document is None else json.dumps(document).encode()
    return observation(
        fixture(case), 1, CAPTURED, hashlib.sha256(data).hexdigest(), "offline", raw=data
    )


def test_roundtrip_four_originals_and_only_rewrite_changed_months(tmp_path):
    store = HalfStore(tmp_path)
    for case in reversed(INDEX["cases"]):
        store.record(sample(case))
    store.write(None, install)
    rows = read_halves(tmp_path)
    assert len(rows) == 4
    for case, entry in INDEX["cases"].items():
        row = rows[int(entry["fixture_id"])]
        assert len(row) == 16 and row.sha256 == entry["half_sha256"]
        parsed = parse_half_statistics(raw(case), fixture=fixture(case), captured_utc=CAPTURED)
        if case == "epl2023":
            assert row.outcome == "none" and not parsed and row[11:15] == ([], [], [], [])
            continue
        assert row.outcome == "ok"
        expected = {r["record_key"]: r["value"] for r in parsed}
        for vector, group in zip(
            row[11:15], ["1h:home", "2h:home", "1h:away", "2h:away"], strict=True
        ):
            assert len(vector) == 19
            assert vector == [expected.get(f"{group}:{key}") for key, _ in STAT_TYPES.values()]
            assert all(type(v) is not float or not v.is_integer() for v in vector)
            if case == "epl2026":
                assert vector[6] is None
    store.record(row)
    store.write(None, lambda _: pytest.fail("no change"))
    store.record(row._replace(attempts=2))
    changes = {}
    store.write(None, changes.update)
    assert list(changes) == [tmp_path / f"{row.month}.jsonl"]


def test_sorted_numeric_id_move_and_duplicate_across_months(tmp_path):
    store = HalfStore(tmp_path)
    original = sample()
    for key in (101, 2):
        store.record(original._replace(fixture=key))
    store.write(None, install)
    assert list(read_halves(tmp_path)) == [2, 101]
    new = original._replace(fixture=101, kickoff="2026-10-01T00:01:00Z")
    store.record(new)
    store.write(None, install)
    assert read_halves(tmp_path)[101] == new
    (tmp_path / f"{original.month}.jsonl").write_text(
        json.dumps(original._replace(fixture=101)) + "\n"
    )
    with pytest.raises(ValueError, match="重复"):
        read_halves(tmp_path)


@pytest.mark.parametrize(
    "index,value",
    [
        (0, True),
        (2, "2026"),
        (5, "bad"),
        (6, "unknown"),
        (7, False),
        (8, "2026-01-02"),
        (9, "x" * 64),
        (10, 0),
        (11, []),
        (13, [True] * 19),
        (15, None),
    ],
)
def test_reject_malformed_rows(tmp_path, index, value):
    row = list(sample())
    path = tmp_path / (row[5][:7] + ".jsonl")
    row[index] = value
    path.write_text(json.dumps(row))
    with pytest.raises(ValueError):
        read_halves(tmp_path)


@pytest.mark.parametrize(
    "name,trim", [("2026-08", True), ("2026-07", False), ("2026-13", False), ("extra", False)]
)
def test_reject_columns_or_filename(tmp_path, name, trim):
    row = sample()
    (tmp_path / f"{name}.jsonl").write_text(json.dumps(row[:-1] if trim else row))
    with pytest.raises(ValueError):
        read_halves(tmp_path)


def test_refused_sum_and_broken_envelope():
    doc = json.loads(raw("epl2026"))
    # One item is only left blank (T278). A page with four of them is not used.
    for label in ("Total Shots", "Offsides", "Goalkeeper Saves", "Corner Kicks"):
        set_stat(doc, "statistics_1h", label, 999)
    row = sample(document=doc)
    assert row.outcome == "refused" and "上下半场相加不等于全场" in row.reason
    assert row[11:15] == ([], [], [], [])
    doc["response"].pop()
    assert sample(document=doc).outcome == "error"


@pytest.mark.parametrize(
    "outcome,days,attempts,due",
    [
        ("ok", 1, 1, False),
        ("none", 13, 1, True),
        ("none", 14, 1, False),
        ("none", 8, 2, False),
        ("refused", 13, 1, True),
        ("refused", 14, 1, False),
        ("refused", 8, 2, False),
        ("error", 15, 1, True),
        ("error", 22, 2, True),
        ("error", 29, 3, False),
    ],
)
def test_retry_boundary(outcome, days, attempts, due):
    captured = instant(CAPTURED)
    row = sample()._replace(
        outcome=outcome, kickoff=(captured - timedelta(days=days)).isoformat(), attempts=attempts
    )
    assert not row.due(captured + timedelta(days=7, microseconds=-1))
    assert row.due(captured + timedelta(days=7)) is due


@pytest.mark.parametrize(
    "days,attempts,success,stopped",
    [
        (14, 1, False, True),
        (1, 1, False, False),
        (8, 2, False, True),
        (15, 1, True, False),
    ],
)
def test_only_ten_mature_misses_and_no_success_stop_a_season(
    tmp_path, days, attempts, success, stopped
):
    store = HalfStore(tmp_path)
    now = instant(CAPTURED)
    game = fixture("epl2026")
    missing = sample("epl2023")._replace(
        season=2026, attempts=attempts, kickoff=(now - timedelta(days=days)).isoformat()
    )
    for i in range(1, 11):
        store.record(missing._replace(fixture=i))
    if success:
        store.record(sample()._replace(fixture=11))
    report = {}
    source = SimpleNamespace(
        now=lambda: now, quota=SimpleNamespace(describe=lambda: {"remaining_quota": 2500})
    )
    from zucai.stats_tail import TailPaused

    queue = collect_halves(store, [game], source, None, report, Counter())
    if stopped:
        assert not list(queue)
    else:
        with pytest.raises(TailPaused, match="halves_reserve"):
            next(queue)
    assert report["half_statistics"]["stopped_seasons"] == ([[39, 2026]] if stopped else [])
    assert report["half_statistics"]["remaining"] == int(not stopped)
