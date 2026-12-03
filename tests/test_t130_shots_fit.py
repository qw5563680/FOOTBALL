from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from zucai.models import Base, Match, MatchStat, Team
from zucai.predict.dixon_coles import DixonColes

FIXTURE = Path(__file__).parents[1] / "data/fixtures/t21/model-history.csv"
CUTOFF = pd.Timestamp("2024-02-15T00:00:00Z")


@pytest.fixture
def shot_db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(Team(id=i, name=f"team-{i}") for i in (1, 2))
        session.flush()
        yield session
    engine.dispose()


def add_match(session, key, kickoff, *, counterpart_id=None, swapped=False):
    session.add(
        Match(
            match_id=key,
            source=key.split(":")[0],
            league="英超",
            kickoff_utc=kickoff,
            home_team_id=2 if swapped else 1,
            away_team_id=1 if swapped else 2,
            counterpart_id=counterpart_id,
            status="finished",
        )
    )
    session.flush()


def add_shots(
    session,
    key,
    values,
    stamp,
    *,
    version=1,
    provider="fd",
    period="90",
    basis="backfilled",
    available=None,
):
    team_ids = (1, 2)
    for side, team_id, value in zip(("home", "away"), team_ids, values, strict=True):
        if value is not None:
            session.add(
                MatchStat(
                    match_id=key,
                    provider=provider,
                    provider_fixture_id=key,
                    endpoint="csv" if provider == "fd" else "statistics",
                    record_key=side + ":shots_on_target",
                    team_id=team_id,
                    side=side,
                    period_basis=period,
                    extra_time_included=period == "incl_extra_time",
                    eligible_90=period == "90",
                    captured_utc=stamp,
                    available_utc=available or (stamp if basis == "captured" else None),
                    availability_basis=basis,
                    raw_sha256=f"{version:064x}",
                    raw_location="synthetic-test",
                    parser_version="test",
                    version=version,
                    stat_key="shots_on_target",
                    raw_value=value,
                    value=value,
                    unit="count",
                )
            )
    session.flush()


def test_shots_wait_for_weekly_floor_and_real_observation(shot_db):
    from zucai.predict.experiments.shots_data import CONSERVATIVE, THREE_HOURS, ShotHistory

    kickoff = "2024-02-03T15:00:00Z"  # Saturday.
    add_match(shot_db, "fd:early", kickoff)
    add_match(shot_db, "fd:late", kickoff)
    add_shots(shot_db, "fd:early", (5, 0), "2024-02-03T19:00:00Z", basis="captured")
    add_shots(
        shot_db,
        "fd:late",
        (2, 3),
        "2024-02-06T10:00:00Z",
        basis="captured",
        available="2024-02-06T11:00:00Z",
    )
    shots = ShotHistory(shot_db, leagues=("英超",))

    def pair(key, cutoff, policy=CONSERVATIVE):
        return shots.pair({"match_id": key}, as_of=cutoff, policy=policy)

    assert pair("fd:early", "2024-02-05T11:59:59Z") is None
    assert pair("fd:early", "2024-02-05T12:00:00Z") is None
    assert pair("fd:early", "2024-02-05T12:00:01Z") == (5, 0)
    assert pair("fd:early", "2024-02-03T18:59:59Z", THREE_HOURS) is None
    assert pair("fd:early", "2024-02-03T19:01:00Z", THREE_HOURS) == (5, 0)
    assert pair("fd:late", "2024-02-05T12:01:00Z") is None
    assert pair("fd:late", "2024-02-06T09:59:59Z", THREE_HOURS) is None
    assert pair("fd:late", "2024-02-06T10:01:00Z") is None
    assert pair("fd:late", "2024-02-06T11:01:00Z") == (2, 3)


def test_years_late_backfill_uses_assumed_availability(shot_db):
    from zucai.predict.experiments.shots_data import THREE_HOURS, ShotHistory

    key = "fd:historical"
    add_match(shot_db, key, "2024-02-03T15:00:00Z")  # Saturday.
    add_shots(shot_db, key, (5, 0), "2026-11-04T10:00:00Z")
    shots = ShotHistory(shot_db, leagues=("英超",))
    row = {"match_id": key}

    assert shots.pair(row, as_of="2024-02-05T12:00:00Z") is None
    assert shots.pair(row, as_of="2024-02-05T12:00:01Z") == (5, 0)
    assert shots.pair(row, as_of="2024-02-03T18:00:00Z", policy=THREE_HOURS) is None
    assert shots.pair(row, as_of="2024-02-03T18:00:01Z", policy=THREE_HOURS) == (5, 0)


