"""T275: draws the score table misses are learned from known results, and only there."""

import json
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from test_t157_model import _row
from test_t157_motivation import match, result
from test_t164_model import Corpus, Personnel
from zucai.predict.base import utc
from zucai.predict.goal_pricing.absence_replay import BASELINE
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
from zucai.predict.goal_pricing.model import (
    FULL_METRIC_PROFILE,
    LEGACY_METRIC_PROFILE,
    fit,
    score_matrix,
)
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.selection import select_parameters
from zucai.predict.goal_pricing.t164_model import VARIANTS, CandidateFold, Trial
from zucai.predict.goal_pricing.t164_replay import freeze_then_replay
from zucai.predict.goal_pricing.t164_selection import AXES, FULL_BASE_COORDINATES, tune_trials
from zucai.predict.goal_pricing.t182_selection_audit import _availability, comparison_plan
from zucai.predict.goal_pricing.t275_draws import (
    OTHER_KINDS,
    RIDGE,
    DrawFactors,
    DrawHistory,
    _fit,
    _fit_shape,
    draw_shares,
    reshape,
    score_tables,
)
from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory
from zucai.predict.goal_pricing.version_parameters import validate_version_parameters

FROZEN = Path("data/model/goal_pricing_t164-pre.json")
FACTORS = DrawFactors(0.03, 0.12, -0.25, dict.fromkeys(OTHER_KINDS, [0.0, 0.0]))
SCORES = np.indices((10, 10)).reshape(2, -1).T
GAPS = (SCORES[:, 0] - SCORES[:, 1]).reshape(10, 10)


@pytest.mark.parametrize("dispersion", [1.0, 1.25])
@pytest.mark.parametrize("rho", [-0.02, 0.0, 0.05, -3.0, 3.0])
def test_shares_and_tables_are_those_of_score_matrix(dispersion, rho):
    rates = np.log(np.random.default_rng(275).uniform(0.05, 5, (60, 2)))
    levels = np.log(np.linspace(0.9, 1.9, len(rates)))
    shares = draw_shares(rates, levels, dispersion=dispersion, rho=rho)
    tables = score_tables(rates, levels, dispersion=dispersion, rho=rho)
    for pair, level, share, batched in zip(rates, levels, shares, tables, strict=True):
        table = score_matrix(
            *np.exp(pair), league_mean=np.exp(level), dispersion=dispersion, rho=rho
        )
        assert batched == pytest.approx(table, abs=1e-12)
        diagonal = np.diag(table)
        assert share == pytest.approx([diagonal[:2].sum(), diagonal[2:].sum()], abs=1e-12)


def test_factors_move_the_diagonal_and_keep_every_other_score_in_proportion():
    table = score_matrix(1.6, 1.1, league_mean=1.3, dispersion=1.0, rho=-0.015)
    before, off = table.copy(), ~np.eye(10, dtype=bool)
    for kind, decided, expected in (
        ("league", False, [0.03, 0.03, *[0.12] * 8]),
        ("league", True, [0.03, 0.03, *[0.12] * 8]),  # A league match never follows the tie rule.
        ("cup", True, [-0.25] * 10),
    ):
        moved = FACTORS.apply(table, kind, decided)
        assert moved.sum() == pytest.approx(1)
        kept = moved[off] / table[off]
        assert np.ptp(kept) < 1e-12
        assert np.log(np.diag(moved) / np.diag(table) / kept[0]) == pytest.approx(expected)
        assert np.array_equal(table, before)
    nothing = replace(FACTORS, low=0.0, high=0.0, tie=0.0)
    for kind in ("league", *OTHER_KINDS):
        assert nothing.apply(table, kind, True) == pytest.approx(table)


