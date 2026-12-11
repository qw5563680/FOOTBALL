"""Verify the full player profile against persisted cutoff-scoped offline observations."""

import json
from copy import deepcopy
from math import isfinite, isnan
from pathlib import Path

import numpy as np
import pytest

from test_t164_players import _AT, _MONTH, _PAST, _store, _write_labels
from test_t164_players import injury_database as injury_database
from zucai.predict.base import utc
from zucai.predict.goal_pricing.history import load_corpus
from zucai.predict.goal_pricing.t164_players import (
    FULL_PLAYER_FEATURES,
    PLAYER_FEATURES,
    PlayerHistory,
    _Appearance,
    _per90,
    _team_vector,
)

RAW = {
    "passes": {"total": 50, "accuracy": "35", "key": 4},
    "duels": {"total": 9, "won": 2},
    "dribbles": {"attempts": 5, "past": 3, "success": 1},
    "cards": {"yellow": 1, "red": 0},
    "penalty": {"won": 2, "commited": 1, "missed": 1, "saved": 1, "scored": 2},
    "games": {"substitute": True, "captain": False, "number": 99},
    "goals": {"total": 3, "assists": 2, "conceded": 1, "saves": 4},
}
NEW = {
    "passes": 50,
    "passes_accurate": 35,
    "duels": 9,
    "dribble_attempts": 5,
    "dribbled_past": 3,
    "yellow_cards": 1,
    "red_cards": 0,
    "penalties_won": 2,
    "penalties_committed": 1,
    "penalties_missed": 1,
    "penalties_saved": 1,
    "substitute": 1,
    "captain": 0,
    "goals": 3,
    "assists": 2,
    "goals_conceded": 1,
    "penalties_scored": 2,
}


def _metrics(values):
    return dict(zip(FULL_PLAYER_FEATURES, values, strict=True))


def test_all_17_fields_follow_their_per_90_units_and_source_spelling():
    assert FULL_PLAYER_FEATURES == (*PLAYER_FEATURES, *NEW)
    values = _per90(RAW, 7, "G", 45, full_metrics=True)
    assert dict(zip(NEW, values[len(PLAYER_FEATURES) :], strict=True)) == {
        key: value if key in {"substitute", "captain"} else value * 2 for key, value in NEW.items()
    }
    legacy = _per90(RAW, 7, "G", 45)
    assert values[0] == 7 and legacy[0] == 14
    np.testing.assert_array_equal(values[1 : len(PLAYER_FEATURES)], legacy[1:])
    assert "number" not in FULL_PLAYER_FEATURES and "shirt_number" not in FULL_PLAYER_FEATURES


def test_nulls_are_missing_and_only_goalkeepers_count_penalty_saves():
    stats = {group: dict.fromkeys(fields) for group, fields in RAW.items()}
    assert all(isnan(value) for value in _per90(stats, None, "G", 30, full_metrics=True))
    for position in ("D", "M", "F", None):
        full = _metrics(_per90(RAW, 7, position, 30, full_metrics=True))
        assert isnan(full["penalties_saved"]) and isnan(full["saves"])
        assert full["goals_conceded"] == 3
    raw = {**RAW, "games": {"substitute": None, "captain": True}}
    full = _metrics(_per90(raw, 7, "G", 30, full_metrics=True))
    assert isnan(full["substitute"]) and full["captain"] == 1


def test_short_appearance_keeps_rating_and_flags_but_scales_counts():
    short = _per90(RAW, "6.5", "F", 10, full_metrics=True)
    assert _metrics(short)["rating"] == 6.5
    assert _metrics(short)["substitute"] == 1
    assert _metrics(short)["passes_accurate"] == 315
    appearances = [
        _Appearance(1, 10, "F", short, False),
        _Appearance(2, 90, "F", _per90(RAW, 5, "F", 90, full_metrics=True), True),
        *[
            _Appearance(pid, 90, "F", _per90(RAW, None, "F", 90, full_metrics=True), True)
            for pid in range(3, 12)
        ],
    ]
    vector = _metrics(_team_vector(appearances, full_metrics=True))
    assert vector["rating"] == pytest.approx(5 + 6.5 * 10 / 90)
    assert vector["passes_accurate"] == pytest.approx(385)


def _player(player_id, minutes, *, substitute, captain, position="F", low=False):
    raw = deepcopy(RAW)
    raw["games"].update(minutes=minutes, substitute=substitute, captain=captain, position=position)
    if low:
        raw["passes"].update(total=5, accuracy="2", key=0)
    return {"player": {"id": player_id}, "statistics": [raw]}


