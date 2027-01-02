"""T268: the full version's three extra pulls. Synthetic fixtures only, no prices."""

from dataclasses import asdict, replace

import numpy as np
import pandas as pd
import pytest

from zucai.predict.goal_pricing import model
from zucai.predict.goal_pricing.formal import _team_strengths
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LevelParameters, Parameters
from zucai.predict.goal_pricing.selection import COORDINATES, select_parameters
from zucai.predict.goal_pricing.t157_model import _current_baseline
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.t164_selection import FULL_BASE_COORDINATES, selection_edges
from zucai.predict.goal_pricing.t182_selection_audit import comparison_plan
from zucai.predict.goal_pricing.version_parameters import (
    read_version_parameters,
    validate_version_parameters,
    write_version_parameters,
)

CUT = pd.Timestamp("2026-08-01T12:00Z")
FORMAL = Parameters(half_life_days=730)
OFF = LevelParameters(half_life_days=730, level_sd=0.0, home_sd=0.0, open_sd=0.0, national_sd=0.0)


def _game(league, home, away, age, score):
    kickoff = CUT - pd.Timedelta(days=age)
    return dict(
        league=league,
        home_id=home,
        away_id=away,
        kickoff_utc=kickoff,
        available_utc=kickoff + pd.Timedelta(hours=2),
        home_goals=int(score[0]),
        away_goals=int(score[1]),
        ht_home_goals=int(score[0]) // 2,
        ht_away_goals=int(score[1]) // 2,
    )


@pytest.fixture(scope="module")
def rows():
    """Two divisions with a normal home advantage and a cup that amateurs always host."""
    rng = np.random.default_rng(268)
    result = []
    for league, start in (("德甲", 0), ("德乙", 12)):
        for home in range(12):
            for away in range(12):
                if home != away:
                    gap = 0.03 * (away - home)
                    goals = rng.poisson(np.exp([0.4 + gap, 0.15 - gap]))
                    age = 60 + home * 12 + away
                    result.append(_game(league, start + home, start + away, age, goals))
    for i in range(30):
        goals = rng.poisson([0.5, 3.5])
        result.append(_game("德国杯", 100 + i, i % 24, 30 + i % 3, goals))
    for i in range(6):
        goals = rng.poisson([1.6, 1.1])
        result.append(_game("德国杯", i, 11 - i, 20 + i, goals))
    return result


def _home(fitted, league):
    return fitted.home_advantage[fitted.league_index[league]]


def _numbers(fitted):
    return [
        values.tobytes()
        for values in (
            fitted.attack,
            fitted.defense,
            fitted.log_league_rates,
            fitted.home_advantage,
        )
    ]


def test_formal_parameters_keep_five_fields_and_widths_must_be_valid():
    five = dict(half_life_days=730, mix=0.5, shrink=0.3, season_discount=1.0, coach_discount=1.0)
    assert model.read_parameters(five) == Parameters(**five)
    assert asdict(model.read_parameters(five)) == five
    widths = dict(level_sd=0.3, home_sd=0.0, open_sd=0.05, national_sd=0.0)
    eleven = five | widths | dict(extra_nations=False, extra_clubs=True)
    assert model.read_parameters(eleven) == LevelParameters(**eleven)
    assert asdict(model.read_parameters(eleven)) == eleven
    nan = float("nan")
    for wrong in (dict(level_sd=-0.1), dict(home_sd=nan), dict(open_sd=nan), dict(open_sd=-1)):
        with pytest.raises(ValueError, match="参数无效"):
            LevelParameters(**wrong)
    with pytest.raises(ValueError, match="参数无效"):
        LevelParameters(half_life_days=0)


def test_all_widths_zero_reproduce_the_formal_model_bit_for_bit(rows):
    data = model.prepare(rows, CUT)
    formal, off = model.fit(data, CUT, FORMAL), model.fit(data, CUT, OFF)
    assert _numbers(formal) == _numbers(off)
    assert not off.team_groups and not off.group_strengths
    for fixture in rows[:20] + rows[-20:]:
        assert formal.predict(fixture) == off.predict(fixture)


