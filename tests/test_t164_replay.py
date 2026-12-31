import hashlib
import json
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

import pytest

from test_train_output_t16 import training_db as training_db
from zucai.predict.goal_pricing.history import effective_technical_time, load_corpus
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
from zucai.predict.goal_pricing.model import (
    FULL_METRIC_PROFILE,
    LEGACY_METRIC_PROFILE,
    Parameters,
)
from zucai.predict.goal_pricing.replay import _digest, _folds
from zucai.predict.goal_pricing.t157_model import Trial as T157Trial
from zucai.predict.goal_pricing.t164_replay import (
    BASELINE_FILE,
    Checkpoint,
    Replay,
    _actual_roster_future_use,
    _before_monthly_training,
    _player_trial,
    _same_team_ablation,
    freeze_then_replay,
)
from zucai.predict.goal_pricing.t164_selection import FRESH_START, HOLDOUT_START, SELECTION_START
from zucai.predict.goal_pricing.t178_coefficients import render_coefficients


@dataclass(frozen=True)
class Trial:
    variant: str
    shrinkage: int
    opponent_adjusted: bool
    motivation: int
    form_mode: str
    personnel_mode: str
    regularization: float
    player_shrinkage_matches: int
    player_half_life_days: int
    use_absence_counts: bool = True
    widen: bool = True
    draws: bool = False
    extras: tuple = ()


def _fixture(mid, kickoff):
    return dict(match_id=mid, kickoff_utc=kickoff)


@pytest.mark.parametrize("profile", [LEGACY_METRIC_PROFILE, FULL_METRIC_PROFILE])
def test_holdout_and_fresh_are_opened_only_after_selection_hash_is_written(tmp_path, profile):
    observed = []

    class Replay:
        trial_type = Trial
        metric_profile = profile

        def prepare_technical(self):
            observed.append("team_fit")
            return {}

        def fixtures(self, start, end):
            if start == SELECTION_START:
                assert end == HOLDOUT_START
                assert observed == ["team_fit"]
                assert not (tmp_path / "selection.json").exists()
                return [_fixture("selection", start + timedelta(days=1))]
            assert start == HOLDOUT_START
            manifest = tmp_path / "selection.json"
            assert manifest.exists()
            receipt = tmp_path / "selection.sha256"
            assert hashlib.sha256(manifest.read_bytes()).hexdigest() in receipt.read_text()
            return [_fixture("heldout", start), _fixture("fresh", FRESH_START)]

        def score_base(self, folds, candidates):
            assert all(row["match_id"] == "selection" for _, rows in folds for row in rows)
            return [3.1] * len(candidates)

        def score_candidates(self, folds, parameters, candidates):
            assert all(row["match_id"] == "selection" for _, rows in folds for row in rows)
            return [3.2 if c.variant == "t164-a" else 3.1 for c in candidates]

        def compare(self, folds, parameters, variants, primary, directory):
            assert primary == "t164-b"
            assert set(variants) == {"t164-a", "t164-b"}
            base = json.loads((directory / "t164-base.json").read_text())
            assert base.get("metric_profile", LEGACY_METRIC_PROFILE) == profile
            observed.extend(row["match_id"] for _, batch in folds for row in batch)
            return {}

    def reject(parameters, trial):
        mode = "expected" if profile == FULL_METRIC_PROFILE else "weighted"
        assert not trial.use_absence_counts and trial.personnel_mode == mode
        assert observed == ["team_fit"]
        raise ValueError("力度均为零")

    with pytest.raises(ValueError, match="力度均为零"):
        freeze_then_replay(
            Replay(),
            tmp_path,
            datetime(2026, 12, 6, tzinfo=UTC),
            publish_version=lambda *_: pytest.fail("提前发布"),
            verify_strength=reject,
        )
    assert not list(tmp_path.iterdir())
    observed.clear()
    selected, digest, _ = freeze_then_replay(Replay(), tmp_path, datetime(2026, 12, 6, tzinfo=UTC))
    assert observed == ["team_fit", "heldout", "fresh"]
    assert selected["primary"] == "t164-b"
    assert selected.get("metric_profile", LEGACY_METRIC_PROFILE) == profile
    assert all(item["coordinate"] != "metric_profile" for item in selected["candidate_rounds"])
    half_lives = {
        row["parameters"]["half_life_days"]
        for row in selected["base_trials"]
        if row["coordinate"] == "half_life_days"
    }
    if profile == FULL_METRIC_PROFILE:
        assert half_lives == {90, 180, 270, 365, 540, 730, 1095, 1460}
        assert selected["selection_edges"] == [
            dict(parameter="season_discount", value=1.0),
            dict(parameter="coach_discount", value=1.0),
        ]
    else:
        assert half_lives == {90, 180, 270, 365, 540, 730}
        assert "selection_edges" not in selected
    assert digest in (tmp_path / "selection.sha256").read_text()


