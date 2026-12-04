"""Replay the production and shots controls on matching archived fixtures."""

import json

import numpy as np
from sqlalchemy import select

from test_t130_shots_replay import TRIAL_END, TRIAL_START
from test_t130_shots_replay import replays as replays
from zucai.db import get_engine, session_scope
from zucai.models import Match
from zucai.predict.base import utc
from zucai.predict.experiments.shots_replay import run
from zucai.predict.goal_pricing.comparators import Comparators


def _fixtures(session, records):
    match_ids = [record["match_id"] for record in records]
    matches = session.scalars(select(Match).where(Match.match_id.in_(match_ids)))
    return {
        match.match_id: {
            "match_id": match.match_id,
            "member_ids": (match.match_id,),
            "league": match.league,
            "kickoff_utc": match.kickoff_utc,
            "home_id": match.home_team_id,
            "away_id": match.away_team_id,
        }
        for match in matches
    }


def test_comparators_match_t130_grid_without_recomputing_the_market(replays, tmp_path):
    database, _ = replays
    frozen = tmp_path / "t130"
    run(database, frozen, since=TRIAL_START, as_of=TRIAL_END, leagues=("英超",))
    rows = [json.loads(line) for line in (frozen / "predictions.jsonl").read_text().splitlines()]
    expected = next(
        row for row in rows if row["policy"] == "conservative" and row["candidate_score_matrix"]
    )
    engine = get_engine(database)
    with session_scope(engine) as session:
        fixture = _fixtures(session, [expected])[expected["match_id"]]
        comparator = Comparators(session, database, TRIAL_END, TRIAL_START)
        cutoff = utc(expected["cutoff_utc"])
        result = comparator.grids(cutoff, [fixture])[fixture["match_id"]]
        np.testing.assert_array_equal(result["shots"], expected["candidate_score_matrix"])
        np.testing.assert_array_equal(result["team"], expected["baseline_score_matrix"])
        assert result["team_half_share"] is None  # The official replay has too few HT labels.
        wrong = {**fixture, "away_id": fixture["home_id"]}
        mismatch = comparator.grids(cutoff, [wrong])[fixture["match_id"]]
        assert mismatch["team"] is mismatch["shots"] is None
        assert mismatch["shots_reason"] == "fixture_identity_mismatch"
        duplicate = {**fixture, "match_id": "jc:duplicate-claim"}
        ambiguous = comparator.grids(cutoff, [fixture, duplicate])
        assert all(
            row["team_reason"] == "ambiguous_shared_membership" for row in ambiguous.values()
        )
    engine.dispose()
