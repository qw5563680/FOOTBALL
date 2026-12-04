import math

import pytest

from zucai.predict.derive import crs, had, ttg
from zucai.predict.hafu_share import HAFU_SELECTIONS
from zucai.scoreboard.markets import (
    SCORE_BUCKETS,
    TOTAL_GOALS_BUCKETS,
    new_market_scores,
    score_bucket,
    total_goals_bucket,
)
from zucai.scoreboard.score import record_key


def distribution():
    grid = [[0.0] * 8 for _ in range(8)]
    for home, away, probability in (
        (4, 3, 0.25),
        (4, 4, 0.125),
        (2, 5, 0.1875),
        (0, 6, 0.0625),
        (1, 0, 0.3125),
        (0, 0, 0.0625),
    ):
        grid[home][away] = probability
    return grid


def blind(_cutoff):
    return {
        "score": (dict.fromkeys(SCORE_BUCKETS, 1 / 31), 129),
        "total_goals": (dict.fromkeys(TOTAL_GOALS_BUCKETS, 1 / 8), 129),
        "half_full_time": (dict.fromkeys(HAFU_SELECTIONS, 1 / 9), 101),
    }


def scored_and_forecast(home=4, away=3):
    grid = distribution()
    fixture = {
        "match_id": "jc:one",
        "batch_id": "earlier",
        "generated_utc": "2026-11-01T10:00:00+00:00",
        "kickoff_utc": "2026-11-01T11:00:00+00:00",
        "league": "英超",
        "model_name": "dixon-coles",
        "model_version": "version-1",
        "model_probabilities": had(grid),
        "forecast_path": "forecasts/2026-11-01/earlier/forecast.json",
        "forecast_sha256": "a" * 64,
    }
    forecast = {**fixture, "status": "predicted", "mode": "prematch", "score_matrix": grid}
    row = {
        **fixture,
        "record_id": record_key(fixture["match_id"], fixture["batch_id"]),
        "home_goals": home,
        "away_goals": away,
        "available_utc": "2026-11-01T13:30:00+00:00",
    }
    return row, forecast


def test_standard_score_and_goal_buckets_include_all_mass():
    score = crs(distribution())
    goals = ttg(distribution())
    assert len(score) == len(SCORE_BUCKETS) == 31
    assert len(goals) == len(TOTAL_GOALS_BUCKETS) == 8
    assert sum(score.values()) == sum(goals.values()) == 1
    assert score_bucket(4, 3) == "胜其他" and score["胜其他"] == 0.25
    assert score_bucket(4, 4) == "平其他" and score["平其他"] == 0.125
    assert score_bucket(2, 5) == "2:5" and score["2:5"] == 0.1875
    assert score_bucket(0, 6) == "负其他" and score["负其他"] == 0.0625
    assert total_goals_bucket(4, 3) == "7+" and goals["7+"] == 0.5625


def test_market_scores_use_exact_freeze_and_preserve_existing_half_full_time_loss():
    row, forecast = scored_and_forecast()
    probabilities = dict(
        zip(HAFU_SELECTIONS, (0.2, 0.0, 0.15, 0.4, 0.05, 0.05, 0.05, 0.05, 0.05), strict=True)
    )
    stored_loss = math.nextafter(-math.log(0.4), math.inf)
    row["half_full_time"] = {
        "status": "scored",
        "actual": "dh",
        "probabilities": probabilities,
        "log_loss": stored_loss,
    }
    wrong = [
        {**forecast, "batch_id": "later"},
        {**forecast, "model_version": "version-2"},
        {**forecast, "forecast_sha256": "b" * 64},
    ]
    cutoffs = []

    def baseline(cutoff):
        cutoffs.append(cutoff)
        return blind(cutoff)

    added, missing = new_market_scores([row], [*wrong, forecast], baseline, [])
    (result,) = added
    assert missing == 0
    assert result["record_id"] == row["record_id"]
    assert cutoffs == [row["generated_utc"]]
    score = result["score"]
    assert score["actual"] == "胜其他"
    assert score["model_log_loss"] == pytest.approx(-math.log(0.25))
    assert score["baseline_log_loss"] == pytest.approx(math.log(31))
    assert score["baseline_n"] == 129
    assert score["top_five_hit"] is True
    assert score["model_hit"] is score["baseline_hit"] is False
    assert score["outcome_log_loss_difference"] == pytest.approx(math.log((13 / 31) / 0.5625))

    goals = result["total_goals"]
    assert goals["actual"] == "7+"
    assert goals["model_log_loss"] == pytest.approx(-math.log(0.5625))
    assert goals["model_hit"] is True
    assert goals["expected_goals"] == 4.75 and goals["actual_goals"] == 7
    assert goals["baseline_n"] == 129

    half = result["half_full_time"]
    assert half["model_log_loss"] == stored_loss
    assert half["actual"] == "dh" and half["model_hit"] is True
    assert half["outcome_log_loss_difference"] == pytest.approx(math.log((1 / 3) / 0.65))
    assert half["baseline_n"] == 101


def test_top_five_uses_exact_score_and_keeps_model_tie_order():
    row, forecast = scored_and_forecast(0, 6)
    (result,), missing = new_market_scores([row], [forecast], blind, [])
    assert not missing
    assert result["score"]["actual"] == "负其他"
    assert result["score"]["top_five_hit"] is False  # 0:0 beats 0:6 for the fifth place.
    assert result["half_full_time"] is None


def test_backfill_skips_missing_and_nonexact_forecasts_and_preserves_existing_rows():
    row, forecast = scored_and_forecast()
    missing_grid = {**forecast, "score_matrix": None}
    wrong_path = {**forecast, "forecast_path": "forecasts/wrong/forecast.json"}

    def baseline(_cutoff):
        pytest.fail("No accepted score should be recomputed")

    assert new_market_scores([row], [missing_grid], baseline, []) == ([], 1)
    assert new_market_scores([row], [wrong_path], baseline, []) == ([], 1)
    assert new_market_scores([row], [forecast], baseline, [{"record_id": row["record_id"]}]) == (
        [],
        0,
    )
    experiment = {**row, "validation_status": "experimental_unadopted"}
    assert new_market_scores([experiment], [forecast], baseline, []) == ([], 0)