def test_level_width_in_the_parameters_equals_the_separate_switch(rows):
    data = model.prepare(rows, CUT)
    switch = model.fit(data, CUT, FORMAL, level_sd=0.5)
    inside = model.fit(data, CUT, replace(OFF, level_sd=0.5))
    assert _numbers(switch) == _numbers(inside)
    assert switch.team_groups == inside.team_groups and inside.group_strengths
    # An explicit switch still wins, zero included. The offline T236 trial relies on it.
    closed = model.fit(data, CUT, replace(OFF, level_sd=0.5), level_sd=0.0)
    assert _numbers(closed) == _numbers(model.fit(data, CUT, FORMAL)) and not closed.team_groups


def test_cup_hosted_by_the_weaker_side_no_longer_learns_a_home_disadvantage(rows):
    data = model.prepare(rows, CUT)
    free, pulled = (
        model.fit(data, CUT, replace(OFF, level_sd=0.5, home_sd=width)) for width in (0.0, 0.1)
    )
    assert _home(free, "德国杯") < -0.3 < 0.2 < _home(pulled, "德国杯")
    for league in ("德甲", "德乙"):
        assert abs(_home(pulled, league) - _home(free, league)) < 0.06

    def chance(fitted, league):
        fixture = dict(league=league, home_id=3, away_id=8)
        return fitted.predict(fixture)["probabilities"]["had"]["h"]

    # The same two clubs in the cup, against their own league match as the yardstick.
    assert chance(free, "德国杯") < chance(free, "德甲") - 0.2
    assert chance(pulled, "德国杯") == pytest.approx(chance(pulled, "德甲"), abs=0.02)


def test_home_pull_also_works_without_the_group_layer(rows):
    data = model.prepare(rows, CUT)
    pulled = model.fit(data, CUT, replace(OFF, home_sd=0.1))
    assert _home(pulled, "德国杯") > _home(model.fit(data, CUT, FORMAL), "德国杯") + 1
    assert not pulled.team_groups and not pulled.group_strengths


def test_pull_goes_to_the_common_mean_and_not_to_zero(rows):
    data = model.prepare(rows, CUT)
    tight = model.fit(data, CUT, replace(OFF, level_sd=0.5, home_sd=1e-3)).home_advantage
    assert np.ptp(tight) < 2e-3
    assert 0.1 < tight.mean() < 0.4
    wide = model.fit(data, CUT, replace(OFF, level_sd=0.5, home_sd=1e3)).home_advantage
    free = model.fit(data, CUT, replace(OFF, level_sd=0.5)).home_advantage
    np.testing.assert_allclose(wide, free, atol=1e-4, rtol=0)


def _halves(fitted):
    """How open a team's games are, and how strong it is."""
    return (fitted.attack + fitted.defense) / 2, (fitted.attack - fitted.defense) / 2


@pytest.mark.parametrize("level", [0.0, 0.5])
def test_openness_is_pulled_in_while_strength_stays(rows, level):
    data = model.prepare(rows, CUT)
    base = replace(OFF, level_sd=level, home_sd=0.1)
    free, pulled = (model.fit(data, CUT, replace(base, open_sd=width)) for width in (0.0, 0.05))
    # Nobody in the synthetic leagues is more open than the others. What the free fit finds is luck.
    clubs = [data.team_index[team] for team in range(24)]
    for offset in (clubs[:12], clubs[12:]):
        loose, tight = (np.std(_halves(fitted)[0][offset]) for fitted in (free, pulled))
        assert tight < 0.4 * loose
        loose, tight = (np.std(_halves(fitted)[1][offset]) for fitted in (free, pulled))
        assert tight == pytest.approx(loose, rel=0.08)

    def expected(fitted):
        games = [fitted.predict(row) for row in rows[:132]]
        return np.array([[g["expected_home_goals"], g["expected_away_goals"]] for g in games])

    before, after = expected(free), expected(pulled)
    assert np.std(after.sum(axis=1)) < 0.6 * np.std(before.sum(axis=1))
    assert after.sum() == pytest.approx(before.sum(), rel=0.01)