def test_other_kinds_move_chance_only_between_scores_with_one_total():
    table = score_matrix(1.9, 0.9, league_mean=1.3, dispersion=1.0, rho=-0.015)
    factors = replace(FACTORS, tie=0.0, kinds={**FACTORS.kinds, "cup": [0.1, 0.16]})
    moved = factors.apply(table, "cup", False)
    assert factors.apply(table, "uefa", False) == pytest.approx(table)
    totals = SCORES.sum(axis=1).reshape(10, 10)
    for total in range(19):
        same = totals == total
        assert moved[same].sum() == pytest.approx(table[same].sum(), abs=1e-15)
        shift = np.log(moved[same] / table[same]) - 0.1 * (GAPS[same] == 0)
        assert np.ptp(shift - 0.16 * GAPS[same] ** 2 / 4) < 1e-12
    # The two pull at each other: alone, the first adds draws and the second takes them away.
    for pair, more in (([0.1, 0.0], True), ([0.0, 0.16], False)):
        alone = replace(factors, kinds={"cup": pair}).apply(table, "cup", False)
        assert (np.trace(alone) > np.trace(table)) == more
        assert (alone[GAPS >= 2].sum() > table[GAPS >= 2].sum()) != more
    # A side that hardly ever scores leaves whole totals without any chance.
    nil = score_tables(np.full((1, 2), -40.0), [0.0], dispersion=1.0, rho=0.0)
    assert reshape(nil, [0.1, 0.16]) == pytest.approx(nil)


def test_known_factors_are_recovered_and_little_evidence_moves_little():
    rng = np.random.default_rng(9)
    shares = np.column_stack((rng.uniform(0.12, 0.25, 4000), rng.uniform(0.02, 0.1, 4000)))
    truth = np.array([0.04, 0.15])
    raised = shares * np.exp(truth)
    observed = raised / (1 - shares.sum(axis=1) + raised.sum(axis=1))[:, None]
    assert _fit(shares, observed, np.full(4000, 1e5)) == pytest.approx(truth, abs=1e-4)
    few = _fit(shares[:40], observed[:40], np.ones(40))
    assert (np.abs(few) < np.abs(truth) / 2).all() and (few > 0).all() and RIDGE == 20
    assert _fit(np.empty((0, 2)), np.empty((0, 2)), np.empty(0)).tolist() == [0, 0]


def test_known_shapes_are_recovered_and_little_evidence_moves_little():
    rates = np.log(np.random.default_rng(3).uniform(0.5, 2.5, (30, 2)))
    tables = score_tables(rates, np.full(30, 0.3), dispersion=1.0, rho=-0.015)
    truth = (0.1, 0.16)
    # Each match ends in every score at once, as often as the true table says.
    seen = reshape(tables, truth).ravel()
    every, goals = np.repeat(tables, 100, axis=0), np.tile(SCORES, (30, 1))
    assert _fit_shape(every, goals, seen * 1e6) == pytest.approx(truth, abs=1e-4)
    few = _fit_shape(every, goals, seen / 10)
    assert (np.abs(few) < np.array(truth) / 2).all()
    assert _fit_shape(np.empty((0, 10, 10)), np.empty((0, 2)), np.empty(0)).tolist() == [0, 0]
    # The table ends at nine goals. One 0:12 teaches what a 0:9 does.
    scores = np.ones((2, 30, 2))
    scores[:, 0] = [[0, 9], [0, 12]]
    nine, twelve = (_fit_shape(tables, goals, np.ones(30)) for goals in scores)
    assert nine[1] > 0 and np.array_equal(nine, twelve)


def test_every_kind_learns_from_its_own_matches_only():
    def learned(cup_goals, other_goals):
        rows = [
            {**match(str(i), 1 + i % 25, league, 1, 2), "available_utc": None}
            for i, league in enumerate(["德国杯", "欧国联"] * 200)
        ]
        goals = np.tile([cup_goals, other_goals], (200, 1))
        history = DrawHistory(
            rows, goals, np.ones(400), np.full(400, 0.3), [], MotivationSchedule([], {})
        )
        return history.factors(np.full((400, 2), 0.3), dispersion=1.0, rho=0.0).kinds

    level, wide = learned((1, 1), (1, 1)), learned((1, 1), (4, 0))
    assert level["cup"] == wide["cup"] and level["national"] != wide["national"]
    assert level["cup"][0] > 0 > level["cup"][1] and wide["national"][1] > 0
    assert level["uefa"] == level["other"] == [0.0, 0.0]


