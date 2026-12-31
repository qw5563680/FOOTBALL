"""T278: an item whose halves do not add up is left blank. The rest of the page is kept."""

import hashlib
import json
from datetime import timedelta

import pytest
import responses

from test_stats_batch import NOW, register
from test_stats_batch import batch as batch
from test_t75_2_halves import sample
from test_t75_2_tail import URL, answer, quota, tail
from test_t75_2_tail import full as full
from test_t75_half_statistics import CAPTURED, fixture, raw, set_stat
from test_t167_tail_collection import _fixture
from zucai import stats_tail
from zucai.cloud_feeds import archive_info, export_feeds
from zucai.cloud_stats import write_summary
from zucai.sources.apif_stats import STAT_TYPES, instant, parse_half_statistics
from zucai.stats_halves import (
    DIRECTORY,
    MATURE,
    OLD_REFUSAL,
    RETRY,
    HalfStore,
    read_halves,
    reread,
)

ITEMS = [key for key, _ in STAT_TYPES.values()]
LABELS = "Total Shots", "Offsides", "Goalkeeper Saves", "Corner Kicks"


def _off(document, labels, team=0):
    """Give the first half of these items a number that cannot add up."""
    for label in labels:
        set_stat(document, "statistics_1h", label, 99, team)
    return document


def _doubted(items, off):
    """The same page, with these places of one side's two halves left blank."""
    return [None if ITEMS[place] in off else value for place, value in enumerate(items)]


def test_only_the_item_that_does_not_add_up_is_left_blank():
    plain = sample()
    row = sample(document=_off(json.loads(raw("epl2026")), ["Total Shots"], team=1))
    assert row.outcome == "ok"
    assert row.reason == "上下半场相加不等于全场，空着：away:shots"
    assert row.home_first == plain.home_first and row.home_second == plain.home_second
    assert None not in (plain.away_first[2], plain.away_second[2]) and ITEMS[2] == "shots"
    assert row.away_first == _doubted(plain.away_first, {"shots"})
    assert row.away_second == _doubted(plain.away_second, {"shots"})
    row.validate()
    assert plain.outcome == "ok" and plain.reason == ""


def test_three_items_may_go_and_a_fourth_refuses_the_page():
    document = _off(json.loads(raw("epl2026")), LABELS[:2])
    row = sample(document=_off(document, LABELS[2:3], team=1))
    assert row.outcome == "ok"
    assert row.reason.endswith("空着：home:shots、home:offsides、away:saves")
    row = sample(document=_off(document, LABELS[3:], team=1))
    assert row.outcome == "refused" and row[11:15] == ([], [], [], [])
    assert row.reason == (
        "上下半场相加不等于全场的有 4 项：home:shots、home:offsides、away:corners、away:saves"
    )
    assert not row.reason.endswith(OLD_REFUSAL)


def _old(row, **changes):
    """The row as it was kept while one such item cost the whole match."""
    blank = dict(home_first=[], home_second=[], away_first=[], away_second=[])
    reason = "away:shots" + OLD_REFUSAL
    return row._replace(outcome="refused", reason=reason, **blank, **changes)


def test_old_refusals_are_judged_again_from_their_originals(tmp_path):
    late = (instant(CAPTURED) - MATURE).isoformat()
    early = (instant(CAPTURED) - timedelta(days=3)).isoformat()
    one = json.dumps(_off(json.loads(raw("epl2026")), LABELS[:1], team=1)).encode()
    four = json.dumps(_off(json.loads(raw("epl2026")), LABELS)).encode()
    pages, store = {}, HalfStore(tmp_path)

    def keep(number, page, **changes):
        document = json.loads(page)
        document["parameters"]["fixture"] = str(number)
        body = json.dumps(document).encode()
        place = f"page-{number}"
        pages[place] = body, {}
        known = dict(fixture=number, location=place, sha256=hashlib.sha256(body).hexdigest())
        store.record(row := _old(sample(), **known, kickoff=late)._replace(**changes))
        return row

    keep(1, one)
    keep(2, four)
    keep(3, one, kickoff=early)
    keep(4, four, kickoff=early, attempts=2)
    keep(9, four, kickoff=early)
    other = keep(5, one, reason="半场统计只覆盖部分球队或部分时段")
    gone, changed = keep(6, one), keep(7, one, sha256="0" * 64)
    del pages["page-6"]
    fine = sample()._replace(fixture=8)
    store.record(fine)

    assert reread(store, pages.get) == dict(ok=2, refused=3, unread=2)
    assert store.rows[1].outcome == store.rows[3].outcome == "ok"
    assert store.rows[1].reason == "上下半场相加不等于全场，空着：away:shots"
    assert store.rows[1][:6] == _old(sample(), fixture=1, kickoff=late)[:6]
    for number, attempts in ((2, 1), (4, 2), (9, 1)):
        row = store.rows[number]
        assert (row.outcome, row.attempts, row.captured) == ("refused", attempts, fine.captured)
        assert "有 4 项" in row.reason
    # Only a page that was asked early, and once, is asked again.
    later = instant(CAPTURED) + RETRY
    assert [n for n, row in sorted(store.rows.items()) if row.due(later)] == [9]
    assert [store.rows[n] for n in (5, 6, 7, 8)] == [other, gone, changed, fine]
    # Judged once. Only the pages that could not be read are tried again.
    assert reread(store, pages.get) == dict(unread=2)


