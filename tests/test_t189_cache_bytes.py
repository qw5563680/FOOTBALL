"""Exercise full-profile earned goals with varying batch shapes and replay histories."""

from dataclasses import replace
from datetime import timedelta

import numpy as np

from test_injuries_storage import injury_database as injury_database
from test_t142_history import _fixture, _stat
from test_t164_players import _past_players
from test_t184_full_history import TRIAL
from zucai.db import get_engine, session_scope
from zucai.models import Team
from zucai.predict.base import utc
from zucai.predict.goal_pricing import model
from zucai.predict.goal_pricing.absence_replay import BASELINE
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule
from zucai.predict.goal_pricing.replay import _json
from zucai.predict.goal_pricing.t164_replay import Replay

FULL = model.FULL_METRIC_PROFILE


def test_earned_goals_do_not_depend_on_batch_length_or_position():
    rng = np.random.default_rng(189)
    names = model.earned_feature_names(extended=True, metric_profile=FULL)
    n = len(names)
    fitted = model._Regression(rng.normal(size=n), rng.uniform(1, 3, n), rng.normal(size=n + 1))
    failures = {}
    for tier in model.STAT_TIERS:
        earned = model.EarnedGoals({tier: fitted}, {}, extended=True, metric_profile=FULL)
        # A single observed side per fixture makes the matrix length exactly the batch size.
        rows = [
            dict(stat_tier=tier, home_stats=dict(zip(names, values, strict=True)))
            for values in rng.normal(size=(64, n))
        ]
        sentinel = rows[0]
        single = earned.targets([sentinel], require_technical=True)[0, 0]
        assert np.isfinite(single)
        for length in range(1, 65):
            batch = rows[:length]
            positions = {0, length // 2, *range(max(0, length - 3), length)}
            for i in positions:
                batch[i] = sentinel
            values = earned.targets(batch, require_technical=True)
            if any(values[i, 0].tobytes() != single.tobytes() for i in positions):
                failures.setdefault(tier, []).append(length)
    assert not failures, f"Batch lengths changing the same side: {failures}"


def _season(database, first):
    _past_players(database)
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            session.add_all([Team(id=11, name="甲"), Team(id=12, name="乙")])
            session.flush()
            # August fits the September model. Each week adds three games,
            # the last with a score already known but technical rows still hidden.
            for i in range(18):
                week, slot = divmod(i, 3)
                kickoff = first + timedelta(weeks=week - 2, days=2 * slot - 5)
                game = _fixture(
                    session,
                    f"jc:{2000 + i}",
                    kickoff,
                    goals=(1 + i % 3, i % 2),
                    league="英超",
                )
                for side, offset in (("home", 1), ("away", 2)):
                    delay = 48 if slot == 2 else 4
                    _stat(session, game, "expected_goals", side, delay, (i % 5 + offset) / 3)
                    _stat(session, game, "shots", side, delay, (i * offset) % 17 + 2)
                    _stat(session, game, "passes", side, delay, 200 + i * offset)
    finally:
        engine.dispose()


def test_three_full_folds_reuse_identical_form_and_personnel_bytes(injury_database):
    first = utc("2024-09-08T12:00:00Z")
    _season(injury_database, first)
    corpus = load_corpus(injury_database, with_absences=True)
    trials = {mode: replace(TRIAL, personnel_mode=mode) for mode in ("count", "weighted", "lineup")}

    def worker():
        schedule = MotivationSchedule(corpus._fixtures, {}, {}, full_profile=True)
        return Replay(corpus, injury_database, schedule, {}, None, metric_profile=FULL)

    def run(replay, week, *, reuse=False):
        cutoff = first + timedelta(weeks=week)
        batch = replay.fixtures(cutoff, cutoff + timedelta(weeks=1))
        assert len(batch) == 3
        context = replay._new_fold(cutoff, BASELINE)
        assert context.technical_training_matches == 8 + 3 * week
        late = context.history[-1]
        assert late["match_id"] == f"jc:{2008 + 3 * week}"
        assert not late["home_stats"]
        assert corpus.technical_revisions(late, metric_profile=FULL)[0][0] > cutoff.value
        targets = context.targets(batch)
        predictions = {name: context.fold.predict(trial, targets) for name, trial in trials.items()}
        assert predictions["count"][0]["t164_inputs"]["form"]["home"]["windows"][10]["earned_count"]
        if reuse:
            assert context.fold.personnel_cache_hits > context.fold.personnel_cache_misses
        audit = dict(
            sample=[], truncation_mismatches=[], outcome_mismatches=[], used_after_cutoff=0
        )
        replay._verify_fold(
            cutoff, batch, BASELINE, trials, predictions, list(range(len(batch))), audit
        )
        assert len(audit["sample"]) == len(batch)
        assert audit["truncation_mismatches"] == audit["outcome_mismatches"] == []
        assert audit["used_after_cutoff"] == 0
        coefficients = {name: context.coefficients(trial) for name, trial in trials.items()}
        return _json([predictions, coefficients])

    consecutive = worker()
    for week in range(3):
        warm = run(consecutive, week, reuse=week > 0)
        assert warm == run(worker(), week)
    sparse = worker()
    run(sparse, 0)
    assert run(sparse, 2, reuse=True) == warm