def test_openness_width_replaces_the_shared_prior_instead_of_adding_to_it(rows):
    data = model.prepare(rows, CUT)
    # Two independent priors of width 0.3 already leave the mean of the pair 0.3 / sqrt(2) wide.
    same = model.fit(data, CUT, replace(OFF, open_sd=0.3 / np.sqrt(2)))
    formal = model.fit(data, CUT, FORMAL)
    np.testing.assert_allclose(same.attack, formal.attack, atol=2e-5, rtol=0)
    np.testing.assert_allclose(same.defense, formal.defense, atol=2e-5, rtol=0)
    assert not same.team_groups and not same.group_strengths
    wide, narrow = (
        np.std(_halves(model.fit(data, CUT, replace(OFF, open_sd=width)))[0])
        for width in (0.5, 0.1)
    )
    assert narrow < np.std(_halves(formal)[0]) < wide


@pytest.mark.parametrize(("level", "openness"), [(0.0, 0.1), (0.5, 0.0), (0.5, 0.1), (0.5, 0.4)])
def test_solution_is_a_minimum_of_the_written_objective(rows, level, openness):
    data = model.prepare(rows, CUT)
    params = replace(OFF, level_sd=level, home_sd=0.1, open_sd=openness)
    weights = np.tile(model.training_weights(rows, CUT, params, {}), 2)
    seen = {}

    def record(function, start, **options):
        seen["function"], seen["bounds"] = function, options["bounds"]
        seen["result"] = model.minimize(function, start, **options)
        return seen["result"]

    model._fit_level_strength(data, params, weights, level, 0.1, openness, minimize=record)
    x, function = seen["result"].x, seen["function"]
    free = seen["bounds"][:, 0] < seen["bounds"][:, 1]
    assert free.all() == bool(level)
    rng = np.random.default_rng(268)
    for _ in range(20):
        step = rng.normal(size=len(x)) * free
        assert function(x + 1e-3 * step)[0] > seen["result"].fun < function(x - 1e-3 * step)[0]
        far, small = x + 0.1 * step, 1e-4 * rng.normal(size=len(x)) * free
        slope = (function(far + small)[0] - function(far - small)[0]) / 2
        assert slope == pytest.approx(function(far)[1] @ small, rel=1e-4, abs=1e-10)


def test_unseen_team_takes_the_same_group_level_in_all_three_readers(rows):
    fitted = model.fit(model.prepare(rows, CUT), CUT, LevelParameters(half_life_days=730))
    level = fitted.group_strengths["德乙"]
    assert level != (0.0, 0.0)
    for league, expected in (("德乙", level), ("没练过的杯赛", (0.0, 0.0))):
        for home, away in ((999, 14), (14, 999)):
            fixture = dict(league=league, home_id=home, away_id=away)
            rate, _, _, logs = _current_baseline(fitted, fixture)
            grid = model.score_matrix(
                *np.exp(logs),
                league_mean=np.exp(rate),
                dispersion=fitted.dispersion,
                rho=fitted.rho,
            )
            np.testing.assert_allclose(grid, fitted.predict_score_matrix(fixture), atol=1e-12)
            row = dict(fixture, expected_home_goals=1.0, expected_away_goals=1.0)
            shown = _team_strengths(row, fitted, 0.0, 0.0)
            side = "home" if home == 999 else "away"
            assert shown[f"{side}_default_strength"]
            assert shown[f"{side}_attack_index"] == pytest.approx(100 * np.exp(expected[0]))
            assert shown[f"{side}_defence_index"] == pytest.approx(100 * np.exp(-expected[1]))


