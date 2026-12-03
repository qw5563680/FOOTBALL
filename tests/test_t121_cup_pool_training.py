"""Exercise cutoff-visible league support and connected cup training via the fitter."""

import json

import pandas as pd
import pytest

from zucai.predict.dixon_coles import DixonColes, InsufficientHistory

CUTOFF = pd.Timestamp("2026-12-03T12:00:00Z")
CUP = "韩国杯"
LEAGUE = "韩职"


def match(number, home, away, *, league=LEAGUE, **changes):
    kickoff = CUTOFF - pd.Timedelta(days=number + 1)
    return {
        "match_id": f"jc:t121-training-{number}",
        "source": "jc",
        "league": league,
        "home": home,
        "away": away,
        "kickoff_utc": kickoff,
        "available_utc": kickoff + pd.Timedelta(hours=2),
        "available_source": "captured",
        "home_goals": number % 3,
        "away_goals": number % 2,
        **changes,
    }


def fixtures(start, count, teams):
    return [
        match(start + i, teams[i % len(teams)], teams[(i + 1) % len(teams)]) for i in range(count)
    ]


def fit(rows):
    history = pd.DataFrame(rows)
    history.attrs.update(pool_name=CUP, prediction_leagues=[CUP], training_leagues=[CUP, LEAGUE])
    return DixonColes(pooled=True).fit(history, as_of=CUTOFF)


def upcoming(home, away):
    return {
        "source": "jc",
        "league": CUP,
        "home": home,
        "away": away,
        "kickoff_utc": CUTOFF + pd.Timedelta(days=1),
    }


def test_cup_rows_require_both_teams_in_cutoff_visible_league_results(tmp_path):
    model = fit(
        [
            *fixtures(0, 10, ("甲队", "乙队")),
            match(10, "甲队", "乙队", league=CUP),
            match(11, "甲队", "迟见队", league=CUP),
            match(12, "业余甲队", "业余乙队", league=CUP),
            match(13, "迟见队", "甲队", available_utc=CUTOFF),
            match(
                14,
                "迟见队",
                "甲队",
                kickoff_utc=CUTOFF + pd.Timedelta(days=2),
                available_utc=CUTOFF + pd.Timedelta(days=2, hours=2),
            ),
        ]
    )

    assert model.training_leagues == {LEAGUE: 10, CUP: 1}
    assert model.league_rows_before_component == {LEAGUE: 10}
    assert model.cup_training_selection == {
        "skipped_cup_rows": 2,
        "excluded_teams": [],
        "excluded_match_rows": 0,
    }
    artifact = tmp_path / "cup.pkl"
    model.save(artifact)
    restored = DixonColes.load(artifact)
    assert restored.cup_training_selection == model.cup_training_selection
    assert restored.predict_score_matrix(upcoming("甲队", "乙队")).sum() == pytest.approx(1)
    with pytest.raises(InsufficientHistory, match="^迟见队近一年的联赛比赛不足 10 场$"):
        restored.predict_score_matrix(upcoming("迟见队", "甲队"))
    with pytest.raises(InsufficientHistory, match="缺少球队已核实的对阵连接"):
        restored.predict_score_matrix(upcoming("未知队", "甲队"))


def test_largest_component_counts_matches_before_teams():
    model = fit(
        [
            *fixtures(0, 11, ("A", "B")),
            *fixtures(12, 10, ("C", "D", "E")),
            match(22, "C", "D", league=CUP),
            match(23, "A", "B", league=CUP),
        ]
    )
    assert model.teams == {"A", "B"}
    assert model.training_leagues == {LEAGUE: 11, CUP: 1}
    assert model.league_rows_before_component == {LEAGUE: 21}
    assert model.cup_training_selection == {
        "skipped_cup_rows": 0,
        "excluded_teams": ["C", "D", "E"],
        "excluded_match_rows": 11,
    }
    assert model.predict_score_matrix(upcoming("A", "B")).sum() == pytest.approx(1)
    with pytest.raises(InsufficientHistory, match="^C与本池其他球队没有交手记录"):
        model.predict_score_matrix(upcoming("C", "A"))


def test_equal_match_counts_prefer_the_component_with_more_teams():
    model = fit([*fixtures(0, 10, ("A", "B")), *fixtures(10, 10, ("C", "D", "E"))])
    assert model.teams == {"C", "D", "E"}


def test_equal_matches_and_teams_use_team_names_regardless_of_row_order():
    rows = [
        *fixtures(0, 10, ("A", "D")),
        *fixtures(10, 10, ("B", "C")),
        match(20, "A", "D", league=CUP),
        match(21, "B", "C", league=CUP),
    ]
    assert fit(rows).teams == fit(rows[::-1]).teams == {"A", "D"}


def test_single_component_preserves_unfiltered_fit_and_score_probability_bytes():
    rows = [*fixtures(0, 12, ("A", "B")), match(12, "A", "B", league=CUP)]
    model = fit(rows)
    # The European path exercises the same multi-league solver without cup selection.
    reference = DixonColes(pooled=True).fit(pd.DataFrame(rows), as_of=CUTOFF)
    assert json.dumps(model.engine.get_params()) == json.dumps(reference.engine.get_params())
    fixture = upcoming("A", "B")
    assert (
        model.predict_score_matrix(fixture).tobytes()
        == reference.predict_score_matrix(fixture).tobytes()
    )


def test_pool_fails_if_selected_component_cannot_be_fitted():
    rows = [*fixtures(0, 6, ("A", "B", "C", "D")), *fixtures(6, 5, ("E", "F"))]
    with pytest.raises(InsufficientHistory, match="截点前可用赛果不足以拟合球队参数"):
        fit(rows)