def test_rejects_selection_input_outside_approved_window(tmp_path):
    class Replay:
        def prepare_technical(self):
            return {}

        def fixtures(self, *_):
            return [_fixture("contaminated", HOLDOUT_START)]

    with pytest.raises(ValueError, match="超出"):
        freeze_then_replay(Replay(), tmp_path, datetime(2026, 12, 6, tzinfo=UTC))
    assert not (tmp_path / "selection.json").exists()


@pytest.mark.parametrize(
    ("profile", "mode"),
    [
        (LEGACY_METRIC_PROFILE, "lineup"),
        (FULL_METRIC_PROFILE, "lineup"),
        (FULL_METRIC_PROFILE, "expected"),
    ],
)
def test_real_shared_replay_compares_ablations_and_regenerates_sample(
    training_db, tmp_path, profile, mode
):
    corpus = load_corpus(training_db, with_absences=True)
    schedule = MotivationSchedule(corpus._fixtures, {})
    replay = Replay(
        corpus,
        training_db,
        schedule,
        {},
        T157Trial("t157-b", 10, False, 0),
        metric_profile=profile,
    )
    fixtures = corpus.matches("2026-10-05T00:00Z", "2026-10-15T00:00Z")
    variants = {
        name: replay.trial_type(
            name, 10, False, 0, "both", mode, 10, use_absence_counts=mode != "expected"
        )
        for name in ("t164-a", "t164-b")
    }
    formal_hash, database_hash = _digest(BASELINE_FILE), _digest(training_db)
    folds = _folds(fixtures)
    assert len(replay.score_base(folds, [Parameters()])) == 1
    assert len(replay.score_candidates(folds, Parameters(), list(variants.values()))) == 2
    audit = replay.compare(folds, Parameters(), variants, "t164-a", tmp_path)
    player_count = 31 if profile == FULL_METRIC_PROFILE else 14
    for line in (tmp_path / "coefficients.jsonl").read_text().splitlines():
        row = json.loads(line)
        assert ("expected_lineup_models" in row) == (
            mode == "expected" and row["variant"] == "t164-a"
        )
        assert len(row["players"]["attack"]) == player_count
        assert len(row["players"]["defense"]) == player_count
        if profile == FULL_METRIC_PROFILE:
            report = render_coefficients(row, metric_profile=profile)
            assert "有数的比例" in report and "空改成 0" in report
            assert len(row["players"]["blank_counts"]) == 27
            assert set(row["team_blank_counts"]) == {"yellow_cards", "red_cards", "offsides"}
        else:
            assert "team_blank_counts" not in row and "blank_counts" not in row["players"]
    assert audit["checked"] == len(fixtures) > 0
    assert not audit["truncation_mismatches"] and not audit["outcome_mismatches"]
    assert audit["conditional_schedule_safe"] and audit["used_after_cutoff"] == 0
    assert len(audit["team_ablation_reused_cutoffs_utc"]) == len(_folds(fixtures))
    predictions = (tmp_path / "predictions.jsonl").read_text()
    assert "team_without_goals_prevented" in predictions
    assert ("later_absences" in predictions) == (profile == FULL_METRIC_PROFILE)
    assert "team_without_" not in (tmp_path / "references.jsonl").read_text()
    assert (_digest(BASELINE_FILE), _digest(training_db)) == (formal_hash, database_hash)


