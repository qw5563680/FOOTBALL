"""T126 uses inferred clocks in old replay while the current frozen batch stays identical."""

from uuid import UUID

import pandas as pd
import pytest
from sqlalchemy import select

from test_train_output_t16 import training_db as training_db
from zucai.db import get_engine, session_scope
from zucai.models import Match, Result, Team
from zucai.predict import pooled
from zucai.predict.command import load_corpus, train
from zucai.report.batch import predict_batch
from zucai.report.render import write_report

LEAGUE = "英超"
SOURCES = "fd,jc"
RESTORED = "jc:t126-late"
TARGET = "jc:t126-next"
KICKOFF = pd.Timestamp("2026-10-27T12:00:00Z")
CAPTURED = pd.Timestamp("2026-11-01T08:00:00Z")
EARLY_CUTOFF = pd.Timestamp("2026-10-28T12:00:00Z")
CURRENT_CUTOFF = pd.Timestamp("2026-11-03T00:00:00Z")
EVALUATION_START = pd.Timestamp("2026-10-01T00:00:00Z")


@pytest.fixture
def late_training_corpus(training_db):
    engine = get_engine(training_db)
    try:
        with session_scope(engine) as session:
            teams = {team.name: team.id for team in session.scalars(select(Team))}
            common = dict(
                source="jc", league=LEAGUE, home_team_id=teams["A"], away_team_id=teams["B"]
            )
            session.add_all(
                [
                    Match(
                        **common,
                        match_id=RESTORED,
                        kickoff_utc=KICKOFF,
                        status="finished",
                        counterpart_id="fd:E0:t126-late",
                    ),
                    Match(
                        **common,
                        match_id=TARGET,
                        kickoff_utc=CURRENT_CUTOFF + pd.Timedelta(hours=12),
                        status="scheduled",
                    ),
                ]
            )
            session.flush()
            session.add(
                Result(
                    match_id=RESTORED,
                    home_goals=2,
                    away_goals=1,
                    available_utc=CAPTURED,
                    available_source="captured",
                )
            )
    finally:
        engine.dispose()
    return training_db


def _train_at(database, cutoff, model, *, strict_availability=False):
    return train(
        db=database,
        league=LEAGUE,
        source=SOURCES,
        since=EVALUATION_START,
        as_of=cutoff,
        output=model,
        strict_availability=strict_availability,
    )


def test_historical_train_receives_restored_label_without_rewriting_database(
    late_training_corpus, tmp_path
):
    database = late_training_corpus
    before = database.read_bytes()
    history, _, _, _ = load_corpus(database, LEAGUE, SOURCES, as_of=EARLY_CUTOFF)
    eligible, _ = pooled.fitting_history(history, EARLY_CUTOFF, pooled=False)
    assert RESTORED in eligible.match_id.values
    restored = eligible.set_index("match_id").loc[RESTORED]
    assert restored.available_utc == KICKOFF + pd.Timedelta(hours=3)
    assert restored.available_source == "assumed"

    metadata = _train_at(database, EARLY_CUTOFF, tmp_path / "early.pkl")
    assert metadata["training_rows"] == 85
    assert metadata["assumed_training_share"] == 22 / 85
    strict = _train_at(database, EARLY_CUTOFF, tmp_path / "strict.pkl", strict_availability=True)
    assert strict["training_rows"] == 63
    assert strict["assumed_training_share"] == 0
    assert strict["strict_backtest"]["assumed_eval_share"] == 0
    assert database.read_bytes() == before


def _current_outputs(database, model, output):
    history, _, _, _ = load_corpus(database, LEAGUE, SOURCES, as_of=CURRENT_CUTOFF)
    rows, _ = pooled.fitting_history(history, CURRENT_CUTOFF, pooled=False)
    metadata = _train_at(database, CURRENT_CUTOFF, model)
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            batch = predict_batch(
                session,
                model_files=[model],
                as_of=CURRENT_CUTOFF,
                generated=CURRENT_CUTOFF,
                match_ids=[TARGET],
                persist=False,
            )
    finally:
        engine.dispose()
    assert batch["predictions"][0]["status"] == "predicted"
    write_report(batch, output)
    return (
        rows,
        metadata,
        model.read_bytes(),
        {path.name: path.read_bytes() for path in output.iterdir()},
    )


def test_cutoff_after_capture_matches_legacy_training_and_frozen_files_byte_for_byte(
    late_training_corpus, tmp_path, monkeypatch
):
    database = late_training_corpus
    before = database.read_bytes()
    model = tmp_path / "model.pkl"
    monkeypatch.setattr("zucai.report.batch.uuid4", lambda: UUID(int=126))
    # With the cutoff adjustment disabled, the same production entry points use the stored clock.
    with monkeypatch.context() as legacy:
        legacy.setattr(pooled, "restore_fd_counterpart_availability", lambda frame, cutoff: frame)
        original = _current_outputs(database, model, tmp_path / "legacy")
    updated = _current_outputs(database, model, tmp_path / "current")

    original_rows, original_metadata, original_model, original_frozen = original
    rows, metadata, model_bytes, frozen = updated
    assert len(rows) == metadata["training_rows"] == original_metadata["training_rows"] == 85
    stored = rows.set_index("match_id").loc[RESTORED]
    assert (stored.available_utc, stored.available_source) == (CAPTURED, "captured")
    pd.testing.assert_frame_equal(rows, original_rows, check_exact=True)
    assert rows.to_csv(index=False).encode() == original_rows.to_csv(index=False).encode()
    assert (
        metadata["assumed_training_share"] == original_metadata["assumed_training_share"] == 21 / 85
    )
    assert model_bytes == original_model
    assert frozen == original_frozen
    assert database.read_bytes() == before
