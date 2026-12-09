"""Full metric reports show actual fit quantities without altering legacy output."""

from copy import deepcopy

import numpy as np
import pytest

from zucai.predict.goal_pricing.model import (
    FULL_METRIC_PROFILE,
    LEGACY_METRIC_PROFILE,
    EarnedGoals,
    _Regression,
    earned_feature_names,
)
from zucai.predict.goal_pricing.t164_players import FULL_PLAYER_FEATURES, _fit_ridge
from zucai.predict.goal_pricing.t178_coefficients import (
    ARITHMETIC_NOTE,
    PLAYER_LABELS,
    TEAM_LABELS,
    render_coefficients,
)


def _weights():
    return {
        "team": {
            tier: {
                "n_sides": 11,
                "intercept": 0.25,
                "standardized_coefficients": dict.fromkeys(TEAM_LABELS, 0.125),
            }
            for tier in ("xg", "api", "fd")
        },
        "players": {
            "n_sides": 13,
            "attack_intercept": 1.25,
            "defense_intercept": -0.75,
            "attack": dict.fromkeys(PLAYER_LABELS, 0.25),
            "defense": dict.fromkeys(PLAYER_LABELS, -0.5),
        },
    }


@pytest.mark.parametrize("profile", [None, LEGACY_METRIC_PROFILE])
def test_legacy_report_adds_no_bytes_and_does_not_read_fit_receipts(profile):
    old_report = "# T164 演练版本\n\n既有回放。\n".encode()
    assert old_report + render_coefficients(object(), metric_profile=profile).encode() == old_report


def test_full_report_lists_every_team_tier_and_both_player_directions_in_chinese():
    weights = dict(_weights(), reference_cutoff_utc="2026-07-01T00:00:00+00:00")
    frozen = deepcopy(weights)
    report = render_coefficients(weights, metric_profile=FULL_METRIC_PROFILE)
    assert weights == frozen
    assert len(TEAM_LABELS) == 21 and len(PLAYER_LABELS) == 31
    for key, label in TEAM_LABELS.items():
        assert report.count(f"| {label}（`{key}`） | 0.125000 |") == 3
    for key, label in PLAYER_LABELS.items():
        assert f"| {label}（`{key}`） | 0.250000 | -0.500000 |" in report
    assert "传球成功数（`passes_accurate`）" in report
    assert "扑出点球（仅门将）（`penalties_saved`）" in report
    assert all(f"#### {tier}\n" in report for tier in ("xg", "api", "fd"))
    assert "标准化输入" in report and "每 90 分钟原单位" in report
    assert "2026-07-01T00:00:00+00:00" in report


def test_arithmetic_warning_is_only_on_the_four_approved_player_fields():
    report = render_coefficients(_weights(), metric_profile=FULL_METRIC_PROFILE)
    warnings = [line for line in report.splitlines() if ARITHMETIC_NOTE in line]
    assert len(warnings) == 4
    for key in ("goals", "assists", "goals_conceded", "penalties_scored"):
        assert sum(f"（`{key}`）" in line for line in warnings) == 1


def test_actual_model_receipts_retain_their_feature_order_and_coefficient_units():
    names = earned_feature_names(extended=True, metric_profile=FULL_METRIC_PROFILE)
    assert tuple(TEAM_LABELS) == names
    assert tuple(PLAYER_LABELS) == FULL_PLAYER_FEATURES
    regression = _Regression(np.zeros(len(names)), np.ones(len(names)), np.arange(len(names) + 1))
    team = EarnedGoals(
        {"api": regression}, {"api": 12}, extended=True, metric_profile=FULL_METRIC_PROFILE
    )
    samples = np.random.default_rng(178).normal(size=(12, len(FULL_PLAYER_FEATURES)))
    samples[:, FULL_PLAYER_FEATURES.index("captain")] = 1
    targets = np.column_stack((samples[:, 0] + 2, samples[:, 1] + 1))
    players = _fit_ridge(samples, targets, 1, feature_names=FULL_PLAYER_FEATURES)
    report = render_coefficients(
        {"team": team.coefficients, "players": players.coefficients},
        metric_profile=FULL_METRIC_PROFILE,
    )
    assert "| 被判任意球（`free_kicks_conceded`） | 21.000000 |" in report
    assert "| 是否队长（`captain`） | 0.000000（数据说没用） | 0.000000（数据说没用） |" in report
    attack = players.coefficients["attack"]["passes_accurate"]
    defense = players.coefficients["defense"]["passes_accurate"]
    assert f"| 传球成功数（`passes_accurate`） | {attack:.6f}" in report
    assert f"{defense:.6f}" in report


@pytest.mark.parametrize("value", [0, 0.000999, -0.000999, 0.001, -0.001])
def test_small_coefficient_mark_uses_absolute_value_and_a_strict_threshold(value):
    weights = _weights()
    weights["team"]["xg"]["standardized_coefficients"]["yellow_cards"] = value
    weights["players"]["attack"]["captain"] = value
    weights["players"]["defense"]["captain"] = value
    report = render_coefficients(weights, metric_profile=FULL_METRIC_PROFILE)
    player_row = next(line for line in report.splitlines() if "（`captain`）" in line)
    assert player_row.count("数据说没用") == (2 if abs(value) < 0.001 else 0)
    team_row = next(line for line in report.splitlines() if "（`yellow_cards`）" in line)
    assert ("数据说没用" in team_row) is (abs(value) < 0.001)


def test_absent_tier_and_empty_fit_are_not_misrepresented_as_zero_coefficients():
    weights = _weights()
    del weights["team"]["fd"]
    weights["players"]["n_sides"] = 0
    report = render_coefficients(weights, metric_profile=FULL_METRIC_PROFILE)
    assert "#### fd\n\n该数据档没有训练资料，分量未拟合。" in report
    assert "| 被判任意球（`free_kicks_conceded`） | 未拟合 |" in report
    assert "| 是否队长（`captain`） | 未拟合 | 未拟合 |" in report


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf"), None, True, "0.2"])
@pytest.mark.parametrize("layer", ["team", "attack", "defense"])
def test_nonfinite_or_nonnumeric_fit_quantities_are_rejected(layer, value):
    weights = _weights()
    if layer == "team":
        weights["team"]["api"]["standardized_coefficients"]["passes"] = value
    else:
        weights["players"][layer]["passes"] = value
    with pytest.raises(ValueError, match="有限数值"):
        render_coefficients(weights, metric_profile=FULL_METRIC_PROFILE)


def test_missing_or_unrecognized_indicator_does_not_silently_disappear():
    weights = _weights()
    del weights["players"]["defense"]["penalties_saved"]
    with pytest.raises(ValueError, match="完整指标清单"):
        render_coefficients(weights, metric_profile=FULL_METRIC_PROFILE)
    weights = _weights()
    weights["team"]["xg"]["standardized_coefficients"]["shots_off_target"] = 0
    with pytest.raises(ValueError, match="完整指标清单"):
        render_coefficients(weights, metric_profile=FULL_METRIC_PROFILE)


def test_unknown_profile_is_a_report_configuration_error():
    with pytest.raises(ValueError, match="指标清单无效"):
        render_coefficients(_weights(), metric_profile="unknown")
