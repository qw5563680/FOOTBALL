"""Frozen SFC caps remain separate across periods and formal-model eras."""

import copy
import hashlib
import json
from datetime import UTC, datetime

import pytest

from zucai.formal_model import DIXON_COLES, GOAL_PRICING
from zucai.scoreboard import sfc


def frozen_report(archive, number, cap, *, model=DIXON_COLES, directory=None):
    report = {
        "issue_no": number,
        "generated_utc": "2026-12-07T00:00:00Z",
        "max_lines": cap,
        "pick_nine_max_lines": cap,
        "forecast_batch": (
            {"formal_model": model, "formal_model_version": "t148-v1"}
            if model == GOAL_PRICING
            else {}
        ),
        "rows": [],
    }
    name = f"sfc/{directory or number}/sfc.json"
    path = archive / name
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(report).encode()
    path.write_bytes(raw)
    reference = {"report_path": name, "report_sha256": hashlib.sha256(raw).hexdigest()}
    return report, reference


def settlement(number, reference, hit, *, model=DIXON_COLES):
    return {
        "issue_no": number,
        **reference,
        "report_generated_utc": "2026-12-07T00:00:00Z",
        "settled_utc": "2026-12-08T00:00:00Z",
        "single_hits": 11,
        "combo_all_hit": hit,
        "rows": [],
        **(
            {"formal_model": model, "formal_model_version": "t148-v1"}
            if model == GOAL_PRICING
            else {}
        ),
    }


def aggregate(archive, records, pick_nine):
    summary = sfc._formal_statistics(records, {})
    before = copy.deepcopy(summary)
    sfc._add_multi_statistics(summary, archive, records, pick_nine)
    return before, summary, sfc.render_diagnostics({"sfc": summary})


def test_same_model_caps_are_separate_and_single_statistics_do_not_change(tmp_path):
    records, nine = [], {}
    for number, cap, hit in (("26170", 64, True), ("26171", 864, False)):
        _, reference = frozen_report(tmp_path, number, cap)
        records.append(settlement(number, reference, hit))
        nine[number] = {**reference, "all_hit": hit}
    before, summary, text = aggregate(tmp_path, records, nine)
    assert {key: summary[key] for key in before} == before
    assert summary["multi_by_max_lines"] == {
        "sfc": [
            {"max_lines": 64, "issues": 1, "all_hit": 1, "not_generated": 0},
            {"max_lines": 864, "issues": 1, "all_hit": 0, "not_generated": 0},
        ],
        "pick_nine": [
            {"max_lines": 64, "issues": 1, "all_hit": 1, "not_generated": 0},
            {"max_lines": 864, "issues": 1, "all_hit": 0, "not_generated": 0},
        ],
    }
    for label, hits in (("14 场复式", "全中"), ("任九复式", "九场全中")):
        assert f"{label} · 上限 64 注：已结 1 期，{hits} 1 期。" in text
        assert f"{label} · 上限 864 注：已结 1 期，{hits} 0 期。" in text
        assert f"{label}：已结 2 期" not in text
    assert text.startswith(
        "\n## 14 场胜负彩诊断\n\n" + sfc._render_statistics(before).split("14 场复式")[0]
    )


def test_unavailable_combo_and_unknown_caps_do_not_count_as_misses(tmp_path):
    _, reference = frozen_report(tmp_path, "26170", 64)
    records = [settlement("26170", reference, None)]
    missing = {"report_path": "sfc/missing/sfc.json", "report_sha256": "a" * 64}
    records.append(settlement("26171", missing, True))
    _, summary, text = aggregate(tmp_path, records, {"26171": {**missing, "all_hit": False}})
    groups = summary["multi_by_max_lines"]
    assert groups["sfc"] == [
        {"max_lines": 64, "issues": 1, "all_hit": 0, "not_generated": 1},
        {"max_lines": None, "issues": 1, "all_hit": 1, "not_generated": 0},
    ]
    assert groups["pick_nine"] == [
        {"max_lines": None, "issues": 1, "all_hit": 0, "not_generated": 0}
    ]
    assert "14 场复式 · 上限 64 注：已结 1 期，全中 0 期，复式未生成 1 期。" in text
    assert "14 场复式 · 上限未记录：已结 1 期，全中 1 期。" in text
    assert "任九复式 · 上限未记录：已结 1 期，九场全中 0 期。" in text