def test_completed_weeks_resume_only_under_the_same_frozen_inputs(tmp_path):
    pytest.importorskip("fcntl")
    weeks = [(SELECTION_START + timedelta(days=7 * i), [{"match_id": str(i)}]) for i in range(2)]
    tested = []

    class Driver:
        _weeks = Replay._weeks

        def _measure_weeks(self, method, pending, args):
            assert method == "fixture" and args == ()
            for _, batch in pending:
                tested.append(batch[0]["match_id"])
                yield [0.25]

    driver = Driver()
    with Checkpoint(tmp_path, {"code": "frozen"}) as driver.checkpoint:
        interrupted = driver._weeks("fixture", weeks)
        assert next(interrupted) == [0.25]
        interrupted.close()
    assert tested == ["0"]
    with Checkpoint(tmp_path, {"code": "frozen"}) as driver.checkpoint:
        assert list(driver._weeks("fixture", weeks)) == [[0.25], [0.25]]
    assert tested == ["0", "1"]
    with pytest.raises(ValueError, match="已改变"), Checkpoint(tmp_path, {"code": "later"}):
        pytest.fail("不同 code 应拒绝复用")


def test_skip_identical_monthly_training_inputs_only_before_first_eligible_fit():
    first = datetime(2026, 11, 4, tzinfo=UTC)
    early, late = datetime(2026, 11, 30, tzinfo=UTC), datetime(2026, 12, 1, tzinfo=UTC)
    assert _before_monthly_training(first, early)
    assert not _before_monthly_training(first, late)
    assert _before_monthly_training(late, late)
    trial = Trial("t164-a", 10, False, 0, "both", "lineup", 1, 10, 365)
    default_player = replace(
        trial, regularization=10, player_shrinkage_matches=5, player_half_life_days=180
    )
    assert _player_trial(trial, first, early) == default_player
    assert _player_trial(trial, first, late) == trial
    assert _player_trial(replace(trial, personnel_mode="count"), first, late) == replace(
        default_player, personnel_mode="count"
    )


def test_team_ablation_keeps_observed_counts_distinct_even_without_an_earned_fit():
    first = datetime(2026, 11, 4, tzinfo=UTC)
    later_in_month = datetime(2026, 11, 30, tzinfo=UTC)
    trial = Trial("t164-a", 10, False, 0, "earned", "lineup", 10, 5, 180)
    assert _same_team_ablation(first, first, trial)
    assert not _same_team_ablation(first, later_in_month, trial)
    assert not _same_team_ablation(first, later_in_month, replace(trial, form_mode="both"))
    goals = replace(trial, form_mode="goals")
    assert _same_team_ablation(first, later_in_month, goals)
    assert not _same_team_ablation(first, datetime(2026, 12, 1, tzinfo=UTC), goals)


def test_later_capture_can_provide_historical_fit_after_effective_monday():
    captured = datetime(2026, 11, 4, tzinfo=UTC)
    first = effective_technical_time(
        datetime(2025, 8, 4, tzinfo=UTC), captured, captured, "captured"
    )
    assert first.isoformat() == "2025-08-11T12:00:00+00:00"
    trial = Trial("t164-a", 10, False, 0, "both", "lineup", 1, 5, 180)
    assert _same_team_ablation(first, first, trial)
    assert not _same_team_ablation(first, first + timedelta(microseconds=1), trial)
    september = datetime(2025, 9, 1, tzinfo=UTC)
    assert _player_trial(trial, first, september) == trial


def test_actual_target_roster_captures_are_checked_even_with_historical_clock():
    kickoff = datetime(2026, 11, 4, 12, tzinfo=UTC)
    cutoff = kickoff - timedelta(hours=1)
    target = {"match_id": "jc:1", "kickoff_utc": kickoff}
    roster = {
        "lineup_evidence": {"captured_utc": cutoff.isoformat()},
        "absence_evidence": {
            "captured_utc": (cutoff - timedelta(minutes=1)).isoformat(),
            "available_utc": kickoff.isoformat(),
        },
    }
    output = {"t164_inputs": {"personnel": {"home": roster, "away": {}}}}
    assert _actual_roster_future_use(([output], [output]), [target], cutoff) == 2
