from collections import Counter
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
from zucai.predict.goal_pricing.neutral_venues import NeutralVenues
from zucai.predict.goal_pricing.replay import _folds
from zucai.predict.goal_pricing.selection import select_parameters
from zucai.predict.goal_pricing.t164_model import Trial
from zucai.predict.goal_pricing.t164_replay import Replay
from zucai.predict.goal_pricing.t164_selection import FULL_BASE_COORDINATES, SELECTION_START
from zucai.predict.goal_pricing.t182_selection_audit import Arm, comparison_plan, paired_rows


def _fixture(match_id, league, day, home, away):
    return dict(
        match_id=match_id,
        league=league,
        home_id=home,
        away_id=away,
        kickoff_utc=SELECTION_START + timedelta(days=day),
    )


def test_full_competition_names_and_unknown_rounds_are_visible_to_report():
    fixtures = {
        row["match_id"]: row
        for row in (
            _fixture("target", "英超", 4, 1, 2),
            _fixture("apif:123", "英足总杯", 6, 1, 4),
            _fixture("apif:456", "英格兰足总杯", 7, 8, 5),
            _fixture("apif:789", "西国王杯", 5, 3, 10),
            _fixture("apif:999", "未经归类的赛事", 8, 1, 9),
        )
    }
    rounds = {"apif:123": "Round of 16", "apif:789": "Quarter-finals"}
    old = MotivationSchedule(fixtures, {}, rounds)
    full = MotivationSchedule(fixtures, {}, rounds, full_profile=True)
    assert old.kind("英足总杯") == "other"
    assert full.kind("英足总杯") == full.kind("英格兰足总杯") == "cup"
    assert full.kind("西国王杯") == full.kind("西班牙国王杯") == "cup"
    assert full.kind("欧超杯") == full.kind("欧洲超级杯") == "uefa"
    target = fixtures["target"]
    clock = SELECTION_START + timedelta(days=3)
    assert old.next_match(target, "home", clock) is None
    assert full.next_match(target, "home", clock)["kind"] == "cup"
    coverage = full.competition_coverage(
        fixtures, direct_matches=["apif:123", "apif:456", "apif:789", "apif:999"]
    )
    assert coverage["direct_missing_rounds"] == 2
    assert coverage["unclassified"] == [dict(league="未经归类的赛事", matches=1)]
    assert sum(row["matches"] for row in coverage["competitions"]) == 4
    assert full.truncated(clock).kind("未经归类的赛事") == "unknown"


def test_aliases_do_not_bypass_the_conditional_next_match_guard():
    target = _fixture("target", "英超", 4, 1, 2)
    first = _fixture("qualification", "英格兰足总杯", 5, 8, 4)
    conditional = _fixture("possible-next", "英足总杯", 7, 1, 8)
    schedule = MotivationSchedule((target, first, conditional), {}, full_profile=True)
    assert schedule.next_match(target, "home", SELECTION_START) is None


def test_plan_pairs_use_one_change_and_never_remeasures_identical_arms():
    def score(candidates):
        return [(p.half_life_days - 1460) ** 2 + p.coach_discount for p in candidates]

    parameters, history = select_parameters(score, coordinates=FULL_BASE_COORDINATES)
    assert parameters.half_life_days == 1460
    trial = Trial("t164-a", 10, True, 3, "both", "lineup", 10)
    selected = Arm(parameters, trial)
    plan = comparison_plan(parameters, trial, history, neutral_empty=True)
    assert plan["lineup_strength"].use == selected
    assert plan["lineup_strength"].without.disabled == ("lineup_strength",)
    assert plan["strict_training_absence"].without.captured_training_only
    assert plan["neutral_venue"].use == plan["neutral_venue"].without
    assert plan["coach_discount"].without.parameters.coach_discount == 1
    assert plan["half_life_1460"].enabled and not plan["half_life_1095"].enabled
    assert not plan["opponent_adjusted"].without.trial.opponent_adjusted
    measured = Counter()

    def measure(arms):
        for arm in arms:
            measured[arm] += 1
            yield (
                arm,
                [
                    (
                        {"had": {"h": 0.5, "d": 0.25, "a": 0.25}},
                        {key: key != "neutral_venue" for key in (*plan, "half_life")},
                        {"home": {"absence_players_n": 3, "absence_imputed_players_n": 1}},
                    )
                ],
            )

    (row,) = paired_rows([_fixture("case", "英超", 4, 1, 2)], plan, measure, selected)
    assert all(n == 1 for n in measured.values())
    assert row["imputation"]["absence_imputed_players_n"] == 1
    assert row["comparisons"]["neutral_venue"]["missing"]
    assert row["comparisons"]["half_life_1095"]["covered"]


def test_count_winner_still_checks_weighted_training_rosters_once_per_fold():
    parameters, base_trials = select_parameters(
        lambda candidates: [p.half_life_days for p in candidates],
        coordinates=FULL_BASE_COORDINATES,
    )
    count_trial = Trial("t164-a", 10, True, 3, "both", "count", 10)
    plan = comparison_plan(parameters, count_trial, base_trials, neutral_empty=True)
    assert plan["strict_training_absence"].use.trial == count_trial
    pair = plan["strict_training_weighted_absence"]
    assert pair.use.trial == replace(count_trial, personnel_mode="weighted")
    assert pair.without == replace(pair.use, captured_training_only=True)
    assert not pair.enabled
    fixtures = [_fixture(f"case:{i}", "英超", day, 1, 2) for i, day in enumerate((4, 5, 11, 12))]
    observed = Counter()

    def prepare(cutoff, _parameters, *, captured_training_only, **_options):
        def predict(_trial, targets):
            inputs = {
                "form": {side: {"windows": {}} for side in ("home", "away")},
                "motivation": {},
                "personnel": {},
                "absence": {},
            }
            return [{"probabilities": {}, "t164_inputs": inputs} for _ in targets]

        def counts(trial):
            assert trial == pair.use.trial
            observed[cutoff, captured_training_only] += 1
            return {"captured": 4, "backfilled": 0 if captured_training_only else 3}

        return SimpleNamespace(
            history=[],
            cutoff=cutoff,
            targets=lambda batch: batch,
            fold=SimpleNamespace(predict=predict, training_player_absence_counts=counts),
        )

    replay = object.__new__(Replay)
    replay.neutral_venues = NeutralVenues()
    replay.executor = replay.checkpoint = None
    replay.fixtures = lambda *_: fixtures
    replay._new_fold = prepare
    evidence = replay.selection_data(parameters, count_trial, base_trials)
    assert evidence["n"] == len(fixtures)
    cutoffs = [cutoff for cutoff, _ in _folds(fixtures)]
    assert len(cutoffs) == 2
    assert evidence["training_player_absence_counts"] == [
        {
            "cutoff_utc": cutoff.isoformat(),
            "use": {"captured": 4, "backfilled": 3},
            "captured_only": {"captured": 4, "backfilled": 0},
        }
        for cutoff in cutoffs
    ]
    assert observed == Counter(
        {(cutoff, strict): 1 for cutoff in cutoffs for strict in (False, True)}
    )
