"""T264: full-profile replay asks each match once with the daily target league."""

from datetime import timedelta

import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from zucai.models import Base, Match, Result, Team
from zucai.predict.goal_pricing import history, model
from zucai.predict.goal_pricing.national_targets import route_national_target
from zucai.predict.goal_pricing.t164_replay import Replay

START = pd.Timestamp("2025-04-01T10:00Z")
CUTOFF = pd.Timestamp("2026-12-01T00:00Z")


def test_the_exam_asks_a_match_with_two_rows_once_and_as_the_daily_forecast_does():
    friendly, sold = "国际友谊赛", "国际赛"
    games = (
        ("apif:7", friendly, 21, 22, 0, (2, 0), None),
        ("jc:7", sold, 21, 22, 0, (2, 0), "apif:7"),
        ("apif:8", friendly, 21, 23, 3, (1, 1), None),
        ("jc:8", sold, 21, 23, 3, (1, 0), "apif:8"),  # nobody knows which score is right
        ("jc:9", sold, 23, 22, 6, (0, 0), None),
        ("apif:10", friendly, 22, 21, 9, (0, 3), None),
    )
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(
            Team(id=n, name=name) for n, name in ((21, "中国"), (22, "日本"), (23, "韩国"))
        )
        session.flush()
        for key, league, home, away, days, goals, twin in games:
            kickoff = START + timedelta(days=days)
            session.add(
                Match(
                    match_id=key,
                    source=key.split(":")[0],
                    league=league,
                    home_team_id=home,
                    away_team_id=away,
                    kickoff_utc=kickoff,
                    status="finished",
                    counterpart_id=twin,
                )
            )
            session.flush()
            known = dict(available_utc=kickoff + timedelta(hours=3), available_source="captured")
            session.add(Result(match_id=key, home_goals=goals[0], away_goals=goals[1], **known))
        session.flush()
        corpus = history.HistoryCorpus(session)
    engine.dispose()
    exam = Replay(corpus, None, None, {}, None, metric_profile=model.FULL_METRIC_PROFILE)
    asked = exam.fixtures(START, CUTOFF)
    assert [(row["match_id"], row["league"], row["member_ids"]) for row in asked] == [
        ("jc:7", friendly, ("apif:7", "jc:7")),
        ("jc:9", sold, ("jc:9",)),
        ("apif:10", friendly, ("apif:10",)),
    ]
    targets = corpus.targets(START, asked)
    daily = [
        route_national_target(corpus.fixture(row["match_id"]), corpus._fixtures)[0] for row in asked
    ]
    assert [row["league"] for row in targets] == [row["league"] for row in daily]
    # Replays of older models stay byte for byte.
    old = Replay(corpus, None, None, {}, None).fixtures(START, CUTOFF)
    assert [(row["match_id"], row["league"]) for row in old] == [
        (key, league) for key, league, *_ in games
    ]
