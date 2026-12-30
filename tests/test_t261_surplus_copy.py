"""Synthetic, offline: one match that the provider numbered twice counts once."""

import pandas as pd
import pytest

from test_t226_awarded_results import CUTOFF, contexts, entry, learned, view
from test_t226_awarded_results import listed as listed
from test_t226_awarded_results import world as world
from zucai.predict.goal_pricing import history
from zucai.predict.goal_pricing.history import _full_training_rows
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule

PAGE = dict(path="state/catalogue/1-1/backfill/45-2024.json", sha256="a" * 64)
NOBODY = ["home", "away"]


def surplus(key, score, **changes):
    return entry(key, "unknown_90", score, **{"evidence": [PAGE], "wrong_sides": NOBODY, **changes})


@pytest.mark.parametrize("day", [4, 5])
def test_a_second_number_for_one_match_leaves_no_trace(world, listed, day):
    plain = history.HistoryCorpus(world)
    before = view(plain)
    world.game("apif:copy", day, 1, 2, (0, 3), hour=13)
    twice = view(history.HistoryCorpus(world))
    assert "apif:copy" in learned(twice) and contexts(twice) != contexts(before)
    listed(surplus("apif:copy", (0, 3)))
    corpus = history.HistoryCorpus(world)
    rows = view(corpus)
    assert [e.reason for e in corpus.awarded] == [None]
    assert rows == before and contexts(rows) == contexts(before)
    # The tables may keep the row, but under two clubs that are nobody.
    official = [row for row in corpus.official_results(CUTOFF, rows) if row["home_id"] > 0]
    assert learned(official) == learned(plain.official_results(CUTOFF, before))
    games = MotivationSchedule(corpus._fixtures, {})._fixtures
    assert not [f for f in games if f.match_id == "apif:copy" and {1, 2} & set(f.sides)]


def test_the_right_row_survives_when_its_copy_is_turned_round(world, listed):
    """Reversed twins at the same kickoff would both be dropped from the full history."""
    before = _full_training_rows(view(history.HistoryCorpus(world)))
    world.game("apif:turned", 4, 2, 1, (3, 0), hour=12)
    both = _full_training_rows(view(history.HistoryCorpus(world)))
    assert not {"fd:ruled", "apif:turned"} & set(learned(both))
    listed(surplus("apif:turned", (3, 0), home="乙", away="甲"))
    corpus = history.HistoryCorpus(world)
    assert [e.reason for e in corpus.awarded] == [None]
    assert _full_training_rows(view(corpus)) == before


def test_the_copy_is_not_asked_in_the_exam_either(world, listed):
    world.game("apif:copy", 5, 1, 2, (0, 3))
    listed(surplus("apif:copy", (0, 3)))
    corpus = history.HistoryCorpus(world)
    asked = corpus.matches(pd.Timestamp("2026-09-01T00:00Z"), CUTOFF)
    assert "apif:copy" not in {row["match_id"] for row in asked}
