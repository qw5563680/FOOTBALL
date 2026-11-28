from datetime import UTC, datetime, timedelta

import pytest

from zucai.db import get_engine, init_db, session_scope
from zucai.models import Match, Result, Team
from zucai.prematch import training
from zucai.prematch.history import History
from zucai.prematch.schema import fixture, sha, stamp
from zucai.prematch.web import Collector, SearchCache

CUTOFF = datetime(2026, 11, 21, 16, tzinfo=UTC)


@pytest.fixture
def archived_results(tmp_path):
    engine = get_engine(tmp_path / "matches.db")
    init_db(engine)
    cache = SearchCache(tmp_path / "observations.db")
    training.observations(cache)
    try:
        with session_scope(engine) as session:
            session.add_all([Team(id=1, name="A"), Team(id=2, name="B")])
            session.flush()
            for key, league, days, goals in (
                ("training", "西甲", 1, 1),
                ("league-history", "西甲", 5, 2),
                ("cup-history", "西国王杯", 3, 6),
            ):
                kickoff = CUTOFF - timedelta(days=days)
                match_id = f"jc:{key}"
                session.add(
                    Match(
                        match_id=match_id,
                        source="jc",
                        league=league,
                        home_team_id=1,
                        away_team_id=2,
                        kickoff_utc=kickoff,
                        status="finished",
                    )
                )
                session.flush()
                session.add(
                    Result(
                        match_id=match_id,
                        home_goals=goals,
                        away_goals=0,
                        available_source="captured",
                        available_utc=kickoff + timedelta(hours=2),
                    )
                )
        with session_scope(engine) as session:
            yield History(session), Collector(cache, clock=lambda: CUTOFF)
    finally:
        cache.close()
        engine.dispose()


def _archived_example(history):
    return {
        "target": fixture(history.matches["jc:training"]),
        "at": stamp(CUTOFF - timedelta(days=1, hours=2)),
        "grid": [[0.25, 0.25], [0.25, 0.25]],
        "definition": "definition",
        "source": "frozen-team-forecast",
        "source_sha256": "a" * 64,
    }


@pytest.mark.parametrize("legacy_scope", [{}, {"scope_version": 1}])
def test_older_scope_observations_are_preserved_but_do_not_replace_a_valid_observation(
    archived_results, legacy_scope
):
    history, collector = archived_results
    archived = _archived_example(history)
    scoped_pair = [{"team/for.goals": 2.0}, {"opponent/for.goals": 2.0}]
    mixed_pair = [{"team/for.goals": 4.0}, {"opponent/for.goals": 4.0}]
    training.remember(
        collector.cache,
        dict(archived, pair=scoped_pair, input_sha256=sha(scoped_pair), scope_version=2),
    )
    training.remember(
        collector.cache,
        dict(
            archived,
            at=stamp(CUTOFF - timedelta(days=1, hours=1)),
            pair=mixed_pair,
            input_sha256=sha(mixed_pair),
            **legacy_scope,
        ),
    )

    rows, rejected = training.learning_rows(history, collector, None, CUTOFF, {"西甲"})

    assert [row["pair"] for row in rows] == [scoped_pair]
    assert rejected == {"unverified_observation_scope": 1}
    assert collector.cache.db.execute("SELECT count(*) FROM observations").fetchone() == (2,)


def test_archived_forecast_rebuild_uses_only_own_league(archived_results, monkeypatch):
    history, collector = archived_results
    archived = _archived_example(history)
    monkeypatch.setattr(training, "archived_forecasts", lambda *_: iter([archived]))

    rows, rejected = training.learning_rows(history, collector, None, CUTOFF, {"西甲"})

    assert not rejected
    assert len(rows) == 1
    assert rows[0]["pair"][0]["team/for.goals"] == 2.0
    assert rows[0]["pair"][0]["opponent/against.goals"] == 2.0
    assert rows[0]["scope_version"] == 2


def test_unsupported_competition_cannot_train_a_league_adjustment(archived_results):
    history, collector = archived_results
    sample = _archived_example(history)
    pair = [{"team/for.goals": 6.0}, {}]
    sample.update(
        target=fixture(history.matches["jc:cup-history"]),
        at=stamp(CUTOFF - timedelta(days=3, hours=1)),
        grid=[[1 / 49] * 7 for _ in range(7)],
        pair=pair,
        scope_version=2,
        input_sha256=sha(pair),
    )
    training.remember(collector.cache, sample)

    rows, _ = training.learning_rows(history, collector, None, CUTOFF, {"西国王杯"})

    assert not rows
