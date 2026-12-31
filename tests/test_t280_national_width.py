"""T280: national sides get a width of their own. Synthetic fixtures only, no prices."""

from dataclasses import asdict, replace

import numpy as np
import pandas as pd
import pytest

from zucai.predict.goal_pricing import model
from zucai.predict.goal_pricing.model import FULL_METRIC_PROFILE, LevelParameters, Parameters
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.same_level_form import between_national_sides
from zucai.predict.goal_pricing.selection import select_parameters
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.t164_selection import FULL_BASE_COORDINATES, selection_edges
from zucai.predict.goal_pricing.t182_selection_audit import _availability, comparison_plan
from zucai.predict.goal_pricing.version_parameters import validate_version_parameters

CUT = pd.Timestamp("2026-08-01T12:00Z")
FORMAL = Parameters(half_life_days=730)
SAME = LevelParameters(half_life_days=730, national_sd=0.0)
APART = replace(SAME, national_sd=0.6)
NATIONS = range(100, 116)
# Nations lie far apart: the first side scores about four times as often as an even match gives.
STRENGTH = dict(zip(NATIONS, np.linspace(1.5, -1.5, len(NATIONS)), strict=True))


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
def clubs():
    rng = np.random.default_rng(280)
    result = []
    for home in range(12):
        for away in range(12):
            if home != away:
                gap = 0.03 * (away - home)
                goals = rng.poisson(np.exp([0.4 + gap, 0.15 - gap]))
                result.append(_game("德甲", home, away, 60 + home * 12 + away, goals))
    return result


@pytest.fixture(scope="module")
def nations():
    """Every side meets eight others."""
    rng = np.random.default_rng(280)
    result = []
    for step in range(1, 5):
        for i, home in enumerate(NATIONS):
            away = NATIONS[(i + 3 * step) % len(NATIONS)]
            gap = (STRENGTH[home] - STRENGTH[away]) / 2
            goals = rng.poisson(np.exp([0.35 + gap, 0.1 - gap]))
            league = ("世预赛欧洲区", "国际友谊赛")[step % 2]
            result.append(_game(league, home, away, 30 + 40 * step + i, goals))
    return result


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


def _strength(fitted, teams):
    """Attack counts goals scored and defense goals let in, so strength is half the difference."""
    offset = [fitted.team_index[team] for team in teams]
    return (fitted.attack[offset] - fitted.defense[offset]) / 2


def test_width_must_be_valid_and_starts_wider_than_the_clubs():
    assert LevelParameters().national_sd == 0.6 > LevelParameters().shrink
    assert "national_sd" not in asdict(Parameters())
    for wrong in (-0.1, float("nan"), float("inf"), "0.6", None, False):
        with pytest.raises(ValueError, match="参数无效"):
            LevelParameters(national_sd=wrong)


@pytest.mark.parametrize(
    ("league", "expected"),
    [
        ("世界杯", True),
        ("国际友谊赛", True),
        ("国际赛", True),
        ("麒麟杯", True),
        ("欧锦赛21", True),
        ("亚运男足", True),
        ("奥运女足", True),
        ("女亚洲杯", True),
        ("英超", False),
        ("德国杯", False),
        ("欧冠", False),
        ("俱世界杯", False),
        ("解放者杯", False),
        (model.PROMOTION_PLAYOFFS, False),
        ("没登记过的赛事", False),
    ],
)
def test_every_competition_between_national_sides_counts_whatever_age_or_sex(league, expected):
    assert between_national_sides(league) is expected


def test_no_national_side_leaves_every_number_untouched(clubs):
    data = model.prepare(clubs, CUT)
    assert _numbers(model.fit(data, CUT, SAME)) == _numbers(model.fit(data, CUT, APART))
    off = replace(SAME, level_sd=0.0, home_sd=0.0, open_sd=0.0)
    alone = replace(off, national_sd=0.6)
    assert _numbers(model.fit(data, CUT, off)) == _numbers(model.fit(data, CUT, alone))


