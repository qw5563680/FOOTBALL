"""Exercise the independent goal model on deterministic offline training rows."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from zucai.predict.derive import crs, had, hafu, ttg
from zucai.predict.goal_pricing import model

CUTOFF = pd.Timestamp("2026-08-03T00:00Z")


def _rows():
    games = []
    for index in range(30):
        kickoff = CUTOFF - pd.Timedelta(days=31 - index)
        home = 1 + index % 3
        away = 1 + (index + 1) % 3
        tier = ("xg", "api", "fd")[index % 3]
        home_stats = {"shots_on_target": 5.0, "shots": 7.0 + index % 4}
        if tier == "xg":
            home_stats["expected_goals"] = 2.0
        games.append(
            dict(
                kickoff_utc=kickoff,
                available_utc=kickoff + pd.Timedelta(hours=3),
                league="英超" if index % 4 else "英足总杯",
                home_id=home,
                away_id=away,
                home_goals=(index % 3 + 1) if index % 4 else 2,
                away_goals=index % 2 + 1,
                ht_home_goals=1,
                ht_away_goals=0,
                home_stats=home_stats,
                away_stats=home_stats,
                stat_tier=tier,
                home_context=dict(rest_days=4, recent14=index % 3, season_games=index),
                away_context=dict(rest_days=6, recent14=2, season_games=index),
            )
        )
    return games


def test_earned_goals_use_three_tiers_and_missing_stats_keep_actual_targets():
    tier_rows = [
        dict(
            home_goals=value,
            away_goals=value,
            stat_tier=tier,
            home_stats=stats,
            away_stats=stats,
        )
        for tier, value, stats in (
            ("xg", 3, {"expected_goals": 2.1, "shots_on_target": 5}),
            ("api", 2, {"shots_on_target": 5}),
            ("fd", 1, {"shots_on_target": 5}),
            ("none", 4, {}),
        )
    ]
    learned = model.fit_earned_goals(tier_rows)
    assert set(learned.coefficients) == {"xg", "api", "fd"}
    np.testing.assert_allclose(learned.targets(tier_rows), [[3, 3], [2, 2], [1, 1], [4, 4]])
    asymmetric = dict(tier_rows[0], away_stats={"shots_on_target": 5}, away_stat_tier="fd")
    np.testing.assert_allclose(learned.targets([asymmetric]), [[3, 1]])
    observed = np.array([[3, 3], [2, 2], [1, 1], [4, 4]], dtype=float)
    estimated = observed + 1.0
    np.testing.assert_array_equal(model.mix_targets(observed, estimated, 0), observed)
    np.testing.assert_array_equal(model.mix_targets(observed, estimated, 0.75), observed + 0.75)


def test_weights_multiply_the_season_and_both_known_coach_changes():
    kickoff = pd.Timestamp("2026-06-30T00:00Z")
    at = pd.Timestamp("2026-07-10T00:00Z")
    fixture = dict(kickoff_utc=kickoff, league="英超", home_id=1, away_id=2)
    parameters = model.Parameters(half_life_days=10, season_discount=0.8, coach_discount=0.7)
    changed_after = pd.Timestamp("2026-07-05T00:00Z")
    supplied = {1: (changed_after, changed_after), 2: (changed_after, changed_after)}
    assert model.training_weights([fixture], at, parameters, supplied).tolist() == pytest.approx(
        [0.5 * 0.8 * 0.7**2]
    )
    supplied[2] = (changed_after, at + pd.Timedelta(hours=1))
    assert model.training_weights([fixture], at, parameters, supplied).tolist() == pytest.approx(
        [0.5 * 0.8 * 0.7]
    )
    assert model.training_weights(
        [fixture], at, model.Parameters(half_life_days=10), supplied
    ).tolist() == pytest.approx([0.5])


def test_same_goal_rates_and_lower_dispersion_move_a_low_fixture_toward_league_mean():
    narrow = model.score_matrix(0.3, 0.3, league_mean=1.3, dispersion=0.7, rho=0.0)
    wide = model.score_matrix(0.3, 0.3, league_mean=1.3, dispersion=1.2, rho=0.0)
    assert narrow.shape == wide.shape == (10, 10)
    assert narrow[1, 1] > wide[1, 1]
    assert np.all(narrow >= 0) and narrow.sum() == pytest.approx(1.0)
    safe_tail = model.score_matrix(6.0, 5.0, league_mean=1.3, dispersion=2.0, rho=0.4)
    assert np.all(safe_tail >= 0) and safe_tail.sum() == pytest.approx(1.0)


def test_fitted_grid_derives_all_markets_and_ignores_unavailable_results():
    rows = _rows()
    fixture = dict(league="英超", home_id=1, away_id=2)
    parameters = model.Parameters()
    state = model.fit(rows, CUTOFF, parameters)
    output = state.predict(fixture)
    grid = output["score_matrix"]
    assert np.asarray(grid).sum() == pytest.approx(1.0)
    for name, expected in (
        ("had", had(grid)),
        ("crs", crs(grid)),
        ("ttg", ttg(grid)),
        ("hafu", hafu(grid, output["half_share"]["share"])),
    ):
        assert output["probabilities"][name] == expected
        assert sum(output["probabilities"][name].values()) == pytest.approx(1.0)
    too_late = dict(rows[0], available_utc=CUTOFF, home_goals=9)
    assert model.fit([*rows, too_late], CUTOFF, parameters).predict(fixture) == output
    prepared = model.prepare(rows, CUTOFF)
    assert model.fit(prepared, CUTOFF, parameters).predict(fixture) == output


def test_joint_fit_converges_with_sparse_old_and_dense_recent_competitions():
    rng = np.random.default_rng(142)
    sizes = np.geomspace(1, 1200, 160).astype(int)
    leagues = np.repeat(np.arange(len(sizes)), sizes)
    hosts, visitors = rng.integers(0, 1000, (2, len(leagues)))
    goals = rng.poisson(np.exp(rng.normal(0.1, 0.6, (len(leagues), 2))))
    weights = np.tile(
        np.exp(-np.linspace(10, 0, len(sizes)))[leagues] * rng.uniform(0.2, 1, len(leagues)), 2
    )
    non_neutral = rng.uniform(size=len(leagues)) > 0.2
    data = SimpleNamespace(
        team_index=dict.fromkeys(range(1000)),
        league_index=dict.fromkeys(range(len(sizes))),
        attack=np.r_[hosts, visitors],
        defense=np.r_[visitors, hosts],
        leagues=np.tile(leagues, 2),
        home=np.r_[non_neutral, np.zeros(len(leagues))],
        actual=goals,
        earned=goals,
    )
    *_, rates = model._fit_strength(data, model.Parameters(shrink=0.5, mix=0), weights)
    residual = np.bincount(data.leagues, weights=weights * (np.exp(rates) - goals.T.ravel()))
    competition_weight = np.bincount(data.leagues, weights=weights)
    np.testing.assert_allclose((residual / competition_weight)[-20:], 0, atol=1e-4)