def test_formal_model_blocks_each_keep_their_own_cap_groups(tmp_path):
    records, nine = [], {}
    for number, cap, model in (
        ("26170", 64, DIXON_COLES),
        ("26171", 864, DIXON_COLES),
        ("26172", 64, GOAL_PRICING),
        ("26173", 864, GOAL_PRICING),
    ):
        _, reference = frozen_report(tmp_path, number, cap, model=model)
        records.append(settlement(number, reference, cap == 64, model=model))
        nine[number] = {**reference, "all_hit": cap == 864}
    before, summary, text = aggregate(tmp_path, records, nine)
    for model, old in before["by_formal_model"].items():
        group = summary["by_formal_model"][model]
        assert {key: group[key] for key in old} == old
        for kind in ("sfc", "pick_nine"):
            assert [row["max_lines"] for row in group["multi_by_max_lines"][kind]] == [64, 864]
            assert [row["issues"] for row in group["multi_by_max_lines"][kind]] == [1, 1]
    assert "multi_by_max_lines" not in summary
    assert text.count("14 场复式 · 上限 64 注：已结 1 期") == 2
    assert text.count("任九复式 · 上限 864 注：已结 1 期") == 2


def test_cap_comes_from_settlement_reference_not_latest_report(tmp_path):
    _, old = frozen_report(tmp_path, "26170", 64, directory="old")
    frozen_report(tmp_path, "26170", 864, directory="new")
    _, summary, text = aggregate(
        tmp_path,
        [settlement("26170", old, True)],
        {"26170": {**old, "all_hit": True}},
    )
    assert summary["multi_by_max_lines"]["sfc"][0]["max_lines"] == 64
    assert "864" not in text


def test_changed_report_bytes_are_rejected_for_either_family(tmp_path):
    _, reference = frozen_report(tmp_path, "26170", 64)
    (tmp_path / reference["report_path"]).write_text("{}")
    for records, nine in (
        ([settlement("26170", reference, True)], {}),
        ([], {"26170": {**reference, "all_hit": True}}),
    ):
        with pytest.raises(ValueError, match="引用报告 SHA256"):
            aggregate(tmp_path, records, nine)


def test_no_settled_issues_and_cutoff_leave_old_records_untouched(tmp_path, monkeypatch):
    _, reference = frozen_report(tmp_path, "26170", 64)
    record = settlement("26170", reference, True)
    original = copy.deepcopy(record)
    monkeypatch.setattr(sfc, "read_reports", lambda _: [])
    added, summary = sfc.settle(tmp_path, {}, [record], datetime(2026, 12, 7, 12, tzinfo=UTC))
    assert added == [] and record == original
    assert summary["multi_by_max_lines"] == {"sfc": [], "pick_nine": []}
    text = sfc.render_diagnostics({"sfc": summary})
    assert "14 场复式：还没有已结的期。" in text
    assert "任九复式：还没有已结的期。" in text


def test_nine_only_new_model_preserves_existing_single_statistics(tmp_path):
    _, old = frozen_report(tmp_path, "26170", 64)
    _, new = frozen_report(tmp_path, "26171", 864, model=GOAL_PRICING)
    before, summary, text = aggregate(
        tmp_path,
        [settlement("26170", old, True)],
        {"26171": {**new, "all_hit": True}},
    )
    assert {key: summary[key] for key in before} == before
    groups = summary["by_formal_model"]
    assert groups[DIXON_COLES]["issues"] == 1
    assert groups[GOAL_PRICING]["issues"] == 0
    assert groups[GOAL_PRICING]["multi_by_max_lines"]["sfc"] == []
    assert groups[GOAL_PRICING]["multi_by_max_lines"]["pick_nine"] == [
        {"max_lines": 864, "issues": 1, "all_hit": 1, "not_generated": 0}
    ]
    assert "旧模型，到 12 月 7 日止" in text
    assert "新模型，自 12 月 7 日起" in text
    assert text.count("14 场复式 · 上限 64 注") == 1
    assert text.count("任九复式 · 上限 864 注") == 1
