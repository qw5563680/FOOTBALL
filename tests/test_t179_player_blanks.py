"""Cutoff-visible full-v1 blank inference and accounting for APIF player observations."""

from math import isnan
from types import SimpleNamespace

import numpy as np
import pytest

from test_t164_players import _AT, _MONTH, _PAST, _store, _write_labels
from test_t164_players import injury_database as injury_database
from zucai.predict.base import utc
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.t164_players import (
    FULL_PLAYER_FEATURES,
    PLAYER_BLANK_METRICS,
    PlayerHistory,
    _add,
    _blank_census,
    _blank_receipt,
    _decode,
    _normalize_blanks,
    _totals,
)


def _appearance(player, stats, *, minutes=45, position="F"):
    row = SimpleNamespace(
        role="player_stats",
        player_id=player,
        captured_utc=_PAST,
        available_utc=_PAST,
        kickoff_utc="2024-08-20T12:00Z",
        availability_basis="captured",
        value={"statistics": [stats]},
        minutes=minutes,
        rating=None,
        position=position,
        provider_fixture_id="103",
        raw_sha256="a" * 64,
        raw_location="fixture",
        version=1,
        captured_before_kickoff=False,
    )
    return _decode(row, full_metrics=True).appearance


def _at(appearance, field):
    return appearance.per90[FULL_PLAYER_FEATURES.index(field)]


def test_blank_metrics_inventory_excludes_ratings_non_counts_and_flags():
    assert len(PLAYER_BLANK_METRICS) == 27
    assert set(FULL_PLAYER_FEATURES) - set(PLAYER_BLANK_METRICS) == {
        "rating",
        "goals_prevented",
        "captain",
        "substitute",
    }


def test_both_teams_determine_each_field_and_contribute_zero_minutes():
    home = _appearance(1, {"shots": {"total": None, "on": None}}, minutes=45)
    away = _appearance(2, {"shots": {"total": "0", "on": 2}}, minutes=30)
    counts = _blank_census()
    (normalized,), (observed,) = _normalize_blanks((home,), (away,), counts=counts)
    assert isnan(_at(normalized, "shots")) and _at(observed, "shots") == 0
    assert _at(normalized, "shots_on_target") == 0
    assert _at(observed, "shots_on_target") == 6
    assert isnan(_at(home, "shots_on_target"))  # The retained reading stays unmodified.
    by_field = _blank_receipt(counts)
    assert by_field["shots"] == {"original": 1, "zeroed": 0, "missing": 1}
    assert by_field["shots_on_target"] == {"original": 1, "zeroed": 1, "missing": 0}
    assert by_field["offsides"] == {"original": 0, "zeroed": 0, "missing": 2}

    latter = _appearance(1, {"shots": {"on": 2}}, minutes=45)
    totals = _totals(FULL_PLAYER_FEATURES)
    for row in (normalized, latter):
        _add(totals, row, 1)
    column = FULL_PLAYER_FEATURES.index("shots_on_target")
    assert totals.minutes[column] == 90
    assert totals.weighted[column] / totals.minutes[column] == 2


@pytest.mark.parametrize(("zeros", "make_zero"), [(0, True), (1, False), (2, False)])
def test_wholly_blank_field_uses_strict_match_majority(zeros, make_zero):
    left = _appearance(1, {"shots": {"total": None}, "offsides": None}, minutes=90)
    right = _appearance(
        2,
        {
            "shots": {"total": 1},
            "cards": {"yellow": 0 if zeros else None, "red": 0 if zeros > 1 else None},
        },
        minutes=90,
    )
    (home,), (away,) = _normalize_blanks((left,), (right,))
    assert _at(home, "shots") == 0 and _at(away, "shots") == 1
    for player in (home, away):
        value = _at(player, "offsides")
        assert (value == 0) if make_zero else isnan(value)
    # These quantities keep their own missing-value policy even in implicit-zero games.
    for key in ("rating", "goals_prevented", "substitute", "captain"):
        assert all(isnan(_at(player, key)) for player in (home, away))


def test_unparseable_counts_stay_missing_even_in_implicit_zero_game():
    left = _appearance(1, {"shots": {"total": "bad", "on": None}, "offsides": -2}, minutes=90)
    right = _appearance(2, {"shots": {"total": 3, "on": 1}}, minutes=90)
    counts = _blank_census()
    (home,), (away,) = _normalize_blanks((left,), (right,), counts=counts)
    assert isnan(_at(home, "shots")) and _at(away, "shots") == 3
    assert _at(home, "shots_on_target") == 0
    assert isnan(_at(home, "offsides")) and _at(away, "offsides") == 0
    assert _blank_receipt(counts)["offsides"] == {"original": 0, "zeroed": 1, "missing": 1}


