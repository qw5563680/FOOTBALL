"""Rosters found after the exam's cutoff get a row of their own. They never touch the score."""

import json

import pytest

from test_injuries_storage import ingest
from test_injuries_storage import injury_database as injury_database
from test_t110_absence_pages import _seal
from test_t148_absence_history import _finish
from test_t164_players import _BACKFILL_CAPTURE, _TARGET, _past_players
from test_t164_report import _row, _write
from test_t184_full_history import _context
from test_t212_cache_order import archive as archive
from test_t245_full_replay import _rows
from test_t245_full_replay import inputs as inputs
from zucai.predict.base import utc
from zucai.predict.goal_pricing import history
from zucai.predict.goal_pricing.absence_history import AbsenceHistory
from zucai.predict.goal_pricing.replay import _json
from zucai.predict.goal_pricing.t150_report import later_summary
from zucai.predict.goal_pricing.t164_model import CandidateFold, Trial, _full_absence_counts
from zucai.predict.goal_pricing.t164_players import PlayerHistory
from zucai.predict.goal_pricing.t164_report import summarize

# The page of the sample library was captured on 09-09 at 10:00, for a kickoff on 09-10 at 12:00.
EXAM = utc("2024-09-09T08:00:00Z")
SEEN = utc("2024-09-09T10:05:00Z")
AFTER_MATCH = "2024-09-11T12:00:00Z"
TRIALS = [
    Trial("t164-b", 10, False, 0, "goals", mode, 10, use_absence_counts=False)
    for mode in ("weighted", "expected")
]


def _fold(database, at):
    _finish(database)
    _seal(database)
    corpus = history.load_corpus(database, with_absences=True)
    context = _context(corpus, PlayerHistory.read(database, full_metrics=True), at)
    return context, context.targets([corpus.fixture(_TARGET)])


@pytest.mark.parametrize(
    "source,page",
    [
        ("captured", {}),
        ("daily_backfilled", dict(captured=AFTER_MATCH)),
        ("backfilled", dict(daily=False, captured=_BACKFILL_CAPTURE)),
    ],
)
def test_later_roster_reaches_only_the_flagged_copy(injury_database, source, page):
    _past_players(injury_database)
    ingest(injury_database, **page)
    context, targets = _fold(injury_database, EXAM)
    official = [_json(context.fold.predict(trial, targets)) for trial in TRIALS]
    assert not targets[0]["home_absence"]["listed"]

    [(index, later)] = context.later_absences(targets).items()
    assert index == 0 and later["home_absence"]["source"] == source
    assert later["absence_roster"] == {"home": (10, 12), "away": (20,)}
    for trial in TRIALS:
        [known] = context.fold.inputs(trial, [later])
        assert known["absence"]["home"] == dict(known=True, missing_n=2)
        assert known["absence"]["away"] == dict(known=True, missing_n=1)
        assert known["personnel"]["home"]["absence_players_n"] == 2
    # Only the flag opens the door. The same roster without it is refused, as before.
    closed = {key: value for key, value in later.items() if key != "later_absences"}
    for row in (targets[0], closed):
        for trial in TRIALS:
            [refused] = context.fold.inputs(trial, [row])
            assert refused["absence"]["home"] == dict(known=False, missing_n=None)
            assert refused["personnel"]["home"]["absence_players_n"] is None
    # The training clock does not listen to the flag either.
    counts = _full_absence_counts(later, EXAM, training=True)[0]
    assert all(value != value for value in counts)
    # Everything official stays where it was.
    assert [_json(context.fold.predict(trial, targets)) for trial in TRIALS] == official
    assert not any("later_absences" in row for row in (*targets, *context.history))


@pytest.mark.parametrize("stored", [True, False])
def test_nothing_changes_when_the_roster_was_seen_or_never_found(injury_database, stored):
    _past_players(injury_database)
    if stored:
        ingest(injury_database)
        ingest(injury_database, daily=False, captured=_BACKFILL_CAPTURE)
    context, targets = _fold(injury_database, SEEN)
    assert targets[0]["home_absence"]["listed"] is stored
    assert context.later_absences(targets) == {}


