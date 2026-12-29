"""The provider's player shots leave out blocked ones; its team total does not."""

from collections import Counter, defaultdict
from types import SimpleNamespace

import pytest

from zucai.predict.goal_pricing.health_inputs import _player_comparison
from zucai.predict.goal_pricing.health_report import _label
from zucai.predict.goal_pricing.t164_players import FULL_PLAYER_FEATURES


def _squad(size=11, minutes=90.0, **totals):
    """The first player took every shot and pass; the rate is per 90 minutes."""
    first = dict.fromkeys(FULL_PLAYER_FEATURES, 0.0)
    first.update({name: value * 90 / minutes for name, value in totals.items()})
    rows = [first] + [dict.fromkeys(FULL_PLAYER_FEATURES, 0.0)] * (size - 1)
    return [
        SimpleNamespace(minutes=minutes, per90=[row[name] for name in FULL_PLAYER_FEATURES])
        for row in rows
    ]


def _compare(squad, **stats):
    result = defaultdict(Counter)
    _player_comparison(squad, stats, result)
    return {key: dict(value) for key, value in result.items()}


@pytest.mark.parametrize("minutes", [90.0, 45.0])
def test_player_shots_are_compared_without_the_blocked_ones(minutes):
    squad = _squad(minutes=minutes, shots=9.0, shots_on_target=4.0)
    same = _compare(squad, shots=13.0, shots_blocked=4.0, shots_on_target=4.0)
    assert same == {"unblocked_shots": {"checked": 1}, "shots_on_target": {"checked": 1}}
    wrong = _compare(squad, shots=14.0, shots_blocked=4.0, shots_on_target=5.0)
    assert wrong == {
        "unblocked_shots": {"checked": 1, "different": 1},
        "shots_on_target": {"checked": 1, "different": 1},
    }


@pytest.mark.parametrize(
    "stats", [dict(shots=13.0), dict(shots=13.0, shots_blocked=None), dict(shots_blocked=4.0), {}]
)
def test_shots_are_not_compared_when_one_part_is_missing(stats):
    assert _compare(_squad(shots=9.0), **stats) == {}


def test_a_short_squad_is_not_compared():
    assert _compare(_squad(size=10, shots=9.0), shots=13.0, shots_blocked=4.0) == {}


def test_the_report_says_which_shots_are_meant():
    assert _label("unblocked_shots") == "射门（不算被封堵的）"