def test_outfield_rows_neither_create_nor_veto_keeper_counts():
    left = _appearance(1, {"goals": {"saves": None}, "penalty": {"saved": None}}, position="G")
    fullback = _appearance(2, {"goals": {"saves": 0}, "penalty": {"saved": 0}}, position="D")
    right = _appearance(3, {"goals": {"saves": 3}, "penalty": {"saved": 1}}, position="G")
    counts = _blank_census()
    (keeper, defender), _ = _normalize_blanks((left, fullback), (right,), counts=counts)
    for feature in ("saves", "penalties_saved"):
        assert _at(keeper, feature) == 0 and isnan(_at(defender, feature))
        assert _blank_receipt(counts)[feature] == {"original": 1, "zeroed": 1, "missing": 0}


def _provider_side(team, players):
    return {
        "team": {"id": team},
        "players": [
            {
                "player": {"id": number},
                "statistics": [
                    {
                        "games": {"minutes": minutes, "position": "F", "rating": "6.5"},
                        "shots": {"total": value},
                    }
                ],
            }
            for number, minutes, value in players
        ],
    }


def _visible_values(history, fixture, at):
    members = history._members(fixture, at)
    return history._match_appearances(members, fixture["kickoff_utc"], at)


def test_latest_visible_played_rows_and_fold_census_preserve_cutoff_and_database(injury_database):
    database = injury_database
    _write_labels(database)
    # Two explicit zeros are ineligible (0 or >120 minutes). A played 120-minute
    # row remains eligible; today's provider period check already happened at ingest.
    home = [(number, 45, None) for number in range(10, 21)] + [(21, 0, 0)]
    away = [(31, 120, 2), *((number, 75, None) for number in range(32, 43)), (43, 121, 0)]
    _store(database, "players", "103", [_provider_side(1, home), _provider_side(3, away)], _PAST)
    corpus = load_corpus(database)
    fixture = corpus.fixture("fd:older")
    at = utc("2024-08-22T00:00Z")
    original = PlayerHistory.read(database, full_metrics=True)
    inputs = corpus.view(at, with_schedule=False)
    (early_home, early_away) = _visible_values(original, fixture, at)
    assert [player.player for player in early_home] == list(range(10, 21))
    assert [player.player for player in early_away] == list(range(31, 43))
    assert _at(early_home[0], "shots") == 0
    assert _at(early_away[0], "shots") == 1.5
    assert original.blank_counts(inputs, at)["shots"] == {"original": 1, "zeroed": 22, "missing": 0}

    revised = utc("2024-08-24T15:00Z")
    _store(
        database,
        "players",
        "103",
        [_provider_side(1, home), _provider_side(3, [(31, 120, 0), *away[1:]])],
        revised.isoformat(),
    )
    history = PlayerHistory.read(database, full_metrics=True)
    assert history.blank_counts(inputs, at) == original.blank_counts(inputs, at)
    assert history.blank_counts(inputs, revised) == original.blank_counts(inputs, at)
    after = utc("2024-08-24T16:00Z")
    updated_home, updated_away = _visible_values(history, fixture, after)
    assert isnan(_at(updated_home[0], "shots")) and _at(updated_away[0], "shots") == 0
    assert history.blank_counts(inputs, after)["shots"] == {
        "original": 1,
        "zeroed": 0,
        "missing": 22,
    }

    before = database.read_bytes()
    month = utc(_MONTH)
    rows = corpus.view(month, with_schedule=False)
    fit = history.fit(_AT, rows, np.tile([3.0, 2.0], (len(rows), 1)))
    assert fit.coefficients["n_sides"] == 2
    assert fit.coefficients["observed_counts"]["rating"] == 2
    assert fit.coefficients["observed_counts"]["shots"] == 1
    assert fit.coefficients["blank_counts"] == history.blank_counts(rows, month)
    assert fit.coefficients["blank_counts"]["shots"] == {"original": 1, "zeroed": 0, "missing": 22}
    assert fit.coefficients["blank_counts"]["saves"] == {"original": 0, "zeroed": 0, "missing": 0}
    assert history.truncated(month).blank_counts(rows, month) == history.blank_counts(rows, month)
    legacy = PlayerHistory.read(database).fit(_AT, rows, np.tile([3.0, 2.0], (len(rows), 1)))
    assert not {"observed_counts", "blank_counts"} & legacy.coefficients.keys()
    assert database.read_bytes() == before