def test_national_sides_come_out_further_apart_and_nearer_the_truth(clubs, nations):
    data = model.prepare(clubs + nations, CUT)
    same, apart = (model.fit(data, CUT, params) for params in (SAME, APART))
    truth = np.array([STRENGTH[team] for team in NATIONS]) / 2
    before, after = _strength(same, NATIONS), _strength(apart, NATIONS)
    assert np.std(after) > 1.3 * np.std(before)
    assert np.abs(after - truth).mean() < 0.9 * np.abs(before - truth).mean()
    fixture = dict(league="世预赛欧洲区", home_id=NATIONS[0], away_id=NATIONS[-1])
    chance = [fitted.predict(fixture)["probabilities"]["had"]["h"] for fitted in (same, apart)]
    assert chance[1] > chance[0]
    # The clubs share nothing with them except the common mean of the home advantages.
    np.testing.assert_allclose(
        _strength(apart, range(12)), _strength(same, range(12)), atol=2e-3, rtol=0
    )


def test_openness_of_national_sides_is_still_held_by_open_sd(clubs, nations):
    data = model.prepare(clubs + nations, CUT)
    same, apart = (model.fit(data, CUT, params) for params in (SAME, APART))
    offset = [data.team_index[team] for team in NATIONS]
    before, after = (
        np.std((fitted.attack[offset] + fitted.defense[offset]) / 2) for fitted in (same, apart)
    )
    assert after < 1.25 * before


def test_club_in_a_friendly_stays_a_club(clubs, nations):
    guest = _game("国际友谊赛", 3, NATIONS[0], 15, (1, 2))
    data = model.prepare([*clubs, *nations, guest], CUT)
    marked = model._national_sides(data)
    assert {team for team, i in data.team_index.items() if marked[i]} == set(NATIONS)
    # Exactly half is not most of its matches.
    even = [_game("德甲", 50, 0, 20, (0, 0)), _game("国际友谊赛", 50, NATIONS[1], 10, (0, 0))]
    data = model.prepare([*clubs, *nations, *even], CUT)
    assert not model._national_sides(data)[data.team_index[50]]


def test_only_visible_games_decide_the_majority(clubs):
    friendly = _game("国际友谊赛", 50, 3, 10, (0, 0))
    league = _game("德甲", 50, 0, 1, (0, 0)) | {"available_utc": CUT}
    rows = [*clubs, friendly, league]
    # A single friendly is a majority until the league result becomes available.
    before = model.prepare(rows, CUT)
    after = model.prepare(rows, CUT + pd.Timedelta(seconds=1))
    assert model._national_sides(before)[before.team_index[50]]
    assert not model._national_sides(after)[after.team_index[50]]


def test_width_also_works_with_every_other_pull_off(clubs, nations):
    data = model.prepare(clubs + nations, CUT)
    off = replace(SAME, level_sd=0.0, home_sd=0.0, open_sd=0.0)
    formal, alone = (model.fit(data, CUT, p) for p in (FORMAL, replace(off, national_sd=0.6)))
    assert _numbers(formal) == _numbers(model.fit(data, CUT, off))
    assert not alone.team_groups and not alone.group_strengths
    assert np.std(_strength(alone, NATIONS)) > 1.3 * np.std(_strength(formal, NATIONS))
    np.testing.assert_allclose(
        _strength(alone, range(12)), _strength(formal, range(12)), atol=1e-4, rtol=0
    )


def test_width_replaces_shrink_instead_of_adding_to_it(nations):
    data = model.prepare(nations, CUT)
    # With nobody but national sides, their width is simply the shrink of the whole fit.
    inside = model.fit(data, CUT, replace(SAME, national_sd=0.5))
    whole = model.fit(data, CUT, replace(SAME, shrink=0.5))
    assert _numbers(inside) == _numbers(whole)


