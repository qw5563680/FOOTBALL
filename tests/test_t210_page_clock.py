"""T210-1. A fixture index is an identity check, not a clock for injury receipts."""

from datetime import timedelta

import pytest

from test_injuries_storage import KICKOFF, document, ingest
from test_injuries_storage import injury_database as injury_database
from test_t110_absence_pages import _page, _seal
from test_t112_injury_features import change
from test_t189_replay_roster import TARGET, _freeze
from zucai.models import ApifFixtureIndex, Match
from zucai.predict.base import utc
from zucai.predict.goal_pricing import absence_history, history
from zucai.predict.goal_pricing.t164_players import PlayerHistory

BEFORE = "2024-09-10T11:00:00Z"
AT = utc("2024-09-10T11:30:00Z")
EARLY = "2024-09-10T09:45:00Z"


def _load(db):
    _seal(db)
    corpus = history.load_corpus(db, with_absences=True)
    return corpus.fixture(TARGET), PlayerHistory.read(db, full_metrics=True)._absences


@pytest.mark.parametrize("index_clock", [EARLY, "2024-09-10T13:00:00Z"])
def test_page_after_old_index_and_before_actual_match(injury_database, index_clock):
    db = injury_database
    first, _, _, last = document()["response"]
    ingest(db, data=_page(first, last))
    ingest(db, captured=BEFORE)
    ingest(db, data=_page(first), captured=KICKOFF)
    change(db, ApifFixtureIndex, "100", kickoff_utc=index_clock)
    fingerprint = db.read_bytes()
    target, archive = _load(db)
    frozen = _freeze(db, AT)[TARGET]
    assert frozen["page"]["collected_utc"]
    assert utc(frozen["page"]["collected_utc"]) == utc(BEFORE)
    for mode in ("training", "cutoff", "strict"):
        at = AT if mode != "strict" else utc(KICKOFF)
        cells = archive.cells(target, at, mode=mode)
        for side, n in (("home", 2), ("away", 1)):
            cell = cells[side + "_absence"]
            assert cell["captured_utc"] == utc(BEFORE)
            assert cell["missing_n"] == n == frozen[side]["missing_n"]
            assert cell["raw_sha256"] == frozen["page"]["raw_sha256"]
    for reader in (archive.training_players, archive.players):
        assert reader(target, AT)[0] == ((10, 12), (20,))
        assert reader(target, utc(BEFORE))[0] == ((10,), (20,))
        assert reader(target, utc(KICKOFF) + timedelta(hours=1))[0] == ((10, 12), (20,))
    assert archive.indices[TARGET]["kickoff_utc"] == utc(index_clock)
    assert db.read_bytes() == fingerprint


@pytest.mark.parametrize("page_clock", ["2024-09-10T10:30:00Z", BEFORE])
def test_latest_page_too_late_for_its_own_kickoff(injury_database, page_clock):
    db = injury_database
    ingest(db)
    page = document()
    for row in page["response"]:
        row["fixture"]["date"] = page_clock
    ingest(db, data=page, captured=BEFORE)
    change(db, ApifFixtureIndex, "100", kickoff_utc=EARLY)
    target, archive = _load(db)
    frozen = _freeze(db, AT)[TARGET]
    assert frozen["home"]["missing_n"] is None
    assert frozen["away"]["missing_n"] is None
    for reader in (archive.training_players, archive.players):
        assert reader(target, AT)[0] == (None, None)
    assert ("100" in archive.daily_backfills) == (utc(BEFORE) > utc(page_clock))


@pytest.mark.parametrize("daily", [False, True])
@pytest.mark.parametrize(
    "captured", ["2024-09-09T00:30:00Z", "2024-09-09T01:00:00Z", "2024-09-09T02:00:00Z"]
)
def test_page_uses_its_own_week_for_monday(injury_database, daily, captured):
    db = injury_database
    kickoff = "2024-09-09T01:00:00Z"
    change(db, Match, TARGET, kickoff_utc=kickoff)
    change(db, ApifFixtureIndex, "100", kickoff_utc="2024-09-08T23:30:00Z")
    page = document()
    for row in page["response"]:
        row["fixture"]["date"] = kickoff
    ingest(db, data=page, captured=captured, daily=daily)
    target, archive = _load(db)
    if daily and utc(captured) <= utc(kickoff):
        assert "100" not in archive.daily_backfills
        expected = ((10, 12), (20,)) if utc(captured) < utc(kickoff) else (None, None)
        assert archive.training_players(target, AT)[0] == expected
        return
    monday = utc("2024-09-16T12:00:00Z")
    assert archive.training_players(target, monday)[0] == (None, None)
    ids, cells = archive.training_players(target, monday + timedelta(seconds=1))
    assert ids == ((10, 12), (20,))
    assert cells["home_absence"]["available_utc"] == monday
    assert cells["home_absence"]["source"] == ("daily_backfilled" if daily else "backfilled")


def test_different_row_clocks_require_every_row_to_be_early_or_late(injury_database):
    db = injury_database
    page = document()
    page["response"][0]["fixture"]["date"] = "2024-09-10T10:30:00Z"
    ingest(db, data=page, captured=BEFORE)
    change(db, ApifFixtureIndex, "100", kickoff_utc=EARLY)
    target, archive = _load(db)
    assert archive.players(target, AT)[0] == (None, None)
    assert "100" not in archive.daily_backfills
    assert archive.training_players(target, utc("2024-09-18T12:00Z"))[0] == (None, None)


def test_missing_entry_never_supplies_a_clock():
    index = {"kickoff_utc": utc(EARLY), "provider_fixture_id": "100"}
    rows = {1: {"fixture_kickoff_utc": KICKOFF}, 2: {"fixture_kickoff_utc": BEFORE}}
    for keys in ((), (99,), (1, 99)):
        entries = [{"row_id": key} for key in keys]
        assert absence_history._page_kickoffs({"100": {"entries": entries}}, rows, index) == (
            utc(EARLY),
            utc(EARLY),
        )
    snapshot = {"100": {"entries": [{"row_id": 1}, {"row_id": 2}]}}
    assert absence_history._page_kickoffs(snapshot, rows, index) == (utc(BEFORE), utc(KICKOFF))


def test_no_fixture_in_latest_receipt_does_not_restore_older_counts(injury_database):
    db = injury_database
    ingest(db)
    ingest(db, data=_page(), captured=BEFORE)
    target, archive = _load(db)
    for reader in (archive.training_players, archive.players):
        assert reader(target, AT)[0] == (None, None)
    assert "100" not in archive.daily_backfills