def test_full_replay_keeps_the_row_apart(inputs, monkeypatch):
    plain = inputs("plain")
    before = _rows(plain / "predictions.jsonl")
    # Not the first match of its week, so a row written to the wrong place shows.
    wanted = next(
        row["match_id"]
        for left, row in zip(before, before[1:], strict=False)
        if left["cutoff_utc"] == row["cutoff_utc"]
    )

    def found(self, row, cutoff, real=AbsenceHistory.later_players):
        rosters, cells = real(self, row, cutoff)
        if row["match_id"] != wanted:
            return rosters, cells
        cell = dict(listed=True, source="backfilled", available_utc=utc("2024-12-01T00:00Z"))
        cells = dict(home_absence=dict(cell, missing_n=2), away_absence=dict(cell, missing_n=1))
        return ((10, 12), (20,)), cells

    # The sample library learns nothing from rosters. Give the second answer a face of its own.
    shown = dict(h=0.5, d=0.3, a=0.2)

    def predict(self, trial, targets, real=CandidateFold.predict, **options):
        answers = real(self, trial, targets, **options)
        for target, answer in zip(targets, answers, strict=True):
            if target.get("later_absences"):
                answer["probabilities"] = dict(answer["probabilities"], had=shown)
        return answers

    monkeypatch.setattr(AbsenceHistory, "later_players", found)
    monkeypatch.setattr(CandidateFold, "predict", predict)
    rows = {row["match_id"]: row for row in _rows(inputs("found") / "predictions.jsonl")}
    primary = json.loads((plain / "selection.json").read_bytes())["primary"]
    for old in before:
        new = rows.pop(old["match_id"])
        own = new["predictions"].pop("later_absences")
        assert own.keys() == {
            "probabilities",
            "expected_home_goals",
            "expected_away_goals",
            "used",
        }
        assert own["used"] is (old["match_id"] == wanted)
        official = new["predictions"][primary]["probabilities"]
        assert own["probabilities"] == (dict(official, had=shown) if own["used"] else official)
        assert official["had"] != shown
        # Not one official number moves when a later roster turns up.
        assert not old["predictions"].pop("later_absences")["used"]
        assert old == new
    assert not rows
    text = (plain.parent / "found/README.md").read_text(encoding="utf-8")
    assert "### 只给看、不算数：后来才有的名单也用上" in text
    assert "| 合计（1 场 / 1 周） | 胜平负 | 1 场 / 1 周，" in text
    receipt = json.loads((plain.parent / "found/manifest.json").read_bytes())
    assert receipt["audit"]["used_after_cutoff"] == 0


def test_only_the_matches_with_a_later_roster_are_compared(tmp_path):
    days = ("2026-11-02", "2026-11-09", "2026-11-16")
    rows = [_row(f"test:{day}", f"{day}T12:00:00+00:00") for day in days]
    for row, used in zip(rows, (True, True, False), strict=True):
        chance = dict(had=dict(h=0.6, d=0.3, a=0.1))
        row["predictions"]["later_absences"] = dict(probabilities=chance, used=used)
    models, references = tmp_path / "predictions.jsonl", tmp_path / "references.jsonl"
    _write(references, [dict(match_id=row["match_id"], comparisons={}) for row in rows])

    def report():
        _write(models, rows)
        return summarize(models, references, primary="t164-a")

    later = report()["absences"]["later"]
    pair = later["combined"]["pools"]["had"]
    assert (later["combined"]["n"], later["combined"]["weeks"], pair["n"]) == (2, 2, 2)
    # Later minus official, so a roster that helps gives a negative number: ln 0.5 - ln 0.6.
    assert pair["difference"] == pytest.approx(-0.1823215567939546)
    for row in rows:
        del row["predictions"]["later_absences"]
    assert "later" not in report()["absences"]
    assert later_summary({"combined": []}, "t164-a")["combined"]["n"] == 0


def test_one_known_side_already_keeps_the_official_roster(injury_database, monkeypatch):
    _past_players(injury_database)
    ingest(injury_database)
    context, [target] = _fold(injury_database, EXAM)

    def unexpected(*args):
        pytest.fail("A match with one known side must never query the later roster")

    monkeypatch.setattr(AbsenceHistory, "later_players", unexpected)
    known = {"listed": True, "missing_n": 0}
    targets = [dict(target, home_absence=known), dict(target, away_absence=known)]
    assert context.later_absences(targets) == {}


def test_a_later_roster_of_one_side_is_enough(injury_database, monkeypatch):
    _past_players(injury_database)
    context, targets = _fold(injury_database, EXAM)
    known = dict(
        listed=True, missing_n=2, source="backfilled", available_utc=utc("2024-12-01T00:00Z")
    )
    cells = dict(home_absence=known, away_absence=dict(listed=False, missing_n=None))
    monkeypatch.setattr(AbsenceHistory, "later_players", lambda *args: (((10, 12), None), cells))
    [later] = context.later_absences(targets).values()
    assert later["absence_roster"] == {"home": (10, 12), "away": None}
    for trial in TRIALS:
        [entry] = context.fold.inputs(trial, [later])
        assert entry["absence"]["home"] == dict(known=True, missing_n=2)
        assert entry["absence"]["away"] == dict(known=False, missing_n=None)