@pytest.fixture
def refused(full):
    """Match 103 as the first tail left it: one item off, the whole page refused."""
    db, archive, _, _ = full
    with responses.RequestsMock() as http:
        http.get(URL.format(103), json=_off(answer(103), ["Total Shots"], team=1))
        assert tail(full, "first", limit=1)["requests"] == 1
    path = db.parent / DIRECTORY / "2024-10.jsonl"
    row = read_halves(path.parent)[103]
    path.write_text(json.dumps(_old(row), ensure_ascii=False) + "\n")
    export_feeds(db, archive, NOW.date(), "test")
    return row


def test_a_tail_rereads_the_original_and_asks_only_the_next_match(
    full, refused, tmp_path, monkeypatch
):
    db, archive, _, _ = full
    with responses.RequestsMock() as http:
        http.get(URL.format(102), json=answer(102))
        report = tail(full, "second")
        assert [call.request.url for call in http.calls] == [URL.format(102)]
    assert report["status"] == "complete" and report["half_reread"] == dict(ok=1)
    assert report["half_statistics"]["ok"] == report["half_statistics"]["requests"] == 1
    assert archive_info(archive)["collection"]["stats_tail"]["half_reread"] == dict(ok=1)
    rows = read_halves(archive / DIRECTORY)
    assert rows[103] == refused and rows[102].outcome == "ok"
    assert (archive / DIRECTORY / "2024-10.jsonl").read_bytes() == (
        db.parent / DIRECTORY / "2024-10.jsonl"
    ).read_bytes()
    path = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(path))
    write_summary(report)
    assert "拿原件重读：有数 1 场，照旧不用 0 场，没读到 0 场" in path.read_text()
    with responses.RequestsMock() as http:
        assert "half_reread" not in tail(full, "third") and not http.calls


def test_a_reread_is_saved_without_a_half_time_request(full, refused):
    db, archive, _, _ = full
    _fixture(db, 104, 2026)
    export_feeds(db, archive, NOW.date(), "newer")
    quota(db, 2501)
    packages = HalfStore(archive / DIRECTORY).packages
    with responses.RequestsMock() as http:
        register(http, 104)
        report = tail(full, "other-work", people=False, seasons="2024-2026")
        assert report["requests"] == len(http.calls) == 1
    assert report["tail_stop"] == "halves_reserve" and report["half_reread"] == dict(ok=1)
    store = HalfStore(archive / DIRECTORY)
    assert store.rows == {103: refused} and store.packages == packages


def test_mismatch_list_is_opt_in_and_keeps_the_original_xg_tolerance():
    document = json.loads(raw("epl2026"))
    known = dict(fixture=fixture("epl2026"), captured_utc=CAPTURED)
    set_stat(document, "statistics_1h", "expected_goals", "1.34")
    mismatched = []
    parse_half_statistics(document, mismatched=mismatched, **known)
    assert mismatched == []
    set_stat(document, "statistics_1h", "expected_goals", "1.35")
    with pytest.raises(ValueError, match="home:expected_goals 上下半场相加不等于全场"):
        parse_half_statistics(document, **known)
    rows = parse_half_statistics(document, mismatched=mismatched, **known)
    assert mismatched == ["home:expected_goals"]
    missing = [r for r in rows if r["missing_reason"] == "halves_do_not_add_up"]
    assert [r["record_key"] for r in missing] == [
        "1h:home:expected_goals",
        "2h:home:expected_goals",
    ]
    assert all(r["value"] is None for r in missing)
    assert [r["raw_value"] for r in missing] == ["1.35", "0.56"]