CUP, ROUND = "欧协联", "3rd Qualifying Round"


def _history(first, *, extra=(), schedule=None):
    known = [first, *extra]
    schedule = schedule or MotivationSchedule([], {})
    return DrawHistory([], np.empty((0, 2)), np.empty(0), [], known, schedule)


def test_only_a_decided_first_match_known_in_time_counts():
    second = match("second", 13, CUP, 1, 2, ROUND)
    at = utc(second["kickoff_utc"])
    first = result(match("first", 6, CUP, 2, 1, ROUND), 2, 1)
    assert _history(first).decided_first_leg(second, at)["match_id"] == "first"
    for name, other, clock in (
        ("a drawn first match", {**first, "home_goals": 1}, at),
        ("the same side at home twice", {**first, "home_id": 1, "away_id": 2}, at),
        ("another round", {**first, "round_name": "2nd Qualifying Round"}, at),
        ("another competition", {**first, "league": "欧罗巴"}, at),
        ("over forty days before", {**first, "kickoff_utc": at - timedelta(days=41)}, at),
        ("the result came too late", {**first, "available_utc": at}, at),
        ("a forecast made before it", first, utc(first["available_utc"])),
        ("the match itself", {**second, **first, "match_id": "second"} | second, at),
    ):
        assert _history(other).decided_first_leg(second, clock) is None, name
    assert _history({**first, "kickoff_utc": at - timedelta(days=40)}).decided_first_leg(second, at)


def test_numbered_rounds_friendlies_and_matches_without_a_round_are_no_ties():
    for label in (
        "Group Stage - 3",
        "Group B - 4",
        "League Stage - 5",
        "Regular Season - 7",
        "Friendlies 1",
        "World: Friendly International",
        None,
    ):
        first = result(match("first", 6, CUP, 2, 1, label), 2, 1)
        second = match("second", 13, CUP, 1, 2, label)
        assert _history(first).decided_first_leg(second, utc(second["kickoff_utc"])) is None
    # Rows usually carry no round themselves. The schedule's stored one serves both.
    first, second = result(match("first", 6, CUP, 2, 1), 0, 3), match("second", 13, CUP, 1, 2)
    rounds = {"first": ROUND, "second": ROUND.upper()}
    stored = _history(first, schedule=MotivationSchedule([first, second], {}, rounds))
    assert stored.decided_first_leg(second, utc(second["kickoff_utc"]))["away_goals"] == 3


def test_the_latest_of_two_first_matches_decides():
    old = result(match("old", 3, CUP, 2, 1, ROUND), 4, 0)
    late = result(match("late", 6, CUP, 2, 1, ROUND), 1, 1)
    second = match("second", 13, CUP, 1, 2, ROUND)
    at = utc(second["kickoff_utc"])
    assert _history(old, extra=[late]).decided_first_leg(second, at) is None
    late["home_goals"] = 2
    assert _history(old, extra=[late]).decided_first_leg(second, at)["match_id"] == "late"


def _cup(index, *, home, away, days, goals, label=ROUND):
    row = _row(0, datetime(2025, 8, 1, tzinfo=UTC) + timedelta(days=days))
    return {
        **row,
        "match_id": f"cup:{index}",
        "league": CUP,
        "home_id": home,
        "away_id": away,
        "home_goals": goals[0],
        "away_goals": goals[1],
        "round_name": label,
    }


# Every pair of cup matches is one tie: the first is decided, the second never level.
TIES = [
    _cup(2 * i + leg, home=1 + (i + leg) % 2, away=2 - (i + leg) % 2, days=8 * i + leg, goals=goals)
    for i in range(8)
    for leg, goals in enumerate(((2, 1), (3, 1)))
]
LEVEL = [
    {**_row(i), "home_goals": 2, "away_goals": 2} if i % 3 == 0 else _row(i) for i in range(24)
]


