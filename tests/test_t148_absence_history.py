"""T148 reads T38 receipts with separate measured and assumed availability clocks."""

import copy
import hashlib
import sqlite3

import pandas as pd
import pytest

from test_injuries_storage import KICKOFF, document, ingest
from test_injuries_storage import injury_database as injury_database
from test_t110_absence_pages import _page, _seal
from zucai.db import get_engine, session_scope
from zucai.models import Match, Result
from zucai.predict.goal_pricing.history import THREE_HOURS, future_rows_used, load_corpus

_TARGET = "fd:target"
_CAPTURE = "2024-09-10T11:00:00Z"
_LATE_FETCH = "2026-12-04T08:00:00Z"
_WEEKLY = "2024-09-09T00:00:00Z"
_MONDAY = pd.Timestamp("2024-09-16T12:00:00Z")


def _finish(database):
    engine = get_engine(database)
    try:
        with session_scope(engine) as session:
            session.get(Match, _TARGET).status = "finished"
            session.add(
                Result(
                    match_id=_TARGET,
                    home_goals=2,
                    away_goals=1,
                    ht_home_goals=1,
                    ht_away_goals=0,
                    available_utc="2024-09-10T15:00:00Z",
                    available_source="captured",
                )
            )
    finally:
        engine.dispose()


def _training(corpus, cutoff, **kwargs):
    return next(row for row in corpus.view(cutoff, **kwargs) if row["match_id"] == _TARGET)


def _target(corpus, cutoff, mode):
    (fixture,) = corpus.matches(_WEEKLY, _MONDAY + pd.Timedelta(days=1))
    (row,) = corpus.targets(cutoff, [fixture], absence_mode=mode)
    return row


def test_latest_pregame_page_beats_backfill_and_unlisted_side_stays_missing(injury_database):
    database = injury_database
    ingest(database)
    _, questionable, _, _ = document()["response"]
    ingest(database, data=_page(questionable), captured=_CAPTURE)
    ingest(database, captured=KICKOFF)  # At kickoff, so its entries are not pregame.
    ingest(database, daily=False, captured=_LATE_FETCH)
    _finish(database)
    _seal(database)
    original = hashlib.sha256(database.read_bytes()).hexdigest()
    corpus = load_corpus(database, with_absences=True)

    training = _training(corpus, _MONDAY + pd.Timedelta(seconds=1))
    home, away = (training[f"{side}_absence"] for side in ("home", "away"))
    assert home["listed"] is True and home["missing_n"] == 0
    assert home["source"] == "captured"
    assert home["available_utc"] == home["captured_utc"] == pd.Timestamp(_CAPTURE)
    assert home["provider_fixture_id"] == "100" and len(home["receipt_sha256"]) == 64
    assert away["listed"] is False and away["missing_n"] is None
    assert away["reason"] == "team_absent_from_capture"
    (fixture,) = corpus.matches(_WEEKLY, _MONDAY + pd.Timedelta(days=1))
    targets = corpus.targets(_WEEKLY, [fixture])
    for target in (
        _target(corpus, _WEEKLY, "strict"),
        *corpus.optimistic_reference_absences(_WEEKLY, targets),
    ):
        assert target["home_absence"] == home
        assert target["away_absence"] == away
    assert _target(corpus, _WEEKLY, "cutoff")["home_absence"]["missing_n"] is None
    assert hashlib.sha256(database.read_bytes()).hexdigest() == original


def test_backfill_available_after_following_monday_and_excluded_from_strict(injury_database):
    database = injury_database
    ingest(database, captured="2026-12-03T08:00:00Z", daily=False)
    home, _, _, away = document()["response"]
    ingest(database, data=_page(home, away), captured=_LATE_FETCH, daily=False)
    _finish(database)
    _seal(database)
    corpus = load_corpus(database, with_absences=True)

    for policy in ("conservative", THREE_HOURS):
        at_cutoff = _training(corpus, _MONDAY, policy=policy)
        assert at_cutoff["home_absence"]["missing_n"] is None
        assert at_cutoff["away_absence"]["source"] is None
        assert (
            _training(corpus.truncated(_MONDAY, policy=policy), _MONDAY, policy=policy) == at_cutoff
        )
        later = _training(corpus, _MONDAY + pd.Timedelta(seconds=1), policy=policy)
        assert later["home_absence"]["missing_n"] == later["away_absence"]["missing_n"] == 1
        assert later["home_absence"]["source"] == "backfilled"
        assert later["home_absence"]["available_utc"] == _MONDAY
        assert later["home_absence"]["captured_utc"] == pd.Timestamp(_LATE_FETCH)
        assert future_rows_used([later], _MONDAY) == 1
    (fixture,) = corpus.matches(_WEEKLY, _MONDAY + pd.Timedelta(days=1))
    targets = corpus.targets(_WEEKLY, [fixture])
    assert "home_absence" not in targets[0]
    (reference,) = corpus.optimistic_reference_absences(_WEEKLY, targets)
    assert reference["home_absence"]["missing_n"] == 1
    assert reference["home_absence"]["available_utc"] > reference["kickoff_utc"]
    (strict,) = corpus.target_absences(_WEEKLY, targets)
    for side in ("home", "away"):
        assert strict[f"{side}_absence"]["missing_n"] is None
        assert strict[f"{side}_absence"]["receipt_sha256"] is None
    assert corpus.target_absences(_MONDAY + pd.Timedelta(days=1), targets) == [strict]
    with pytest.raises(ValueError, match="未知的进球定价伤停回放口径"):
        corpus.target_absences(_WEEKLY, targets, absence_mode="optimistic_reference")
    with pytest.raises(ValueError, match="未知的进球定价伤停回放口径"):
        corpus.targets(_WEEKLY, [fixture], absence_mode="optimistic_reference")
    capture_only = corpus.truncated_absence_receipts(fixture["kickoff_utc"])
    assert capture_only.target_absences(_WEEKLY, targets) == [strict]
    assert capture_only.optimistic_reference_absences(_WEEKLY, targets) == [strict]
    assert "home_absence" not in _training(load_corpus(database), _MONDAY)
    sha = reference["home_absence"]["receipt_sha256"]
    (database.parent / "state/injuries_captures" / f"{sha}.json.gz").unlink()
    without_late_page = load_corpus(database, with_absences=True)
    assert without_late_page.target_absences(_WEEKLY, targets) == [strict]
    (without_reference,) = without_late_page.optimistic_reference_absences(_WEEKLY, targets)
    assert without_reference["home_absence"]["missing_n"] is None