@pytest.mark.parametrize("problem", ["identity", "partial", "invalid"])
def test_an_item_mismatch_does_not_relax_other_validation(problem):
    document = _off(json.loads(raw("epl2026")), LABELS[:1])
    if problem == "identity":
        document["parameters"]["fixture"] = "100"
    elif problem == "partial":
        del document["response"][1]["statistics_2h"]
    else:
        del document["response"][1]["statistics_2h"][0]["value"]
    with pytest.raises(ValueError):
        parse_half_statistics(
            document, fixture=fixture("epl2026"), captured_utc=CAPTURED, mismatched=[]
        )


@pytest.mark.parametrize("previous_checkpoint", [False, True])
def test_reread_is_saved_even_when_the_final_checkpoint_has_zero_requests(
    full, refused, monkeypatch, previous_checkpoint
):
    db, archive, release, _ = full
    if previous_checkpoint:
        _fixture(db, 104, 2026)
        export_feeds(db, archive, NOW.date(), "newer")
        monkeypatch.setattr(stats_tail, "CHECKPOINT_REQUESTS", 1)
    quota(db, 2500 + int(previous_checkpoint))
    release.uploads.clear()
    packages = (archive / DIRECTORY / "packages.json").read_bytes()
    receipts = []
    with responses.RequestsMock() as http:
        if previous_checkpoint:
            register(http, 104)
        report = tail(
            full,
            "no-half-requests",
            people=False,
            seasons="2024-2026",
            publish=lambda path, receipt: receipts.append(receipt),
        )
        assert report["requests"] == len(http.calls) == int(previous_checkpoint)
    assert report["half_reread"] == {"ok": 1}
    assert [r["requests"] for r in receipts] == ([1, 0] if previous_checkpoint else [0])
    if not previous_checkpoint:
        assert not release.uploads
    assert (archive / DIRECTORY / "packages.json").read_bytes() == packages
    assert archive_info(archive)["collection"]["stats_tail"]["half_reread"] == {"ok": 1}
    assert (
        read_halves(archive / DIRECTORY)[103] == read_halves(db.parent / DIRECTORY)[103] == refused
    )


def test_no_reread_means_no_extra_line(tmp_path, monkeypatch):
    path = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(path))
    write_summary({"mode": "tail", "status": "complete", "requests": 0})
    assert "拿原件重读" not in path.read_text()


def test_reread_preserves_exact_metadata_and_retries_unavailable_originals(tmp_path):
    body = json.dumps(_off(json.loads(raw("epl2026")), LABELS[:1], team=1)).encode()
    old = _old(sample(), captured=CAPTURED, attempts=2, sha256=hashlib.sha256(body).hexdigest())
    store = HalfStore(tmp_path)
    store.record(old)

    def unreachable(location):
        raise OSError("offline")

    assert reread(store, unreachable) == {"unread": 1}
    assert store.rows[old.fixture] == old
    assert reread(store, lambda loc: (body, {})) == {"ok": 1}
    new = store.rows[old.fixture]
    assert new[:6] == old[:6] and new[7:11] == old[7:11]
    assert reread(store, lambda loc: pytest.fail("read twice")) == {}


def test_negative_count_keeps_the_existing_invalid_value_reason():
    document = json.loads(raw("epl2026"))
    set_stat(document, "statistics_2h", "Offsides", -1)
    known = dict(fixture=fixture("epl2026"), captured_utc=CAPTURED)
    mismatched = []
    rows = parse_half_statistics(document, mismatched=mismatched, **known)
    assert rows == parse_half_statistics(document, **known) and not mismatched
    row = next(r for r in rows if r["record_key"] == "2h:home:offsides")
    assert row["value"] is None and row["missing_reason"] == "invalid_value"


def test_a_page_with_just_one_count_still_records_the_mismatch():
    document = _off(json.loads(raw("epl2026")), LABELS[:1])
    for side in document["response"]:
        for field in ("statistics_1h", "statistics_2h"):
            for stat in side[field]:
                if side is document["response"][1] or stat["type"] != "Total Shots":
                    stat["value"] = None
    row = sample(document=document)
    assert row.outcome == "ok"
    assert row.reason == "上下半场相加不等于全场，空着：home:shots"
    assert all(vector == [None] * len(ITEMS) for vector in row[11:15])
    assert not row.due(instant(CAPTURED) + RETRY)