def test_second_matches_are_corrected_on_top_of_their_own_kind():
    goals = np.array([[row["home_goals"], row["away_goals"]] for row in TIES], float)
    goals[3] = 1  # One second match was drawn, 1:1.
    rates = np.random.default_rng(4).uniform(-0.3, 0.7, (len(TIES), 2))
    levels, settings = np.full(len(TIES), 0.3), dict(dispersion=1.0, rho=-0.015)
    history = DrawHistory(
        TIES, goals, np.full(len(TIES), 50.0), levels, TIES, MotivationSchedule([], {})
    )
    factors = history.factors(rates, **settings)
    gap = 0
    for row, score, table in zip(TIES, goals, score_tables(rates, levels, **settings), strict=True):
        if history.decided_first_leg(row, row["kickoff_utc"]):
            # What is left to learn on the very table that this match will get.
            gap += 50 * ((score[0] == score[1]) - np.trace(factors.apply(table, "uefa", True)))
    assert factors.kinds["uefa"] != [0, 0] and factors.tie < 0
    assert gap == pytest.approx(RIDGE * factors.tie, abs=1e-6)


def _fold(rows, cutoff, **changes):
    baseline = replace(fit(rows, cutoff, BASELINE), **changes)
    return CandidateFold(
        rows,
        baseline,
        cutoff,
        MotivationSchedule([], {}),
        {},
        technical=TechnicalFormHistory(rows, Corpus()),
        personnel=Personnel(),
    )


@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("widen", [True, False])
def test_the_switch_only_reshapes_draws_after_one_shared_fit(variant, widen):
    target = _row(25)
    cutoff = target["kickoff_utc"] - timedelta(hours=5)
    second = _cup(99, home=2, away=1, days=74.5, goals=(0, 0))
    first = _cup(98, home=1, away=2, days=70, goals=(1, 0))
    single = {**second, "match_id": "cup:100", "round_name": "Final"}
    fold = _fold([*LEVEL, *TIES, first], cutoff)
    off = Trial(variant, 6, False, 0, "goals", "lineup", 3, widen=widen)
    on = replace(off, draws=True)
    targets = [target, second, single]
    plain, drawn = fold.predict(off, targets), fold.predict(on, targets)
    assert fold.fit(on) is fold.fit(off)
    factors = fold.draw_factors(on)
    # A third of these league matches ended 2:2, and no second match of a tie was level.
    assert factors.high > 0 > factors.tie
    assert factors.kinds["uefa"] != [0, 0] and factors.kinds["cup"] == [0, 0]
    for before, after, kind, decided in zip(
        plain, drawn, ("league", "uefa", "uefa"), (False, True, False), strict=True
    ):
        expected = factors.apply(np.asarray(before["score_matrix"]), kind, decided)
        assert np.asarray(after["score_matrix"]) == pytest.approx(expected, abs=1e-15)
        receipt = after["t164_fit"].pop("draw_factors")
        assert json.loads(json.dumps(receipt)) == receipt  # It is stored with the chosen weights.
        assert receipt == asdict(factors) and after["t164_fit"] == before["t164_fit"]
        leg = after["t164_inputs"].pop("decided_first_leg", None)
        assert leg == (
            {"match_id": "cup:98", "home_goals": 1, "away_goals": 0} if decided else None
        )
        assert after["t164_inputs"] == before["t164_inputs"]
    # An ordinary cup match keeps the chance of every number of goals.
    totals = [
        np.bincount(SCORES.sum(axis=1), np.ravel(rows[2]["score_matrix"]))
        for rows in (plain, drawn)
    ]
    assert totals[0] == pytest.approx(totals[1], abs=1e-15) and plain[2] != drawn[2]
    # What these factors correct is the table as it is priced, so each width learns its own.
    assert factors != fold.draw_factors(replace(on, widen=not widen))


