"""Full team metrics are opt-in; legacy goal models retain their exact feature arrays."""

from copy import deepcopy

import numpy as np
import pandas as pd
import pytest

from test_t142_goal_pricing_model import CUTOFF, _rows
from zucai.predict.goal_pricing import model
from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory

ADDED = ("yellow_cards", "red_cards", "passes", "free_kicks", "free_kicks_conceded")


def _full_rows():
    rows = _rows()
    for index, row in enumerate(rows):
        row["match_id"] = f"apif:t178-{index}"
        row["technical_available_utc"] = row["available_utc"]
        row["earned_technical_available_utc"] = row["available_utc"]
        for side in ("home", "away"):
            row[f"{side}_stats"] = {
                **row[f"{side}_stats"],
                "yellow_cards": index % 4,
                "red_cards": index % 2,
                "passes": 200 + index,
                "free_kicks": 4 + index % 3,
                "free_kicks_conceded": index % 5,
            }
    return rows


@pytest.mark.parametrize("tier", model.STAT_TIERS)
@pytest.mark.parametrize("side", ["home", "away"])
def test_full_profile_reads_five_metrics_and_only_fd_has_free_kicks_conceded(tier, side):
    row = {
        "stat_tier": tier,
        f"{side}_stats": {
            "expected_goals": 1.5,
            **dict(zip(ADDED, (2, 1, 431, 12, 9), strict=True)),
        },
    }
    actual_tier, values = model._side_features(
        row, side, extended=True, metric_profile=model.FULL_METRIC_PROFILE
    )
    assert actual_tier == tier
    names = model.earned_feature_names(extended=True, metric_profile=model.FULL_METRIC_PROFILE)
    assert len(values) == len(names) == 21
    assert names[-5:] == ADDED
    observed = dict(zip(names, values, strict=True))
    assert [observed[key] for key in ADDED[:-1]] == [2, 1, 431, 12]
    if tier == "fd":
        assert observed["free_kicks_conceded"] == 9
    else:
        assert np.isnan(observed["free_kicks_conceded"])


def test_full_profile_uses_the_side_provider_tier_and_retains_event_red_duration():
    row = {
        "stat_tier": "xg",
        "away_stat_tier": "fd",
        "home_stats": {"expected_goals": None, "red_cards": 2, "free_kicks_conceded": 17},
        "away_stats": {"red_cards": 1, "free_kicks_conceded": 8},
        "home_events": {"red_fraction": 0.3},
        "away_events": {"red_fraction": 0.1},
    }
    names = model.earned_feature_names(extended=True, metric_profile=model.FULL_METRIC_PROFILE)
    results = {}
    for side, tier in (("home", "api"), ("away", "fd")):
        actual_tier, values = model._side_features(
            row, side, extended=True, metric_profile=model.FULL_METRIC_PROFILE
        )
        assert actual_tier == tier
        results[side] = dict(zip(names, values, strict=True))
    assert results["home"]["red_cards"] == 2
    assert results["home"]["red_fraction"] == 0.3
    assert results["home"]["opponent_red_fraction"] == 0.1
    assert results["away"]["red_cards"] == 1
    assert results["away"]["red_fraction"] == 0.1
    assert results["away"]["opponent_red_fraction"] == 0.3
    assert np.isnan(results["home"]["free_kicks_conceded"])
    assert results["away"]["free_kicks_conceded"] == 8


@pytest.mark.parametrize("missing", [{}, dict.fromkeys(ADDED)])
def test_missing_metrics_stay_missing_and_explicit_zero_remains_observed(missing):
    row = {"stat_tier": "fd", "home_stats": {"shots": 7, **missing}}
    _, values = model._side_features(
        row, "home", extended=True, metric_profile=model.FULL_METRIC_PROFILE
    )
    assert np.isnan(values[-5:]).all()
    row["home_stats"].update(dict.fromkeys(ADDED, 0))
    _, values = model._side_features(
        row, "home", extended=True, metric_profile=model.FULL_METRIC_PROFILE
    )
    assert values[-5:] == [0.0] * 5


@pytest.mark.parametrize("extended", [False, True])
def test_default_and_explicit_legacy_features_and_fits_are_identical(extended):
    rows = _full_rows()
    names = model.earned_feature_names(extended=extended)
    assert len(names) == (16 if extended else 12)
    assert not set(ADDED).intersection(names)
    for row in rows:
        default = model._side_features(row, "home", extended=extended)
        explicit = model._side_features(
            row, "home", extended=extended, metric_profile=model.LEGACY_METRIC_PROFILE
        )
        assert default[0] == explicit[0]
        np.testing.assert_array_equal(default[1], explicit[1])
    default = model.fit_earned_goals(rows, cutoff=CUTOFF, extended=extended)
    explicit = model.fit_earned_goals(
        rows, cutoff=CUTOFF, extended=extended, metric_profile=model.LEGACY_METRIC_PROFILE
    )
    assert default.coefficients == explicit.coefficients
    assert default.targets(rows).tobytes() == explicit.targets(rows).tobytes()


