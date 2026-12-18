"""T189 target-only read-time identity on the offline T38 archive."""

import hashlib
import logging
from dataclasses import replace
from datetime import timedelta

import numpy as np
import pandas as pd
import pytest

from test_injuries_storage import CAPTURE, KICKOFF, document, ingest
from test_injuries_storage import injury_database as injury_database
from test_t110_absence_pages import _page, _seal
from test_t112_injury_features import change
from test_t164_players import _past_players
from test_t184_full_history import TRIAL, _context
from zucai.models import ApifFixtureIndex
from zucai.predict.base import utc
from zucai.predict.goal_pricing import formal, history
from zucai.predict.goal_pricing.t164_players import PlayerHistory

TARGET = "fd:target"
INCLUSIVE = pd.Timedelta(nanoseconds=1)


def _freeze(database, at):
    batch = dict(batch_id="test", as_of_utc=at.isoformat(), predictions=[{"match_id": TARGET}])
    [frozen] = formal._capture_absences(
        database, [batch], "20240909", generated_utc=at.isoformat(), allow_at_cutoff=True
    ).values()
    return frozen["matches"]


@pytest.mark.parametrize("indexed", [True, False])
def test_frozen_and_replayed_absences_match_on_the_same_archive(injury_database, indexed, capfd):
    database = injury_database
    _past_players(database)
    if not indexed:
        change(database, ApifFixtureIndex, "100")
    ingest(database)
    _seal(database)
    fingerprint = hashlib.sha256(database.read_bytes()).hexdigest()
    at = utc(CAPTURE)
    frozen = _freeze(database, at)
    assert frozen[TARGET]["identity_path"] == ("index" if indexed else "read_time")
    corpus = history.load_corpus(database, with_absences=True)
    players = PlayerHistory.read(database, full_metrics=True)
    target = corpus.fixture(TARGET)
    context = _context(corpus, players, at)
    [daily] = context.targets([target], frozen_absences=frozen)
    [replay] = context.targets([target])
    old = corpus._absences.cells(target, at + INCLUSIVE, mode="cutoff")
    current = players._absences
    ids, cells = current.players(target, at + INCLUSIVE)
    assert ids == tuple(daily["absence_roster"].values()) == ((10, 12), (20,))
    receipt = current.identity_receipt(target, at)
    assert receipt["read_time"] is not indexed
    assert receipt["provider_fixture_id"] == "100"
    for side, expected in (("home", 2), ("away", 1)):
        key = f"{side}_absence"
        assert daily[key]["missing_n"] == replay[key]["missing_n"] == expected
        assert cells[key] == replay[key]
        assert old[key]["listed"] is indexed
        assert replay[key]["captured_utc"] == at
    assert current.truncated(at + INCLUSIVE).players(target, at + INCLUSIVE) == (ids, cells)
    assert current.truncated(at).players(target, at + INCLUSIVE)[0] == (None, None)
    if not indexed:
        assert current.cells(target, at + INCLUSIVE, mode="strict") == old
        assert current.cells(target, at + INCLUSIVE, mode="training") == old
        assert current.training_players(target, at + INCLUSIVE)[0] == (None, None)
        training, _ = current.training_players(target, at + INCLUSIVE, captured_only=True)
        assert training == (None, None)
    for mode in ("count", "weighted", "lineup"):
        first, second = context.fold.predict(replace(TRIAL, personnel_mode=mode), [daily, replay])
        np.testing.assert_allclose(first["score_matrix"], second["score_matrix"], rtol=0, atol=1e-9)
    assert _freeze(database, at) == frozen
    assert hashlib.sha256(database.read_bytes()).hexdigest() == fingerprint
    with capfd.disabled():
        logger = logging.Logger(__name__)
        logger.addHandler(logging.StreamHandler())
        logger.info(
            "T189 offline T38 db_sha256=%s indexed=%s legacy_listed=%s replay_ids=%s",
            fingerprint,
            indexed,
            old["home_absence"]["listed"],
            ids,
        )


@pytest.mark.parametrize(
    "case",
    [
        "late_mapping",
        "conflicting_team",
        "two_fixtures",
        "three_hours_and_one_second",
        "late_capture",
        "after_kickoff",
        "empty_latest",
        "same_time_conflict",
    ],
)
def test_daily_and_replay_both_refuse_unproven_identity(injury_database, case):
    database = injury_database
    change(database, ApifFixtureIndex, "100")
    data = document()
    at = utc(CAPTURE) + timedelta(hours=2)
    captured = CAPTURE
    if case == "late_mapping":
        change(database, ApifFixtureIndex, "102", captured_utc=KICKOFF)
    elif case == "conflicting_team":
        change(database, ApifFixtureIndex, "103", home_team_id=4)
    elif case == "two_fixtures":
        other = document()["response"]
        for row in other:
            row["fixture"]["id"] = 999
        data = _page(*data["response"], *other)
    elif case == "three_hours_and_one_second":
        for row in data["response"]:
            row["fixture"]["date"] = "2024-09-10T15:00:01Z"
    elif case == "late_capture":
        at = utc(CAPTURE) - timedelta(seconds=1)
    elif case == "after_kickoff":
        captured = "2024-09-10T12:01:00Z"
        at = utc(KICKOFF) + timedelta(hours=1)
    elif case == "empty_latest":
        ingest(database)
        data = _page()
        captured = "2024-09-09T11:00:00Z"
    elif case == "same_time_conflict":
        ingest(database)
        data = _page(*data["response"][:1])
    ingest(database, data=data, captured=captured)
    _seal(database)
    daily = _freeze(database, at)[TARGET]
    corpus = history.load_corpus(database, with_absences=True)
    archive = PlayerHistory.read(database, full_metrics=True)._absences
    target = corpus.fixture(TARGET)
    counts = corpus._absences.full.cells(target, at + INCLUSIVE, mode="cutoff")
    ids, cells = archive.players(target, at + INCLUSIVE)
    assert ids == (None, None)
    assert cells == counts
    assert not archive.identity_receipt(target, at)
    for side in ("home", "away"):
        assert daily[side]["missing_n"] is None
        assert cells[f"{side}_absence"]["reason"] == "fixture_identity_missing"