def test_nothing_from_the_target_or_the_future_teaches_the_factors():
    target, trial = _row(25), Trial("t164-b", 6, False, 0, "goals", "lineup", 3, draws=True)
    cutoff = target["kickoff_utc"] - timedelta(hours=5)
    past = [*LEVEL, *TIES]
    later = [{**_row(i), "home_goals": 5, "away_goals": 5} for i in range(25, 40)]
    baseline = fit(past, cutoff, BASELINE)

    def factors(rows, official=None):
        return CandidateFold(
            rows,
            baseline,
            cutoff,
            MotivationSchedule([], {}),
            {},
            official=official,
            technical=TechnicalFormHistory(past, Corpus()),
            personnel=Personnel(),
        ).draw_factors(trial)

    learned = factors(past)
    assert learned == factors([*past, *later]) == factors(past, official=[*past, *later])
    # Without a cup match there is nothing to learn for ties, and the league factors stand alone.
    assert factors(LEVEL).tie == 0
    assert (factors(LEVEL).low, factors(LEVEL).high) == (learned.low, learned.high)


def test_the_selection_asks_last_and_drops_it_only_for_harm():
    assert AXES[-1] == ("draws", (True, False))
    for harm, kept in ((0.0004, True), (0.0006, False)):
        chosen, _, rounds = tune_trials(Trial, lambda ts, h=harm: [3 + h * t.draws for t in ts])
        assert all(trial.draws is kept for trial in chosen.values())
        assert [r["coordinate"] for r in rounds[-2:]] == ["draws", "draws"]


@pytest.mark.parametrize(
    ("profile", "tried"),
    [(FULL_METRIC_PROFILE, [True, False]), (LEGACY_METRIC_PROFILE, [False])],
)
def test_the_real_selection_tries_both_and_old_profiles_only_without(tmp_path, profile, tried):
    class Replay:
        trial_type = Trial
        metric_profile = profile

        def prepare_technical(self):
            return {}

        def fixtures(self, start, end):
            return [dict(match_id="one", kickoff_utc=start + timedelta(days=1))]

        def score_base(self, folds, candidates):
            return [3.0] * len(candidates)

        def score_candidates(self, folds, parameters, candidates):
            return [3.0] * len(candidates)

    end = datetime(2026, 12, 6, tzinfo=UTC)
    selected, _, _ = freeze_then_replay(Replay(), tmp_path, end, select_only=True)
    last = selected["candidate_rounds"][-2:]
    assert [r["coordinate"] for r in last] == ["draws", "draws"]
    assert all([t["config"]["draws"] for t in r["trials"]] == tried for r in last)
    assert {c["draws"] for c in selected["candidates"].values()} == {tried[0]}


def test_files_frozen_before_the_switch_stay_without_it():
    document = json.loads(FROZEN.read_text(encoding="utf-8"))
    trial = Trial(**document["selected_configuration"])
    assert trial.draws is False and "draws" not in document["selected_configuration"]
    validate_version_parameters(document)
    chosen = {**document["selected_configuration"], "draws": True}
    validate_version_parameters({**document, "selected_configuration": chosen})
    for wrong in (0, 1, "true", None):
        with pytest.raises(ValueError):
            validate_version_parameters(
                {**document, "selected_configuration": {**chosen, "draws": wrong}}
            )
        with pytest.raises(ValueError):
            replace(trial, draws=wrong)


def test_the_selection_audit_shows_the_table_with_and_without():
    parameters, history = select_parameters(
        lambda candidates: [p.half_life_days for p in candidates],
        coordinates=FULL_BASE_COORDINATES,
    )
    for draws in (True, False):
        trial = Trial("t164-b", 10, True, 3, "both", "lineup", 10, draws=draws)
        pair = comparison_plan(parameters, trial, history, neutral_empty=True)["draws"]
        assert (pair.use.trial.draws, pair.without.trial.draws) == (True, False)
        assert pair.enabled is draws and pair.use.fit_key() == pair.without.fit_key()
        assert replace(pair.use.trial, draws=False) == pair.without.trial


def test_both_score_table_switches_cover_every_target_in_the_audit():
    target = _row(25)
    inputs = {
        "personnel": {},
        "motivation": {},
        "absence": {},
        "form": {side: {"windows": {}} for side in ("home", "away")},
    }
    coverage = _availability(target, inputs, (set(), set(), set(), set()), NeutralVenues())
    assert coverage["outer_width"] is True
    assert coverage["draws"] is True