def test_shots_attach_only_through_same_ordered_verified_identity(shot_db):
    from zucai.predict.experiments.shots_data import ShotHistory
    from zucai.result_source_links import record_result_link

    kickoff = "2024-02-03T15:00:00Z"
    add_match(shot_db, "fd:round", kickoff)
    add_shots(shot_db, "fd:round", (8, 3), "2024-02-03T19:00:00Z")
    add_match(shot_db, "jc:linked", kickoff, counterpart_id="fd:round")
    add_match(shot_db, "jc:reversed", kickoff, counterpart_id="fd:round", swapped=True)
    add_match(shot_db, "jc:unlinked", kickoff)
    add_match(shot_db, "fdorg:late-link", kickoff)
    record_result_link(
        shot_db,
        shot_db.get(Match, "fdorg:late-link"),
        shot_db.get(Match, "fd:round"),
        pd.Timestamp("2024-02-16T12:00:00Z"),
    )
    shots = ShotHistory(shot_db, leagues=("英超",))

    assert shots.pair({"match_id": "jc:linked"}, as_of=CUTOFF) == (8, 3)
    assert shots.pair({"match_id": "jc:reversed"}, as_of=CUTOFF) is None
    assert shots.pair({"match_id": "jc:unlinked"}, as_of=CUTOFF) is None
    assert shots.pair({"match_id": "fdorg:late-link"}, as_of=CUTOFF) is None
    assert shots.pair({"match_id": "fdorg:late-link"}, as_of="2024-02-16T12:01:00Z") == (8, 3)


def test_targets_use_only_paired_pre_cutoff_fd_regulation_shots(shot_db):
    from zucai.predict.experiments.shots_data import CONSERVATIVE, ShotHistory
    from zucai.predict.experiments.shots_fit import fractional_targets

    kickoff = "2024-02-03T15:00:00Z"
    captured, after = "2024-02-06T10:00:00Z", "2024-02-16T10:00:00Z"
    cases = {
        "fd:first": ((6, 4), (2, 1)),
        "fd:second": ((4, 2), (0, 1)),
        "fd:partial": ((6, None), (3, 2)),
        "fd:future": ((12, 9), (7, 3)),
        "fd:extra": ((8, 3), (2, 1)),
        "fd:apif": ((4, 3), (0, 0)),
    }
    for key, (sot, _) in cases.items():
        add_match(shot_db, key, kickoff)
        add_shots(
            shot_db,
            key,
            sot,
            after if key == "fd:future" else captured,
            period="incl_extra_time" if key == "fd:extra" else "90",
            provider="apif" if key == "fd:apif" else "fd",
            basis="captured",
        )
    history = pd.DataFrame(
        [(key, *goals) for key, (_, goals) in cases.items()],
        columns=["match_id", "home_goals", "away_goals"],
    )

    def targets():
        return fractional_targets(
            history,
            ShotHistory(shot_db, leagues=("英超",)),
            as_of=CUTOFF,
            policy=CONSERVATIVE,
            target_weight=0.5,
        )

    values, ratio, count = targets()
    assert ratio == 0.25 and count == 2  # (2+1+0+1)/(6+4+4+2)
    np.testing.assert_array_equal(values, [[1.75, 1], [0.5, 0.75], [3, 2], [7, 3], [2, 1], [0, 0]])
    add_shots(shot_db, "fd:first", (100, 100), after, version=2, basis="captured")
    repeated, repeated_ratio, repeated_count = targets()
    assert values.tobytes() == repeated.tobytes()
    assert (ratio, count) == (repeated_ratio, repeated_count)


