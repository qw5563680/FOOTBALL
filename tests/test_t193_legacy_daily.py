"""Compare the two daily variants on identical data straddling the old July boundary."""

from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from test_t147_goal_pricing_daily import BATCH, KNOWN, build_technical_case
from test_t147_goal_pricing_daily import daily_database as daily_database
from test_t148_goal_pricing_daily import _build, _frozen_roster
from test_t148_goal_pricing_daily import injected_roster_counts as injected_roster_counts
from test_train_output_t16 import training_db as training_db
from zucai.db import get_engine
from zucai.models import Match, Result
from zucai.predict import seasons
from zucai.predict.base import utc
from zucai.predict.goal_pricing import history


@pytest.fixture
def technical_case(training_db, tmp_path):
    # Move the first games into June before T147 generates technical rows and freezes the archive.
    engine = get_engine(training_db)
    try:
        with Session(engine) as session, session.begin():
            shift = timedelta(days=60)
            for match in session.scalars(select(Match).where(Match.league == "英超")):
                match.league = "中超"
                kickoff = utc(match.kickoff_utc)
                if kickoff.month == 8 and kickoff.day <= 12:
                    result = session.get(Result, match.match_id)
                    match.kickoff_utc = kickoff - shift
                    result.available_utc = utc(result.available_utc) - shift
    finally:
        engine.dispose()
    return build_technical_case(training_db, tmp_path, league_name="中超")


def test_both_formal_variants_are_identical_across_season_rule_change(
    daily_database, injected_roster_counts, monkeypatch
):
    def original_start(day, league, **_):
        return seasons.season_bounds(seasons.season_for(day, league), league)[0]

    def run():
        roster = {BATCH["batch_id"]: _frozen_roster()}
        return _build(daily_database, injected_roster_counts, roster)

    with monkeypatch.context() as old:
        old.setattr(seasons, "CALENDAR_LEAGUES", seasons._LEGACY_CALENDAR_LEAGUES)
        old.setattr(seasons, "LEAGUE_SEASON_RULES", seasons._LEGACY_LEAGUE_SEASON_RULES)
        old.setattr(history, "_season_start", original_start)
        before = run()
    after = run()
    for variant in (after, after["absence_variant"]):
        known = next(row for row in variant["predictions"] if row["match_id"] == KNOWN)
        assert known["status"] == "predicted"
    assert after["absence_variant"]["status"] == "complete"
    assert after["predictions"] == before["predictions"]
    assert after["absence_variant"] == before["absence_variant"]
    assert after["training_matches"] == before["training_matches"]
    assert after["params_sha256"] == before["params_sha256"]