def _team(team_id, player_start, counts, *, low=False):
    starters = [
        _player(pid, 43 + index % 7, substitute=False, captain=index == 1, low=low)
        for index, pid in enumerate(range(player_start, player_start + 11))
    ]
    replaces = [
        _player(pid, 13 + index, substitute=True, captain=False, low=low)
        for index, pid in enumerate(range(player_start + 11, player_start + 11 + counts))
    ]
    return {"team": {"id": team_id}, "players": starters + replaces}


def test_persisted_full_profile_counts_substitutions_and_fits_constant_captain_zero(
    injury_database,
):
    database = injury_database
    _write_labels(database)
    _store(database, "players", "103", [_team(1, 10, 2), _team(3, 31, 3, low=True)], _PAST)
    corpus = load_corpus(database)
    rows = corpus.view(_MONTH, with_schedule=False)
    earned = np.tile([3.0, 2.0], (len(rows), 1))
    advanced = PlayerHistory.read(database, full_metrics=True)
    simple = PlayerHistory.read(database)
    assert (
        advanced.feature_names == FULL_PLAYER_FEATURES and simple.feature_names == PLAYER_FEATURES
    )
    fixture = corpus.fixture("fd:older")
    cutoff = utc(_MONTH)
    members = advanced._members(fixture, cutoff)
    for side, substitution_count in (("home", 2), ("away", 3)):
        appearances = advanced._appearances(members, side, fixture["kickoff_utc"], cutoff)
        vector = _metrics(_team_vector(appearances, full_metrics=True))
        assert vector["substitute"] == substitution_count
        assert vector["captain"] == 1
        assert isnan(vector["penalties_saved"])

    full_fit = advanced.fit(_AT, rows, earned)
    assert full_fit.coefficients["n_sides"] == 2
    for direction in ("attack", "defense"):
        weights = full_fit.coefficients[direction]
        assert tuple(weights) == FULL_PLAYER_FEATURES and all(map(isfinite, weights.values()))
        assert weights["captain"] == weights["penalties_saved"] == 0
        assert weights["substitute"] != 0 and weights["passes_accurate"] != 0
    assert simple.fit(_AT, rows, earned).coefficients["attack"].keys() == set(PLAYER_FEATURES)
    assert advanced.truncated(_MONTH).fit(_AT, rows, earned).coefficients == full_fit.coefficients
    scores = full_fit._squads(rows, full_fit.cutoff, 180, 0, 10).scores
    assert scores and all(isfinite(value) for pair in scores.values() for value in pair)


def test_partly_missing_captain_or_substitute_flags_leave_the_team_counts_unknown():
    missing = {**RAW, "games": {"captain": None, "substitute": None}}
    players = [
        _Appearance(
            pid, 90, "F", _per90(RAW if pid else missing, 6, "F", 90, full_metrics=True), False
        )
        for pid in range(11)
    ]
    totals = _metrics(_team_vector(players, full_metrics=True))
    assert isnan(totals["captain"]) and isnan(totals["substitute"])
    assert totals["passes_accurate"] == 385


def test_real_pass_accuracy_records_are_counts_and_not_integer_percentages():
    source = (
        Path(__file__).resolve().parents[1]
        / "data/fixtures/t164-backfill/47639144775-1.observed.json"
    )
    document = json.loads(source.read_bytes())
    batch_values = {}
    for fixture in document["batch"]["response"]:
        for side in fixture["players"]:
            for player in side["players"]:
                (stats,) = player["statistics"]
                match = fixture["fixture"]["id"]
                key = (match, side["team"]["id"], player["player"]["id"])
                batch_values[key] = (stats["passes"]["total"], int(stats["passes"]["accuracy"]))
    single_values = {}
    for single in document["singles"]:
        response = single["response"]
        if response["get"] != "fixtures/players":
            continue
        match = int(response["parameters"]["fixture"])
        for side in response["response"]:
            for player in side["players"]:
                (stats,) = player["statistics"]
                key = (match, side["team"]["id"], player["player"]["id"])
                single_values[key] = (stats["passes"]["total"], int(stats["passes"]["accuracy"]))
    assert single_values == batch_values
    assert (
        len(batch_values)
        == sum(0 <= accuracy <= total for total, accuracy in batch_values.values())
        == 4
    )
    total, accuracy = batch_values[1557505, 65, 362711]
    assert (total, accuracy) == (50, 35)
    assert accuracy not in {round(100 * successes / total) for successes in range(total + 1)}