def test_full_search_starts_with_all_pulls_on_and_drops_them_only_when_clearly_worse():
    names = [name for name, _ in FULL_BASE_COORDINATES]
    widths = ["level_sd", "home_sd", "open_sd", "national_sd"]
    switches = ["extra_nations", "extra_clubs"]
    assert names == [*(name for name, _ in COORDINATES), *widths, *switches]
    chosen, trials = select_parameters(
        lambda candidates: [0.0] * len(candidates), coordinates=FULL_BASE_COORDINATES
    )
    assert chosen == LevelParameters()
    assert [row["coordinate"] for row in trials][-8:] == ["half_life_days"] * 8
    assert all(asdict(chosen).keys() == row["parameters"].keys() for row in trials)

    def without(margin):
        return select_parameters(
            lambda candidates: [
                -margin * [item.level_sd, item.home_sd, item.open_sd].count(0)
                for item in candidates
            ],
            coordinates=FULL_BASE_COORDINATES,
        )[0]

    assert without(0.0004) == LevelParameters()
    assert without(0.0006) == LevelParameters(level_sd=0.0, home_sd=0.0, open_sd=0.0)
    five, _ = select_parameters(lambda candidates: [0.0] * len(candidates))
    assert five == Parameters()


def test_edges_name_the_widest_and_tightest_width_but_not_the_off_state():
    def edges(**changes):
        found = selection_edges(LevelParameters(**changes))
        return {row["parameter"]: row["value"] for row in found if row["parameter"].endswith("_sd")}

    assert edges() == edges(level_sd=0.0, home_sd=0.0, open_sd=0.0) == {}
    for picked in (
        dict(level_sd=0.9, home_sd=0.05, open_sd=0.15),
        dict(level_sd=0.15, home_sd=0.2, open_sd=0.05),
    ):
        assert edges(**picked) == picked


@pytest.mark.parametrize(
    ("chosen", "tested"),
    [
        (LevelParameters(), (0.5, 0.1, 0.1)),
        (LevelParameters(level_sd=0.0, home_sd=0.0, open_sd=0.0), (0.9, 0.05, 0.15)),
    ],
)
def test_report_compares_each_pull_with_the_same_model_without_it(chosen, tested):
    _, trials = select_parameters(
        lambda candidates: [-item.level_sd + item.home_sd - item.open_sd for item in candidates],
        coordinates=FULL_BASE_COORDINATES,
    )
    trial = Trial("t164-a", 10, True, 3, "both", "expected", 10, use_absence_counts=False)
    plan = comparison_plan(chosen, trial, trials, neutral_empty=True)
    for key, width in zip(("level_sd", "home_sd", "open_sd"), tested, strict=True):
        pair = plan[key]
        assert pair.enabled == bool(getattr(chosen, key))
        assert pair.use.parameters == replace(chosen, **{key: width})
        assert pair.without.parameters == replace(chosen, **{key: 0.0})
        assert pair.use.trial == pair.without.trial == trial


def _version(profile, parameters):
    document = dict(
        schema_version=1,
        algorithm_family="goal-pricing",
        model_version="t164-v99",
        selected_configuration=dict(
            variant="t164-a",
            shrinkage=10,
            opponent_adjusted=True,
            motivation=0,
            form_mode="both",
            personnel_mode="weighted",
            regularization=10,
            player_shrinkage_matches=5,
            player_half_life_days=180,
        ),
        weights={},
        parameters=parameters,
        data_commit="a" * 40,
        source_pr="synthetic",
        selection_sha256="b" * 64,
    )
    return document | (dict(metric_profile=profile) if profile else {})


def test_version_file_carries_the_widths_only_in_the_full_version(tmp_path):
    nine, five = asdict(LevelParameters()), asdict(Parameters())
    path = tmp_path / "version.json"
    write_version_parameters(path, _version(FULL_METRIC_PROFILE, nine))
    assert read_version_parameters("t164-v99", path=path).parameters == LevelParameters()
    for profile in (None, FULL_METRIC_PROFILE):
        assert validate_version_parameters(_version(profile, five))["parameters"] == five
    half = {key: value for key, value in nine.items() if key != "open_sd"}
    for profile, wrong in ((None, nine), (FULL_METRIC_PROFILE, half), (None, half)):
        with pytest.raises(ValueError, match="版本参数"):
            validate_version_parameters(_version(profile, wrong))