def test_full_fit_reports_all_coefficients_and_missing_columns_have_no_effect():
    rows = _full_rows()
    for row in rows:
        for side in ("home", "away"):
            row[f"{side}_stats"].pop("yellow_cards")
    original = deepcopy(rows)
    fitted = model.fit_earned_goals(
        rows, cutoff=CUTOFF, extended=True, metric_profile=model.FULL_METRIC_PROFILE
    )
    assert fitted.metric_profile == model.FULL_METRIC_PROFILE
    assert set(fitted.coefficients) == set(model.STAT_TIERS)
    for tier, receipt in fitted.coefficients.items():
        coefficients = receipt["standardized_coefficients"]
        assert tuple(coefficients) == model.earned_feature_names(
            extended=True, metric_profile=model.FULL_METRIC_PROFILE
        )
        assert np.isfinite(list(coefficients.values())).all()
        assert coefficients["yellow_cards"] == 0.0
        if tier != "fd":
            assert coefficients["free_kicks_conceded"] == 0.0
        assert receipt["ridge_alpha"] in (1, 3, 10)
    np.testing.assert_equal(fitted.targets(rows).shape, (len(rows), 2))
    assert np.isfinite(fitted.targets(rows)).all()
    assert rows == original
    absent = dict(rows[0], stat_tier="none", home_stats={}, away_stats={})
    assert fitted.targets([absent]).tolist() == [[absent["home_goals"], absent["away_goals"]]]
    assert np.isnan(fitted.targets([absent], require_technical=True)).all()
    with_future_values = deepcopy(rows)
    for row in with_future_values:
        if row["stat_tier"] != "fd":
            row["home_stats"]["free_kicks_conceded"] = 99999
            row["away_stats"]["free_kicks_conceded"] = 99999
    assert fitted.targets(rows).tobytes() == fitted.targets(with_future_values).tobytes()


def test_full_fit_keeps_technical_and_result_cutoffs_strict():
    rows = _full_rows()
    fitted = model.fit_earned_goals(
        rows, cutoff=CUTOFF, extended=True, metric_profile=model.FULL_METRIC_PROFILE
    )
    late_technical = dict(rows[0], earned_technical_available_utc=CUTOFF, home_goals=99)
    late_result = dict(rows[0], available_utc=CUTOFF, home_goals=99)
    later = model.fit_earned_goals(
        [*rows, late_technical, late_result],
        cutoff=CUTOFF,
        extended=True,
        metric_profile=model.FULL_METRIC_PROFILE,
    )
    assert later.coefficients == fitted.coefficients


def test_month_start_technical_form_passes_the_full_profile_to_the_real_fit():
    rows = _full_rows()

    class Corpus:
        first_team_technical_utc = rows[0]["technical_available_utc"]

        def view(self, cutoff, *, with_schedule, extended_technical, metric_profile):
            assert not with_schedule and extended_technical
            assert metric_profile == model.FULL_METRIC_PROFILE
            return rows

    technical = TechnicalFormHistory(rows, Corpus(), metric_profile=model.FULL_METRIC_PROFILE)
    actual = technical.earned_at(CUTOFF)
    expected = model.fit_earned_goals(
        rows,
        cutoff=pd.Timestamp("2026-08-01T00:00Z"),
        extended=True,
        metric_profile=model.FULL_METRIC_PROFILE,
    )
    assert actual.coefficients == expected.coefficients
    assert actual.metric_profile == model.FULL_METRIC_PROFILE
    assert technical.earned_at(CUTOFF + pd.Timedelta(days=10)) is actual


def test_duplicate_metrics_are_excluded_from_every_team_profile():
    # shots_off_target repeats shots - shots_on_target - shots_blocked.
    # passes_accurate repeats passes * pass_accuracy, so neither is an extra input.
    for profile in model.METRIC_PROFILES:
        names = model.earned_feature_names(extended=True, metric_profile=profile)
        assert not {"shots_off_target", "passes_accurate"}.intersection(names)
        assert len(names) == len(set(names))


@pytest.mark.parametrize("profile", ["unknown", "FULL-V1", "", None])
def test_unknown_profiles_and_full_profile_on_legacy_model_are_rejected(profile):
    with pytest.raises(ValueError, match="未知的指标清单"):
        model.fit_earned_goals([], extended=True, metric_profile=profile)
    with pytest.raises(ValueError, match="未知的指标清单"):
        TechnicalFormHistory([], object(), metric_profile=profile)


def test_full_profile_requires_the_extended_t164_model():
    with pytest.raises(ValueError, match="仅用于 T164"):
        model.fit_earned_goals([], metric_profile=model.FULL_METRIC_PROFILE)