def test_league_matches_never_count_as_legs_even_with_the_same_round():
    first = result(match("first", 6, "英超", 2, 1, ROUND), 2, 1)
    second = match("second", 13, "英超", 1, 2, ROUND)
    assert _history(first).decided_first_leg(second, utc(second["kickoff_utc"])) is None


def test_unavailable_results_cannot_change_a_prediction_or_its_evidence():
    second = _cup(99, home=2, away=1, days=74.5, goals=(0, 0))
    cutoff = second["kickoff_utc"] - timedelta(hours=5)
    first = _cup(98, home=1, away=2, days=70, goals=(1, 0))
    first.update(available_utc=cutoff)
    trial = Trial("t164-b", 6, False, 0, "goals", "lineup", 3, draws=True)

    def forecast(goals):
        target = {**second, "away_goals": goals}
        rows = [*LEVEL, *TIES, {**first, "home_goals": goals}, target]
        return _fold(rows, cutoff).predict(trial, [target])[0]

    assert forecast(1) == forecast(4)


def test_scope_without_a_fit_stays_on_the_inner_model():
    target = _cup(98, home=1, away=2, days=74.5, goals=(1, 0))
    fold = _fold(LEVEL, target["kickoff_utc"] - timedelta(hours=5))
    off = Trial("t164-a", 6, False, 0, "goals", "lineup", 3)
    plain = fold.predict(off, [target])
    assert plain[0]["t164_fit"] == {"fallback": "no_training_for_scope"}
    assert fold.predict(replace(off, draws=True), [target]) == plain


def test_the_two_candidates_choose_the_draw_setting_independently():
    chosen, _, _ = tune_trials(
        Trial, lambda ts: [3 + 0.001 * (t.variant == "t164-a" and t.draws) for t in ts]
    )
    assert chosen["t164-a"].draws is False
    assert chosen["t164-b"].draws is True


def test_empty_history_learns_eleven_zeroes_and_leaves_the_table_exactly_unchanged():
    history = DrawHistory([], np.empty((0, 2)), np.empty(0), [], [], MotivationSchedule([], {}))
    zero = history.factors(np.empty((0, 2)), dispersion=1.0, rho=-0.02)
    assert zero == replace(FACTORS, low=0.0, high=0.0, tie=0.0)
    table = score_matrix(0.8, 1.2, league_mean=1.5, dispersion=1.2, rho=-0.02)
    for kind in ("league", *OTHER_KINDS):
        assert np.array_equal(zero.apply(table, kind, True), table)


def test_training_tables_stay_finite_at_both_ends_of_the_clipped_rates():
    rates = np.array([[35.0, 35.0], [-40.0, 35.0], [35.0, -40.0], [-40.0, -40.0]])
    settings = {"dispersion": 2.5, "rho": -0.01}
    with np.errstate(over="raise", invalid="raise"):
        tables = score_tables(rates, np.zeros(4), **settings)
        shares = draw_shares(rates, np.zeros(4), **settings)
    for logs, table, share in zip(rates, tables, shares, strict=True):
        expected = score_matrix(*np.exp(logs), league_mean=1.0, **settings)
        assert table == pytest.approx(expected, abs=1e-12)
        diagonal = np.diag(expected)
        assert share == pytest.approx([diagonal[:2].sum(), diagonal[2:].sum()], abs=1e-12)


def test_the_factors_are_learned_on_the_corrected_goals_not_on_the_base():
    fold = _fold([*LEVEL, *TIES], _row(25)["kickoff_utc"] - timedelta(hours=5))
    trials = [Trial("t164-b", shrinkage, False, 0, "goals", "lineup", 3) for shrinkage in (3, 10)]
    for trial in trials:
        fold.fit(trial)
    # Both start from one base. Only the fitted corrections can tell the two apart.
    assert not np.array_equal(*(fold._training_rates[trial] for trial in trials))