@pytest.mark.parametrize("calibration", [False, True])
def test_zero_shot_weight_matches_official_fit_and_probabilities(shot_db, calibration):
    from zucai.predict.experiments.shots_data import CONSERVATIVE, ShotHistory
    from zucai.predict.experiments.shots_fit import fit_hybrid

    history = pd.read_csv(FIXTURE, comment="#", parse_dates=["kickoff_utc", "available_utc"])
    history["league"] = "英超"
    history["source"] = "fd"
    row = history.iloc[0]
    add_match(shot_db, row.match_id, row.kickoff_utc)
    add_shots(shot_db, row.match_id, (10, 2), "2024-01-02T14:00:00Z")
    shots = ShotHistory(shot_db, leagues=("英超",))
    baseline = DixonColes(730, draw_calibration=calibration).fit(history, as_of=CUTOFF)
    fit = fit_hybrid(
        history,
        shots=shots,
        as_of=CUTOFF,
        policy=CONSERVATIVE,
        half_life_days=730,
        draw_calibration=calibration,
        target_weight=0,
    )
    assert fit.shot_training_rows == 1
    assert fit.shot_conversion_ratio == pytest.approx(1 / 6)
    params = fit.engine.get_params()
    for key, value in baseline.engine.get_params().items():
        assert params[key] == pytest.approx(value, abs=1e-6)
    for away in ("乙队", "目标仅有的新队"):
        match = dict(home="甲队", away=away, league="英超", kickoff_utc="2024-02-16T15:00Z")
        np.testing.assert_allclose(
            fit.predict_score_matrix(match), baseline.predict_score_matrix(match), atol=1e-6, rtol=0
        )


def test_fractional_gradient_matches_finite_difference_for_low_scores():
    from zucai.predict.experiments.shots_fit import _FractionalEngine

    actual_home = [0, 0, 1, 1, 4, 2]
    actual_away = [0, 1, 0, 1, 2, 0]
    targets = np.asarray([[0.4, 0], [0, 0.7], [0.6, 0.3], [0.8, 1.6], [2.8, 1.7], [2.4, 0.1]])
    engine = _FractionalEngine(
        actual_home,
        actual_away,
        ["a", "b", "c", "a", "b", "c"],
        ["b", "a", "a", "c", "c", "b"],
        targets=targets,
        weights=np.linspace(0.4, 1.2, 6),
    )
    params = np.array([0.8, 1, 1.2, -0.9, -1, -1.1, 0.2, -0.08])
    steps = np.eye(len(params)) * 1e-6
    actual_gradient = np.array(
        [
            (engine._loss_function(params + step) - engine._loss_function(params - step)) / 2e-6
            for step in steps
        ]
    )
    np.testing.assert_allclose(engine._gradient(params), actual_gradient, atol=2e-6, rtol=1e-5)


def test_fractional_fit_changes_grid_and_ignores_future_matches_and_revisions(shot_db):
    from zucai.predict.experiments.shots_data import CONSERVATIVE, ShotHistory
    from zucai.predict.experiments.shots_fit import fit_hybrid

    history = pd.read_csv(FIXTURE, comment="#", parse_dates=["kickoff_utc", "available_utc"])
    history["league"] = "英超"
    history["source"] = "fd"
    row = history.iloc[0]
    add_match(shot_db, row.match_id, row.kickoff_utc)
    add_shots(shot_db, row.match_id, (10, 2), "2024-01-02T14:00:00Z")

    def fit(frame):
        return fit_hybrid(
            frame,
            shots=ShotHistory(shot_db, leagues=("英超",)),
            as_of=CUTOFF,
            policy=CONSERVATIVE,
            half_life_days=365,
            draw_calibration=True,
        )

    model = fit(history)
    baseline = DixonColes(365, draw_calibration=True).fit(history, as_of=CUTOFF)
    match = dict(home="甲队", away="乙队", league="英超", kickoff_utc="2024-02-16T15:00Z")
    before = model.predict_score_matrix(match)
    assert not np.allclose(before, baseline.predict_score_matrix(match), atol=1e-6, rtol=0)

    future = history.iloc[[0]].assign(
        match_id="fd:after-cutoff",
        kickoff_utc=CUTOFF + pd.Timedelta(days=7),
        available_utc=CUTOFF + pd.Timedelta(days=8),
        home_goals=6,
    )
    add_match(shot_db, future.iloc[0].match_id, future.iloc[0].kickoff_utc)
    add_shots(shot_db, future.iloc[0].match_id, (15, 12), "2024-02-24T18:00:00Z")
    add_shots(shot_db, row.match_id, (4, 9), "2024-02-24T18:00:00Z", version=2, basis="captured")
    after = fit(pd.concat([history, future], ignore_index=True))
    assert model.engine._params.tobytes() == after.engine._params.tobytes()
    assert before.tobytes() == after.predict_score_matrix(match).tobytes()
