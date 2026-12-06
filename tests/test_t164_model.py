"""Check the full candidate with a constructed, cutoff-frozen model and evidence."""

import json
from datetime import timedelta

import numpy as np
import pytest

from test_t142_history import _fixture, _stat, db_session  # noqa: F401
from test_t157_model import _row
from zucai.predict.goal_pricing import t164_model
from zucai.predict.goal_pricing.absence_replay import BASELINE
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
from zucai.predict.goal_pricing.model import fit
from zucai.predict.goal_pricing.technical_form import TechnicalFormHistory


class Corpus:
    def technical_revisions(self, row):
        return []

    def view(self, at, *, with_schedule, extended_technical):
        assert with_schedule is False and extended_technical
        return []


class Personnel:
    def features(self, row, at, rows, *, regularization, half_life_days, shrinkage_minutes):
        assert at <= row["kickoff_utc"]
        assert (regularization, half_life_days, shrinkage_minutes) == (3, 180, 450)
        return {
            "home": {
                "lineup_official": True,
                "lineup_attack_delta": 0.4,
                "lineup_defense_delta": 0.7,
                "absence_attack": 0.2,
                "absence_defense": 0.3,
            },
            "away": {"lineup_official": False},
        }


@pytest.mark.parametrize("variant", t164_model.VARIANTS)
@pytest.mark.parametrize("form_mode", t164_model.FORM_MODES)
def test_complete_grid_evidence_and_comparison_ignore_target_and_future_truth(variant, form_mode):
    past = [_row(i) for i in range(24)]
    target, future = _row(25), _row(26)
    cutoff = target["kickoff_utc"] - timedelta(hours=5)
    history = TechnicalFormHistory(past, Corpus())
    baseline = fit(past, cutoff, BASELINE)
    schedule = MotivationSchedule([], {})
    trial = t164_model.Trial(variant, 6, False, 0, form_mode, "lineup", 3)
    original = t164_model.CandidateFold(
        [*past, target, future],
        baseline,
        cutoff,
        schedule,
        {},
        technical=history,
        personnel=Personnel(),
    )
    result = original.predict(trial, [target])[0]
    changed = dict(target, home_goals=17, away_goals=16, odds={"home": 2000})
    clean = t164_model.CandidateFold(
        past,
        baseline,
        cutoff,
        schedule,
        {},
        technical=history,
        personnel=Personnel(),
    )
    assert json.dumps(result, sort_keys=True, allow_nan=False) == json.dumps(
        clean.predict(trial, [changed])[0], sort_keys=True, allow_nan=False
    )
    assert result["t164_inputs"]["form"]["home"]["windows"][6]["technical_count"] == 0
    assert result["t164_inputs"]["personnel"]["home"]["lineup_official"]
    assert set(result["t164_inputs"]["motivation"]["home"]) == {
        "next_match",
        "standings",
        "cup_status",
    }
    assert set(result["t164_fit"]["form_ratios"]) == set(trial.families)
    assert all(value >= 0 for value in result["t164_fit"]["personnel"].values())
    assert original.probabilities(trial, [target])[0] == result["probabilities"]
    assert original.score_probabilities(trial, [target])[0] == result["probabilities"]["crs"]
    assert np.asarray(result["score_matrix"]).sum() == pytest.approx(1.0)
    for probabilities in result["probabilities"].values():
        assert sum(probabilities.values()) == pytest.approx(1.0)


def test_absence_and_lineup_feature_directions_can_be_disabled_separately():
    evidence = Personnel().features(
        _row(1),
        _row(0)["kickoff_utc"],
        [],
        regularization=3,
        half_life_days=180,
        shrinkage_minutes=450,
    )
    counts = ((2, 5), (5, 2))
    values = t164_model._personnel_columns
    assert values("count", counts, evidence, use_absences=True) == [[-2, 5], [-5, 2]]
    assert values("weighted", counts, evidence, use_absences=True) == [[-0.2, 0], [0, 0.3]]
    assert values("lineup", counts, evidence, use_absences=True) == [
        [-0.2, 0, 0.4, 0],
        [0, 0.3, 0, -0.7],
    ]
    assert values("lineup", counts, evidence, use_absences=False) == [
        [0, 0, 0.4, 0],
        [0, 0, 0, -0.7],
    ]


def test_shared_fold_uses_backfill_only_after_the_historical_monday(db_session):  # noqa: F811
    from datetime import UTC, datetime

    from zucai.predict.goal_pricing.history import HistoryCorpus
    from zucai.predict.goal_pricing.t164_context import prepare_fold
    from zucai.predict.goal_pricing.t164_players import PlayerHistory

    month = datetime(2026, 9, 1, tzinfo=UTC)
    monday = datetime(2026, 9, 7, 12, tzinfo=UTC)
    fit_pool = [
        _fixture(
            db_session,
            f"apif:{index}",
            month - timedelta(days=3, hours=index),
            goals=(2 + index % 2, index % 2),
            league="英甲",
        )
        for index in range(1, 13)
    ]
    carried = _fixture(db_session, "apif:801", month + timedelta(days=2), league="英甲")
    for game in [*fit_pool, carried]:
        for side, xg in (("home", 2.0), ("away", 1.0)):
            _stat(db_session, game, "expected_goals", side, 24 * 90, xg, basis="backfilled")
    db_session.flush()
    corpus = HistoryCorpus(db_session)
    players = PlayerHistory({}, corpus._fixtures, (), None, {})
    trial = t164_model.Trial("t164-b", 6, False, 0, "both", "count", 3)
    target = dict(
        corpus.fixture(carried.match_id), match_id="next", kickoff_utc=monday + timedelta(days=1)
    )

    def evidence(cutoff):
        context = prepare_fold(
            corpus,
            cutoff,
            parameters=BASELINE,
            schedule=MotivationSchedule([], {}),
            zones={},
            players=players,
        )
        [prediction] = context.fold.inputs(trial, [target])
        return prediction["form"]["home"]["windows"][6]

    same_time = evidence(monday)
    after = evidence(monday + timedelta(seconds=1))
    assert same_time["match_ids"] == after["match_ids"]
    assert carried.match_id in same_time["match_ids"]
    assert carried.match_id not in same_time["technical_match_ids"]
    assert carried.match_id in after["technical_match_ids"]
    assert carried.match_id in after["earned_match_ids"]
