"""Unknown SFC kickoff uses the known sale end only for baseline generation/publication."""

import json
from collections import Counter
from datetime import timedelta

import pytest

from test_t94_baseline import CUTOFF, game
from test_t94_baseline import session as session
from zucai.coverage_baseline import BaselineHistory
from zucai.digest_coverage import sections
from zucai.forecast_coverage import (
    _row,
    build_coverage,
    latest_coverage,
    published_baselines,
    read_coverage,
)
from zucai.models import SfcIssue

END = CUTOFF + timedelta(hours=2)
SOURCE = {
    "seq": 3,
    "fixture_id": "t106-fixture",
    "match_id": None,
    "home": "国安",
    "away": "叻武里",
    "league": "亚冠精英",
    "mapping": "unmatched",
    "kickoff_basis": "placeholder",
    "kickoff_utc": "2026-11-25T16:00:00Z",
}


@pytest.fixture
def coverage_seed(session, monkeypatch):
    game(session, "jc:history", (0, 0))
    issue = SfcIssue(
        issue_no="26175",
        sale_end_utc=END.isoformat(),
        observed_utc=(CUTOFF - timedelta(hours=1)).isoformat(),
        snapshot=[SOURCE],
    )
    session.add(issue)
    session.flush()
    monkeypatch.setattr("zucai.forecast_coverage.refresh_snapshot", lambda _s, i: i.snapshot)
    return session, issue


def build(session, *, generated=CUTOFF, as_of=CUTOFF, **kwargs):
    return build_coverage(
        session,
        run_id="t106",
        as_of=as_of,
        generated=generated,
        catalog=None,
        skipped=[],
        schedule={},
        batches=[],
        configured_leagues=[],
        **kwargs,
    )


@pytest.mark.parametrize("clock", [SOURCE["kickoff_utc"], None])
def test_unknown_sfc_clock_gets_baseline_only_before_sale_end(coverage_seed, clock):
    session, issue = coverage_seed
    issue.snapshot = [{**SOURCE, "kickoff_utc": clock}]
    document = build(session)
    row = document["sfc"]["26175"][2]
    assert row["baseline"] is not None
    assert row["kickoff_utc"] is None and row["identity"] is None and not row["formal"]
    assert document["sfc_sale_end_utc"]["26175"] == issue.sale_end_utc
    for generated in (END, END + timedelta(seconds=1)):
        ended = build(session, generated=generated)["sfc"]["26175"][2]
        assert ended["baseline"] is None
        assert "停售" in ended["baseline_unavailable"]
    # An absent schedule page is not a known fixture with a missing kickoff.
    assert document["sfc"]["26175"][0]["baseline"] is None


@pytest.mark.parametrize("missing_key", [False, True])
def test_real_snapshot_refresh_keeps_missing_clock_rows_without_fabricating_time(
    session, missing_key
):
    game(session, "jc:history", (0, 0))
    unknown = {**SOURCE, "kickoff_utc": None}
    if missing_key:
        unknown.pop("kickoff_utc")
    normal = {
        **SOURCE,
        "seq": 1,
        "fixture_id": "known-clock",
        "kickoff_basis": "provider",
        "kickoff_utc": (END + timedelta(hours=1)).isoformat(),
    }
    session.add(
        SfcIssue(
            issue_no="26175",
            sale_end_utc=END.isoformat(),
            observed_utc=(CUTOFF - timedelta(hours=1)).isoformat(),
            snapshot=[normal, unknown],
        )
    )
    session.flush()
    document = build(session)
    assert document["sfc"]["26175"][0]["kickoff_utc"] == normal["kickoff_utc"]
    row = document["sfc"]["26175"][2]
    assert row["baseline"] is not None
    assert row["kickoff_utc"] is None
    assert session.get(SfcIssue, "26175").snapshot == [normal, unknown]


def test_real_snapshot_refresh_can_use_known_source_clock_with_absent_current_key(session):
    game(session, "jc:history", (0, 0))
    row = {
        **SOURCE,
        "kickoff_basis": "provider",
        "source_kickoff_utc": (END + timedelta(hours=1)).isoformat(),
    }
    row.pop("kickoff_utc")
    session.add(
        SfcIssue(
            issue_no="26175",
            sale_end_utc=END.isoformat(),
            observed_utc=(CUTOFF - timedelta(hours=1)).isoformat(),
            snapshot=[row],
        )
    )
    session.flush()
    covered = build(session)["sfc"]["26175"][2]
    assert covered["baseline"] is not None
    assert covered["kickoff_utc"] == row["source_kickoff_utc"]


@pytest.mark.parametrize("clock", [None, "absent", "invalid"])
def test_missing_clock_is_not_a_known_future_day_or_lineup_time(clock):
    from zucai.report.sfc import fixture_lineup
    from zucai.sfc_digest import not_yet_note

    row = {**SOURCE, "kickoff_utc": None}
    if clock == "absent":
        row.pop("kickoff_utc")
    elif clock == "invalid":
        row["source_kickoff_utc"] = "旧档未核实时间"
    assert fixture_lineup([row])[0][7] is None
    assert not_yet_note([row], END.isoformat(), CUTOFF) is None


def test_placeholder_clock_cannot_establish_a_future_forecast_day():
    from zucai.sfc_digest import not_yet_note

    row = {**SOURCE, "kickoff_utc": (CUTOFF + timedelta(days=5)).isoformat()}
    assert not_yet_note([row], END.isoformat(), CUTOFF) is None


