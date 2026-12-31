"""T269: the recent-form layer already sets the gap. The selection may keep it as it is."""

import json
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from test_t157_model import _row
from test_t164_model import Corpus, Personnel
from zucai.predict.goal_pricing.absence_replay import BASELINE
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
from zucai.predict.goal_pricing.model import (
    FULL_METRIC_PROFILE,
    LEGACY_METRIC_PROFILE,
    fit,
)
from zucai.predict.goal_pricing.selection import select_parameters
from zucai.predict.goal_pricing.t164_model import VARIANTS, CandidateFold, Trial
from zucai.predict.goal_pricing.t164_replay import freeze_then_replay
from zucai.predict.goal_pricing.t164_selection import (
    AXES,
    FULL_BASE_COORDINATES,
    choose_candidate,
    tune_trials,
)
from zucai.predict.goal_pricing.t182_selection_audit import comparison_plan
from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory
from zucai.predict.goal_pricing.version_parameters import validate_version_parameters

FROZEN = Path("data/model/goal_pricing_t164-pre.json")


def test_width_is_settled_before_every_other_choice():
    assert AXES[0] == ("widen", (True, False))
    asked = []

    def score(trials):
        asked.append(trials)
        # Every other choice helps only at the plain width, as it did on old matches.
        return [
            3
            - 0.007 * (not t.widen)
            - 0.003 * (t.form_mode == "both" and not t.widen)
            - 0.001 * (t.variant == "t164-b")
            for t in trials
        ]

    chosen, losses, rounds = tune_trials(Trial, score)
    assert {(t.variant, t.widen) for t in asked[0]} == {
        (name, widen) for name in ("t164-a", "t164-b") for widen in (True, False)
    }
    assert all(not t.widen and t.form_mode == "both" for t in chosen.values())
    assert choose_candidate(chosen, losses) == "t164-b"
    assert [r["trials"][0]["config"]["widen"] for r in rounds if r["coordinate"] == "widen"] == [
        True,
        True,
    ]
    # Nothing gained: the present way stays.
    chosen, _, _ = tune_trials(Trial, lambda trials: [3.0] * len(trials))
    assert all(t.widen for t in chosen.values())


def test_candidates_keep_independent_widths_in_later_rounds():
    rounds = []

    def score(trials):
        rounds.append(trials)
        # Only A improves by more than the existing 0.0005 tolerance.
        gain = {"t164-a": 0.0006, "t164-b": 0.0004}
        return [3.0 - (0 if t.widen else gain[t.variant]) for t in trials]

    chosen, _, _ = tune_trials(Trial, score)
    expected = {"t164-a": False, "t164-b": True}
    assert {name: trial.widen for name, trial in chosen.items()} == expected
    assert len(rounds[0]) == 4 and len(rounds) > 1
    assert all(t.widen is expected[t.variant] for trials in rounds[1:] for t in trials)


@pytest.mark.parametrize(
    ("profile", "tried"), [(FULL_METRIC_PROFILE, [True, False]), (LEGACY_METRIC_PROFILE, [True])]
)
def test_the_real_selection_tries_both_settings_and_old_profiles_only_the_present(
    tmp_path, profile, tried
):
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
            return [3.0 - 0.007 * (not t.widen) for t in candidates]

    end = datetime(2026, 12, 6, tzinfo=UTC)
    selected, _, _ = freeze_then_replay(Replay(), tmp_path, end, select_only=True)
    first = selected["candidate_rounds"][:2]
    assert [r["coordinate"] for r in first] == ["widen", "widen"]
    assert all([t["config"]["widen"] for t in r["trials"]] == tried for r in first)
    assert {c["widen"] for c in selected["candidates"].values()} == {tried[-1]}


def test_files_frozen_before_the_switch_keep_the_present_way():
    document = json.loads(FROZEN.read_text(encoding="utf-8"))
    trial = Trial(**document["selected_configuration"])
    assert trial.widen is True and "widen" not in document["selected_configuration"]
    validate_version_parameters(document)
    chosen = {**document["selected_configuration"], "widen": False}
    validate_version_parameters({**document, "selected_configuration": chosen})
    for wrong in (0, "false", None):
        with pytest.raises(ValueError):
            validate_version_parameters(
                {**document, "selected_configuration": {**chosen, "widen": wrong}}
            )
        with pytest.raises(ValueError):
            replace(trial, widen=wrong)
    assert asdict(replace(trial, widen=False))["widen"] is False


def test_the_selection_audit_shows_the_switch_both_ways_on_one_fit():
    parameters, history = select_parameters(
        lambda candidates: [p.half_life_days for p in candidates],
        coordinates=FULL_BASE_COORDINATES,
    )
    for widen in (True, False):
        trial = Trial("t164-b", 10, True, 3, "both", "lineup", 10, widen=widen)
        pair = comparison_plan(parameters, trial, history, neutral_empty=True)["outer_width"]
        assert (pair.use.trial.widen, pair.without.trial.widen) == (False, True)
        assert pair.enabled is (not widen)
        assert pair.use.fit_key() == pair.without.fit_key()
        assert replace(pair.use.trial, widen=True) == replace(pair.without.trial, widen=True)


@pytest.mark.parametrize("variant", VARIANTS)
def test_switched_off_the_fitted_rates_are_priced_as_they_are(variant):
    past = [_row(i) for i in range(24)]
    target = _row(25)
    cutoff = target["kickoff_utc"] - timedelta(hours=5)
    history = TechnicalFormHistory(past, Corpus())
    baseline = fit(past, cutoff, BASELINE)
    trial = Trial(variant, 6, False, 0, "goals", "lineup", 3)

    def folded(model):
        return CandidateFold(
            past,
            model,
            cutoff,
            MotivationSchedule([], {}),
            {},
            technical=history,
            personnel=Personnel(),
        )

    def price(model, widen, match=target):
        return folded(model).predict(replace(trial, widen=widen), [match])[0]

    wider = replace(baseline, dispersion=baseline.dispersion * 1.5)
    kept, plain = price(baseline, True), price(baseline, False)
    # One fit serves both. Only the last step differs.
    assert kept["t164_fit"] == plain["t164_fit"] and plain["t164_fit"]["form_ratios"]
    fold = folded(baseline)
    assert fold.fit(replace(trial, widen=False)) is fold.fit(trial)
    assert kept["score_matrix"] != plain["score_matrix"]
    assert price(wider, True)["score_matrix"] != kept["score_matrix"]
    assert price(wider, False)["score_matrix"] == plain["score_matrix"]
    # The low-score adjustment is not part of the switch.
    lower = replace(baseline, rho=baseline.rho - 0.05)
    assert price(lower, False)["score_matrix"] != plain["score_matrix"]
    # No cup match to learn from: the inner layer answers alone, whatever the switch says.
    cup = dict(target, league="欧冠")
    alone = [price(baseline, widen, cup) for widen in (True, False)]
    assert alone[0] == alone[1] and "fallback" in alone[0]["t164_fit"]