def test_cutoff_truncates_late_receipts_and_never_binds_a_different_fixture(injury_database):
    database = injury_database
    ingest(database, captured=_CAPTURE)
    _finish(database)
    _seal(database)
    corpus = load_corpus(database, with_absences=True)
    (fixture,) = corpus.matches(_WEEKLY, _MONDAY)
    original = corpus.targets(_WEEKLY, [fixture])
    before_cutoff = corpus.target_absences(_WEEKLY, original, absence_mode="cutoff")
    cropped = corpus.truncated(_WEEKLY)
    assert cropped.target_absences(_WEEKLY, original, absence_mode="cutoff") == before_cutoff
    assert (
        cropped.target_absences(_WEEKLY, original, absence_mode="strict")[0]["home_absence"][
            "missing_n"
        ]
        is None
    )
    (strict,) = corpus.target_absences(_WEEKLY, original)
    assert strict["home_absence"]["missing_n"] == 2
    (actual_only,) = corpus.truncated_absence_receipts(fixture["kickoff_utc"]).target_absences(
        _WEEKLY, original
    )
    assert actual_only == strict
    (early,) = corpus.truncated_absence_receipts(_CAPTURE).target_absences(_WEEKLY, original)
    assert early["home_absence"]["missing_n"] is None
    (mismatch,) = corpus.target_absences(
        _WEEKLY, [dict(fixture, home_id=fixture["away_id"])], absence_mode="strict"
    )
    assert mismatch["home_absence"]["reason"] == "fixture_identity_mismatch"
    with sqlite3.connect(database) as connection:
        connection.execute("DROP TABLE odds")
    odds_free = load_corpus(database, with_absences=True)
    assert _target(odds_free, _WEEKLY, "strict") == _target(corpus, _WEEKLY, "strict")


def test_same_player_counts_once_and_only_the_model_number_is_capped(injury_database):
    database = injury_database
    home = document()["response"][0]
    distinct = []
    for player_id in range(200, 212):
        row = copy.deepcopy(home)
        row["player"]["id"] = player_id
        distinct.append(row)
    duplicate = copy.deepcopy(home)
    distinct_same_type = copy.deepcopy(home)
    distinct_same_type["player"]["id"] = 213
    ingest(database, data=_page(home, duplicate, distinct_same_type), captured=_CAPTURE)
    _finish(database)
    _seal(database)
    paired = _target(load_corpus(database, with_absences=True), _WEEKLY, "strict")
    assert paired["home_absence"]["missing_n"] == 2

    ingest(database, data=_page(*distinct), captured="2024-09-10T11:30:00Z")
    _seal(database)
    capped = _target(load_corpus(database, with_absences=True), _WEEKLY, "strict")
    assert capped["home_absence"]["missing_n"] == 10
    with sqlite3.connect(database) as connection:
        assert connection.execute(
            "SELECT count(*) FROM match_injuries WHERE player_id BETWEEN 200 AND 211"
        ).fetchone() == (12,)


def test_verified_receipt_with_a_missing_stored_player_has_no_usable_count(injury_database):
    database = injury_database
    ingest(database, captured=_CAPTURE)
    _finish(database)
    _seal(database)
    with sqlite3.connect(database) as connection:
        connection.execute("DELETE FROM match_injuries WHERE player_id = 11")
    corpus = load_corpus(database, with_absences=True)
    target = _target(corpus, _WEEKLY, "strict")
    for side in ("home", "away"):
        evidence = target[f"{side}_absence"]
        assert evidence["listed"] is False
        assert evidence["missing_n"] is None
        assert evidence["reason"] == "unusable"
        assert evidence["receipt_sha256"]