def freeze(tmp_path, document):
    name = "forecasts/2026-11-26/t106/coverage.json"
    path = tmp_path / name
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(document, ensure_ascii=False))
    run = {"run_id": "t106", "coverage_path": name, "generated_utc": document["generated_utc"]}
    return name, run, {"runs": {"t106": run}}


def test_placeholder_survives_archive_publication_digest_and_prior_lookup(coverage_seed, tmp_path):
    session, _ = coverage_seed
    document = build(session)
    name, run, manifest = freeze(tmp_path, document)
    published = CUTOFF + timedelta(minutes=1)
    publications = {name: {"published_utc": published.isoformat()}}
    assert read_coverage(tmp_path, run) == document
    view = latest_coverage(tmp_path, manifest, published, publications=publications)
    row = view["sfc"]["26175"][2]
    assert row["baseline"] is not None
    _, detail = sections(view, None)
    line = next(line for line in detail if "第 3 场" in line)
    assert "开球时间待核" in line and "基准（无球队信息）" in line
    assert "全部赛事合计" in line and "1 场" in line
    previous = published_baselines(tmp_path, manifest, publications, published)
    assert len(previous) == 1
    # With no newly usable history, carry the published baseline to a later freeze.
    from sqlalchemy import delete

    from zucai.models import Result

    session.execute(delete(Result))
    later = build(session, as_of=published, generated=published, previous_baselines=previous)
    assert later["sfc"]["26175"][2]["baseline_source"]["path"] == name
    expired = build(session, as_of=published, generated=END, previous_baselines=previous)
    assert expired["sfc"]["26175"][2]["baseline"] is None
    late_publications = {name: {"published_utc": END.isoformat()}}
    late_view = latest_coverage(
        tmp_path, manifest, END - timedelta(seconds=1), publications=late_publications
    )
    assert late_view is None
    assert published_baselines(tmp_path, manifest, late_publications, END) == {}


def test_missing_sale_end_and_ended_fixture_do_not_get_placeholder_baseline(session):
    history = BaselineHistory({}, Counter(h=4, d=3, a=2))
    missing = _row(session, SOURCE, "sfc", {}, None, [], CUTOFF, history, ({}, {}))
    assert missing["baseline"] is None
    assert "停售时刻" in missing["baseline_unavailable"]
    ended = _row(
        session,
        {**SOURCE, "source_ended": True},
        "sfc",
        {},
        None,
        [],
        CUTOFF,
        history,
        ({}, {}),
        sale_end=END.isoformat(),
    )
    assert ended["baseline"] is None


def test_corrected_known_kickoff_still_blocks_late_baseline_publication(
    coverage_seed, tmp_path, monkeypatch
):
    session, _ = coverage_seed
    name, _, manifest = freeze(tmp_path, build(session))
    corrected = {**SOURCE, "kickoff_basis": "provider", "kickoff_utc": CUTOFF.isoformat()}
    monkeypatch.setattr(
        "zucai.forecast_coverage.archived_sfc_issues",
        lambda *_args: [
            (None, {"issue_no": "26175", "sale_end_utc": END.isoformat(), "snapshot": [corrected]})
        ],
    )
    monkeypatch.setattr("zucai.forecast_coverage.audit_rows", lambda *_args, **_kwargs: [])
    now = CUTOFF + timedelta(minutes=2)
    view = latest_coverage(
        tmp_path,
        manifest,
        now,
        feed={},
        publications={name: {"published_utc": (CUTOFF + timedelta(minutes=1)).isoformat()}},
    )
    assert view["sfc"]["26175"][2]["baseline"] is None


def test_normal_jc_row_is_byte_identical_to_v1_except_version(session):
    history = BaselineHistory({"杯赛": Counter(h=60, d=25, a=15)}, Counter(h=60, d=25, a=15))
    source = {
        "match_id": "jc:unmapped",
        "jc_num": "周四001",
        "league": "杯赛",
        "home": "主队",
        "away": "客队",
        "kickoff_utc": END.isoformat(),
    }
    row = _row(session, source, "jc", {}, None, [], CUTOFF, history, ({}, {}))
    expected = {
        "match_id": "jc:unmapped",
        "fixture_id": None,
        "seq": None,
        "jc_num": "周四001",
        "league": "杯赛",
        "home": "主队",
        "away": "客队",
        "kickoff_utc": END.isoformat(),
        "identity": None,
        "formal": False,
        "formal_probabilities": None,
        "reason": "本次归档没有该赛事的接口历史赛果",
        "action": "采集维护人核对该赛事的接口赛果与历史归档",
        "baseline": {
            "model_name": "historical-1x2-baseline",
            "model_version": "v1",
            "probabilities": {"h": 0.6, "d": 0.25, "a": 0.15},
            "history_scope": "league",
            "history_count": 100,
        },
    }
    row["baseline"]["model_version"] = "v1"
    assert (
        json.dumps(row, ensure_ascii=False).encode()
        == json.dumps(expected, ensure_ascii=False).encode()
    )
    for clock in (None, (CUTOFF - timedelta(minutes=1)).isoformat()):
        unavailable = _row(
            session, {**source, "kickoff_utc": clock}, "jc", {}, None, [], CUTOFF, history, ({}, {})
        )
        assert unavailable["baseline"] is None
