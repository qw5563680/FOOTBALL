"""T177 explains frozen predictions without changing their values or display order."""

from copy import deepcopy
from datetime import UTC, datetime

import pytest

from zucai.digest_views import _batch_section, _market_gap_line
from zucai.formal_model import DIXON_COLES, GOAL_PRICING

NOW = datetime(2026, 12, 9, tzinfo=UTC)
READING = (
    "读法：胜平负看好的方向和比分第一名可以不一样，不是算错。"
    "胜平负是把同一方向的所有比分加在一起；单个比分各自只有一成上下，"
    "所以平局比分常排第一。本表这样的有 {count} 场：{matches}。"
)


def _row(number, *, probabilities=None, score="1:1", **fields):
    return {
        "match_id": f"jc:t177-{number}",
        "jc_num": f"周三{number:03}",
        "kickoff_utc": "2026-12-10T12:00:00Z",
        "league": "测试联赛",
        "home": f"主队{number}",
        "away": f"客队{number}",
        "status": "predicted",
        "model_name": DIXON_COLES,
        "model_version": "frozen-v1",
        "model_probabilities": probabilities or {"h": 0.5, "d": 0.25, "a": 0.25},
        "top_scores": [
            {"score": score, "probability": 0.12},
            {"score": "2:0", "probability": 0.11},
            {"score": "0:1", "probability": 0.10},
        ],
        "score_matrix": [[0.1, 0.1, 0.1], [0.1, 0.2, 0.1], [0.1, 0.1, 0.1]],
        "market": {
            "probabilities": {"h": 0.25, "d": 0.5, "a": 0.25},
            "snapshot_utc": "2026-12-09T00:00:00Z",
        },
        **fields,
    }


def _render(rows, formal):
    batch = {
        "batch_id": "t177-frozen",
        "generated_utc": NOW.isoformat(),
        "formal_model": GOAL_PRICING if formal else DIXON_COLES,
        "formal_model_version": "t142-v1" if formal else None,
        "predictions": rows,
    }
    if not formal:
        batch["formal_fallback_reason"] = "goal_pricing_timeout"
    return _batch_section(
        "forecasts/t177/forecast.json", batch, None, NOW, {}, set(), {}, display_rows=rows
    )


@pytest.mark.parametrize("formal", [True, False], ids=["formal", "fallback"])
def test_two_mismatches_are_explained_in_table_order_and_excluded_rows_do_not_count(formal):
    rows = [
        _row(3, probabilities={"h": 0.25, "d": 0.25, "a": 0.5}),
        _row(1, score="2:0"),
        _row(4, status="excluded", reason="缺少模型"),
        _row(2),
    ]
    original = deepcopy(rows)
    lines = _render(rows, formal)
    table_rows = [line for line in lines if line.startswith("| 周三")]
    assert [line.split(" | ")[0].removeprefix("| ") for line in table_rows] == [
        "周三001",
        "周三002",
        "周三003",
        "周三004",
    ]
    assert [line for line in lines if line.startswith("读法：胜平负")] == [
        READING.format(count=2, matches="周三002、周三003")
    ]
    assert "50.00% / 25.00% / 25.00%" in table_rows[1]
    assert "25.00% / 25.00% / 50.00%" in table_rows[2]
    assert "1:1 12.00%；2:0 11.00%；0:1 10.00%" in table_rows[1]
    assert "未生成（缺少模型）" in table_rows[3]
    assert lines.index(READING.format(count=2, matches="周三002、周三003")) > lines.index(
        table_rows[-1]
    )
    assert rows == original


@pytest.mark.parametrize("formal", [True, False], ids=["formal", "fallback"])
def test_matching_directions_and_unavailable_predictions_do_not_add_the_reading(formal):
    rows = [
        _row(1, score="3:1"),
        _row(2, probabilities={"h": 0.25, "d": 0.5, "a": 0.25}),
        _row(3, probabilities={"h": 0.25, "d": 0.25, "a": 0.5}, score="1:3"),
        _row(4, status="excluded", reason="缺少模型"),
        _row(5, top_scores=[]),
    ]
    assert not any(line.startswith("读法：胜平负") for line in _render(rows, formal))


@pytest.mark.parametrize("formal", [True, False], ids=["formal", "fallback"])
def test_missing_jc_number_uses_the_matchup_in_both_new_sentences(formal):
    row = _row(1, jc_num=None, home="甲队", away="乙队")
    lines = _render([row], formal)
    label = "正式模型" if formal else "球队模型"
    assert READING.format(count=1, matches="甲队 VS 乙队") in lines
    assert (
        f"{label}与市场参考差距最大的方向：甲队 VS 乙队，主胜，{label}高 25.0 个百分点。" in lines
    )


@pytest.mark.parametrize("formal", [True, False], ids=["formal", "fallback"])
def test_direction_uses_the_displayed_probabilities_and_first_frozen_score(formal):
    # The stored matrix and market favor a draw. The displayed model favors home.
    # Do not derive a different ranking from either or re-sort the frozen scores.
    row = _row(1, score="10:2")
    row["top_scores"][1] = {"score": "1:1", "probability": 0.3}
    lines = _render([row], formal)
    assert not any(line.startswith("读法：胜平负") for line in lines)
    table_row = next(line for line in lines if line.startswith("| 周三001"))
    assert "10:2 12.00%；1:1 30.00%；0:1 10.00%" in table_row


@pytest.mark.parametrize("formal", [True, False], ids=["formal", "fallback"])
def test_tied_model_probabilities_keep_home_draw_away_precedence(formal):
    row = _row(1, probabilities={"h": 0.5, "d": 0.5, "a": 0.0}, score="1:0")
    assert not any(line.startswith("读法：胜平负") for line in _render([row], formal))


@pytest.mark.parametrize("model_label", ["正式模型", "球队模型"])
def test_gap_identifies_the_match_and_preserves_percentage_point_arithmetic(model_label):
    row = _row(
        4,
        home="埃因霍温",
        away="马竞",
        probabilities={"h": 0.5005, "d": 0.23, "a": 0.2695},
        market={"probabilities": {"h": 0.2168, "d": 0.3166, "a": 0.4666}},
    )
    assert _market_gap_line([row], model_label=model_label) == [
        f"{model_label}与市场参考差距最大的方向：周三004 埃因霍温 VS 马竞，"
        f"主胜，{model_label}高 28.4 个百分点。",
        "",
    ]


def test_gap_ties_choose_the_displayed_first_match_then_home_draw_away():
    later = _row(2, probabilities={"h": 0.25, "d": 0.5, "a": 0.25})
    later["market"]["probabilities"] = {"h": 0.25, "d": 0.25, "a": 0.5}
    first = _row(1)
    assert _market_gap_line([later, first]) == [
        "球队模型与市场参考差距最大的方向：周三001 主队1 VS 客队1，"
        "主胜，球队模型高 25.0 个百分点。",
        "",
    ]


def test_gap_retains_the_market_higher_side_and_missing_market_behavior():
    row = _row(1, probabilities={"h": 0.25, "d": 0.25, "a": 0.5})
    row["market"]["probabilities"] = {"h": 0.625, "d": 0.125, "a": 0.25}
    assert _market_gap_line([row])[0] == (
        "球队模型与市场参考差距最大的方向：周三001 主队1 VS 客队1，主胜，市场参考高 37.5 个百分点。"
    )
    row["market"] = None
    assert _market_gap_line([row]) == []