@pytest.mark.parametrize(("level", "openness"), [(0.0, 0.0), (0.5, 0.1), (0.5, 0.7)])
def test_solution_is_a_minimum_of_the_written_objective(clubs, nations, level, openness):
    rows = clubs + nations
    data = model.prepare(rows, CUT)
    params = replace(APART, level_sd=level, open_sd=openness)
    weights = np.tile(model.training_weights(rows, CUT, params, {}), 2)
    seen = {}

    def record(function, start, **options):
        seen["function"], seen["bounds"] = function, options["bounds"]
        seen["result"] = model.minimize(function, start, **options)
        return seen["result"]

    model._fit_level_strength(data, params, weights, level, 0.1, openness, 0.6, minimize=record)
    x, function = seen["result"].x, seen["function"]
    free = seen["bounds"][:, 0] < seen["bounds"][:, 1]
    rng = np.random.default_rng(280)
    for _ in range(20):
        step = rng.normal(size=len(x)) * free
        assert function(x + 1e-3 * step)[0] > seen["result"].fun < function(x - 1e-3 * step)[0]
        far, small = x + 0.1 * step, 1e-4 * rng.normal(size=len(x)) * free
        slope = (function(far + small)[0] - function(far - small)[0]) / 2
        assert slope == pytest.approx(function(far)[1] @ small, rel=1e-4, abs=1e-10)


def test_search_starts_with_the_width_on_and_drops_it_only_when_clearly_worse():
    assert dict(FULL_BASE_COORDINATES)["national_sd"] == (0.0, 0.4, 0.6, 0.8)

    def chosen(margin):
        return select_parameters(
            lambda candidates: [-margin * (item.national_sd == 0) for item in candidates],
            coordinates=FULL_BASE_COORDINATES,
        )[0]

    assert chosen(0.0) == chosen(0.0004) == LevelParameters()
    assert chosen(0.0005) == LevelParameters()
    assert chosen(0.0006) == LevelParameters(national_sd=0.0)


@pytest.mark.parametrize(("width", "edge"), [(0.0, False), (0.4, True), (0.6, False), (0.8, True)])
def test_edges_name_the_narrowest_and_widest_width_but_not_the_off_state(width, edge):
    found = selection_edges(LevelParameters(national_sd=width))
    assert ("national_sd" in {row["parameter"] for row in found}) is edge


@pytest.mark.parametrize(("chosen", "tested"), [(0.6, 0.6), (0.8, 0.8), (0.0, 0.4)])
def test_report_compares_the_width_with_the_same_model_without_it(chosen, tested):
    parameters = LevelParameters(national_sd=chosen)
    _, trials = select_parameters(
        lambda candidates: [abs(item.national_sd - 0.4) for item in candidates],
        coordinates=FULL_BASE_COORDINATES,
    )
    trial = Trial("t164-a", 10, True, 3, "both", "expected", 10, use_absence_counts=False)
    pair = comparison_plan(parameters, trial, trials, neutral_empty=True)["national_sd"]
    assert pair.label == f"国家队之间的差距另外放宽（{tested:g}／关闭）"
    assert pair.enabled == bool(chosen)
    assert pair.use.parameters == replace(parameters, national_sd=tested)
    assert pair.without.parameters == replace(parameters, national_sd=0.0)
    assert pair.use.trial == pair.without.trial == trial


@pytest.mark.parametrize(
    ("league", "teams", "expected"),
    [("亚洲杯", (1, 9), True), ("亚洲杯", (8, 9), False), ("英超", (1, 9), False)],
)
def test_report_counts_only_national_matches_with_history(league, teams, expected):
    form = {side: {"windows": {}} for side in ("home", "away")}
    inputs = dict(personnel={}, motivation={}, absence={}, form=form)
    target = _game(league, *teams, -1, (0, 0))
    found = _availability(target, inputs, ({1, 2}, set(), set(), set()), NeutralVenues())
    assert found["national_sd"] is expected
    assert found["level_sd"] is (1 in teams)


def test_version_file_needs_the_width_with_the_other_three():
    nine = asdict(LevelParameters())
    document = dict(
        schema_version=1,
        algorithm_family="goal-pricing",
        model_version="t164-v99",
        metric_profile=FULL_METRIC_PROFILE,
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
        parameters=nine,
        data_commit="a" * 40,
        source_pr="synthetic",
        selection_sha256="b" * 64,
    )
    assert validate_version_parameters(document)["parameters"] == nine
    eight = {key: value for key, value in nine.items() if key != "national_sd"}
    with pytest.raises(ValueError, match="版本参数"):
        validate_version_parameters(document | dict(parameters=eight))
