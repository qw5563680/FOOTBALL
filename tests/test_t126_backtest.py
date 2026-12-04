"""Exercise the replay report on a checked-in corpus with synthetic late captures."""

from pathlib import Path

import pandas as pd
import pytest

from zucai.predict.backtest import evaluate

CORPUS = Path(__file__).parents[1] / "data/fixtures/t16/train_history.csv"


@pytest.fixture
def late_history():
    history = pd.read_csv(CORPUS)
    for key in ("kickoff_utc", "available_utc"):
        history[key] = pd.to_datetime(history[key], utc=True)
    history["counterpart_id"] = None
    for index, key, counterpart in (
        (35, "jc:sep-linked", "fd:E0:sep-linked"),
        (36, "jc:sep-unlinked", None),
        (62, "jc:oct-linked", "fd:E0:oct-linked"),
    ):
        history.loc[index, ["match_id", "source", "available_source", "counterpart_id"]] = (
            key,
            "jc",
            "captured",
            counterpart,
        )
        history.loc[index, "available_utc"] = history.loc[index, "kickoff_utc"] + pd.Timedelta(
            days=30
        )
    return history


def test_backtest_counts_restored_matches_by_beijing_month_once(late_history):
    before = late_history.copy(deep=True)
    options = {"since": "2026-09-01T00:00Z", "as_of": "2026-09-26T00:00Z"}
    september = evaluate(late_history, {}, **options)
    by_id = {row["match_id"]: row for row in september["predictions"]}
    assert by_id["jc:sep-linked"]["available_source"] == "assumed"
    assert "jc:sep-unlinked" not in by_id
    assert september["restored_fd_result_availability"]["count"] == 1
    assert september["restored_fd_result_availability"]["by_beijing_month"] == {"2026-09": 1}
    assert september["assumed_eval_share"] == sum(
        row["available_source"] == "assumed" for row in by_id.values()
    ) / len(by_id)
    late = evaluate(late_history, {}, **dict(options, as_of="2026-10-22T00:00Z"))
    report = late["restored_fd_result_availability"]
    assert report["count"] == 2
    assert report["by_beijing_month"] == {"2026-09": 1, "2026-10": 1}
    assert "还原了 2 场" in report["note"]
    assert "无 FD 同场关联" in report["note"]
    assert late["assumed_training_share"] > 0
    pd.testing.assert_frame_equal(late_history, before)


@pytest.mark.parametrize("strict", [False, True])
def test_backtest_omits_restore_note_without_applicable_evidence(late_history, strict):
    if not strict:
        late_history["counterpart_id"] = None
    report = evaluate(
        late_history,
        {},
        since="2026-09-01T00:00Z",
        as_of="2026-09-26T00:00Z",
        strict_availability=strict,
    )
    assert "restored_fd_result_availability" not in report
    assert not {row["match_id"] for row in report["predictions"]} & {
        "jc:sep-linked",
        "jc:sep-unlinked",
    }
    if strict:
        assert report["assumed_training_share"] == report["assumed_eval_share"] == 0
