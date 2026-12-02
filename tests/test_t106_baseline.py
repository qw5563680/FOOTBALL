"""T106: sparse observed history falls back globally without smoothing or new data."""

from collections import Counter
from datetime import timedelta

import pytest

from test_t94_baseline import CUTOFF, game
from test_t94_baseline import session as session
from zucai.coverage_baseline import BaselineHistory, historical_baseline


def test_five_cup_results_use_global_observed_outcomes(session):
    for index, score in enumerate([(2, 0)] * 2 + [(0, 1)] * 3):
        game(
            session,
            f"jc:cup-{index}",
            score,
            league="德国杯",
            kickoff=(CUTOFF - timedelta(days=index + 3)).isoformat(),
        )
    game(session, "jc:draw", (1, 1), league="别的赛事")
    # A later-imported historical draw must not alter the observed-only denominator.
    game(session, "jc:backfill", (0, 0), league="德国杯", basis="assumed")
    row = historical_baseline(session, CUTOFF).for_league("德国杯")
    assert row["model_version"] == "v2"
    assert row["history_scope"] == "global"
    assert row["history_count"] == 6
    assert row["probabilities"] == {"h": 2 / 6, "d": 1 / 6, "a": 3 / 6}
    assert all(value > 0 for value in row["probabilities"].values())


@pytest.mark.parametrize("count,scope", [(99, "global"), (100, "league")])
def test_local_history_threshold_is_exactly_one_hundred(count, scope):
    local = Counter(h=count - 30, d=20, a=10)
    overall = local + Counter(h=17, d=13, a=9)
    row = BaselineHistory({"杯赛": local}, overall).for_league("杯赛")
    selected = local if scope == "league" else overall
    assert row["history_scope"] == scope
    assert row["history_count"] == selected.total()
    assert row["probabilities"] == {key: selected[key] / selected.total() for key in "hda"}


def test_sufficient_history_rates_are_bitwise_v1_rates_except_version():
    local, overall = Counter(h=61, d=27, a=13), Counter(h=201, d=100, a=99)
    # The old implementation's exact division order, without smoothing.
    old = {
        "model_name": "historical-1x2-baseline",
        "model_version": "v1",
        "probabilities": {key: local[key] / local.total() for key in "hda"},
        "history_scope": "league",
        "history_count": local.total(),
    }
    current = BaselineHistory({"联赛": local}, overall).for_league("联赛")
    assert current == {**old, "model_version": "v2"}
    assert {key: value.hex() for key, value in current["probabilities"].items()} == {
        key: value.hex() for key, value in old["probabilities"].items()
    }
