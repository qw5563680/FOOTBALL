"""Hand-computed paired summaries for the T134 scoreboard markets."""

from zucai.scoreboard.markets import summarize_markets


def _pair(model, baseline, *, model_hit=True, baseline_hit=False, **details):
    return {
        "model_log_loss": model,
        "baseline_log_loss": baseline,
        "model_hit": model_hit,
        "baseline_hit": baseline_hit,
        "baseline_n": 40,
        **details,
    }


def _row(key, kickoff, league, *, score, total, half=None):
    return {
        "record_id": key,
        "kickoff_utc": kickoff,
        "league": league,
        "score": score,
        "total_goals": total,
        "half_full_time": half,
    }


def test_group_statistics_and_utc_week_interval_match_the_hand_computed_sample():
    rows = [
        _row(
            "a",
            "2026-11-01T23:59:59Z",
            "甲联赛",
            score=_pair(2, 1, top_five_hit=True, outcome_log_loss_difference=0.25),
            total=_pair(1.5, 1, expected_goals=2.25, actual_goals=3),
            half=_pair(0.75, 1, outcome_log_loss_difference=-0.125),
        ),
        _row(
            "b",
            "2026-10-31T16:00:00Z",
            "甲联赛",
            score=_pair(
                3,
                2,
                model_hit=False,
                baseline_hit=True,
                top_five_hit=True,
                outcome_log_loss_difference=0.25,
            ),
            total=_pair(0.5, 2, expected_goals=1.75, actual_goals=1),
        ),
        _row(
            "c",
            "2026-11-01T21:00:00-03:00",  # Monday 00:00 UTC, a different bootstrap block.
            "乙联赛",
            score=_pair(
                1,
                2,
                model_hit=False,
                top_five_hit=False,
                outcome_log_loss_difference=-0.5,
            ),
            total=_pair(1, 1, expected_goals=2, actual_goals=2),
            half=_pair(
                1.5, 2, model_hit=False, baseline_hit=True, outcome_log_loss_difference=-0.25
            ),
        ),
    ]
    summary = summarize_markets(rows, missing_matrix=2)
    assert summary == summarize_markets(reversed(rows), missing_matrix=2)
    assert summary["missing_matrix"] == 2
    assert summary["bootstrap"] == {"unit": "utc_week", "replicates": 2000, "seed": 3301}

    score = summary["total"]["score"]
    assert (score["n"], score["weeks"]) == (3, 2)
    assert score["model_log_loss"] == 2
    assert score["baseline_log_loss"] == 5 / 3
    assert score["difference"] == 1 / 3
    assert score["interval"] == [-1, 1]
    assert (score["model_accuracy"], score["baseline_accuracy"]) == (1 / 3, 1 / 3)
    assert score["top_five_accuracy"] == 2 / 3
    outcome, conditional = (score["decomposition"][part] for part in ("outcome", "conditional"))
    assert outcome == {"difference": 0, "interval": [-0.5, 0.25]}
    assert conditional == {"difference": 1 / 3, "interval": [-0.5, 0.75]}
    assert outcome["difference"] + conditional["difference"] == score["difference"]

    total = summary["total"]["total_goals"]
    assert (total["expected_goals"], total["actual_goals"]) == (2, 2)
    assert total["difference"] == -1 / 3
    assert total["interval"] == [-0.5, 0]
    assert "decomposition" not in total

    half = summary["total"]["half_full_time"]
    assert (half["n"], half["weeks"], half["difference"]) == (2, 2, -0.375)
    assert half["interval"] == [-0.5, -0.25]
    assert half["model_accuracy"] == half["baseline_accuracy"] == 0.5
    assert sum(part["difference"] for part in half["decomposition"].values()) == half["difference"]
    assert summary["leagues"] == {}


def test_league_threshold_uses_its_own_paired_tally_and_one_week_has_an_interval():
    kickoff = "2026-11-03T15:00:00Z"
    rows = [
        _row(
            f"{league}-{index}",
            kickoff,
            league,
            score=_pair(2, 1, top_five_hit=True, outcome_log_loss_difference=0.25),
            total=_pair(0.5, 1, expected_goals=2.5, actual_goals=3),
            half=_pair(1, 2, outcome_log_loss_difference=-0.5) if index else None,
        )
        for league, count in (("刚够", 30), ("未满", 29))
        for index in range(count)
    ]
    summary = summarize_markets(rows, missing_matrix=0)
    assert set(summary["leagues"]) == {"刚够"}
    assert set(summary["leagues"]["刚够"]) == {"score", "total_goals"}
    score = summary["leagues"]["刚够"]["score"]
    assert (score["n"], score["weeks"], score["interval"]) == (30, 1, [1, 1])
    assert score["decomposition"]["outcome"]["interval"] == [0.25, 0.25]


def test_empty_summary_preserves_missing_matrix_count_without_fabricating_metrics():
    summary = summarize_markets([], missing_matrix=4)
    assert summary["missing_matrix"] == 4
    assert summary["leagues"] == {}
    assert set(summary["total"]) == {"score", "total_goals", "half_full_time"}
    for market in summary["total"].values():
        assert market["n"] == market["weeks"] == 0
        assert market["model_log_loss"] is None and market["baseline_log_loss"] is None
        assert market["difference"] is None and market["interval"] is None
        assert market["model_accuracy"] is None and market["baseline_accuracy"] is None
    assert summary["total"]["score"]["top_five_accuracy"] is None
    assert summary["total"]["total_goals"]["expected_goals"] is None
    assert summary["total"]["half_full_time"]["decomposition"]["outcome"] == {
        "difference": None,
        "interval": None,
    }
