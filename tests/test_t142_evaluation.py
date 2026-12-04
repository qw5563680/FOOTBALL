"""Offline checks of comparisons and held-out T142 decision rules."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from math import log

import pytest

from zucai.db import get_engine, init_db, session_scope
from zucai.models import Match, Odds, Result, Team
from zucai.predict.derive import crs, had, hafu, ttg


@pytest.fixture
def session(tmp_path):
    engine = get_engine(tmp_path / "comp.db")
    init_db(engine)
    with session_scope(engine) as session:
        session.add_all([Team(id=1, name="主队"), Team(id=2, name="客队")])
        session.flush()
        yield session
    engine.dispose()


def _game(session, match_id, kickoff, *, result=None, half=(None, None), league="英超"):
    session.add(
        Match(
            match_id=match_id,
            source=match_id.split(":")[0],
            league=league,
            kickoff_utc=kickoff,
            home_team_id=1,
            away_team_id=2,
            status="finished" if result else "scheduled",
        )
    )
    session.flush()
    if result is not None:
        home, away, available = result
        session.add(
            Result(
                match_id=match_id,
                home_goals=home,
                away_goals=away,
                available_utc=available,
                available_source="assumed",
                ht_home_goals=half[0],
                ht_away_goals=half[1],
            )
        )
        session.flush()


def _pools(grid):
    return {"had": had(grid), "crs": crs(grid), "ttg": ttg(grid), "hafu": hafu(grid)}


def test_blind_uses_verified_fd_window_and_cutoff(session):
    from zucai.predict.goal_pricing.evaluation import Comparisons

    at = datetime(2026, 10, 5, tzinfo=UTC)
    lower = at.replace(year=2023)
    gap = timedelta(hours=3)
    _game(session, "fd:E0:lower", lower, result=(2, 1, lower + gap), half=(1, 0))
    _game(session, "fd:E0:early", lower - timedelta(seconds=1), result=(1, 1, lower + gap))
    _game(session, "fd:E0:equal", at - gap, result=(0, 0, at))
    _game(session, "fd:E0:late", at - gap, result=(1, 0, at + timedelta(seconds=1)))
    _game(session, "fd:wrong:league", at - gap, result=(2, 1, at))
    _game(session, "jc:wrong_source", at - gap, result=(0, 0, at))
    blind = Comparisons(session).blind(at)
    assert blind["had"] == pytest.approx({"h": 2 / 5, "d": 2 / 5, "a": 1 / 5})
    assert blind["crs"]["2:1"] == pytest.approx(2 / 33)
    assert blind["crs"]["0:0"] == pytest.approx(2 / 33)
    assert blind["ttg"]["3"] == pytest.approx(2 / 10)
    assert blind["hafu"]["hh"] == pytest.approx(2 / 10)
    for probabilities in blind.values():
        assert sum(probabilities.values()) == pytest.approx(1.0)


def test_market_reuses_only_the_latest_complete_pregame_jc_snapshot(session):
    from zucai.predict.goal_pricing.evaluation import Comparisons

    at = datetime(2026, 10, 5, tzinfo=UTC)
    _game(session, "apif:fixture", at)
    _game(session, "jc:fixture", at)
    _game(session, "fd:E0:fixture", at)
    earlier = at - timedelta(hours=1)
    later = at - timedelta(minutes=5)

    outcomes = _pools([[1.0]])
    archived_score = {
        "胜其他": ("5+", 2.0),
        "平其他": ("draw_other", 4.0),
        "负其他": ("away_other", 8.0),
    }
    archive_prices = {
        pool: {
            choice: archived_score.get(choice, (choice, 16.0)) if pool == "crs" else (choice, 2.0)
            for choice in choices
        }
        for pool, choices in outcomes.items()
    }
    session.add_all(
        Odds(
            match_id="jc:fixture",
            pool=pool,
            selection=selection,
            line=0,
            price=price,
            snapshot_utc=earlier,
        )
        for pool, choices in archive_prices.items()
        for selection, price in choices.values()
    )
    for match_id, stamp, selections, prices in (
        ("jc:fixture", at - timedelta(minutes=30), "hda", (2.0, 3.0, 6.0)),
        ("jc:fixture", later, "h", (1.1,)),
        ("jc:fixture", at, "hda", (1.1, 7.0, 9.0)),
        ("fd:E0:fixture", later, "hda", (1.1, 7.0, 9.0)),
    ):
        session.add_all(
            Odds(
                match_id=match_id,
                pool="had",
                line=0,
                selection=selection,
                price=price,
                snapshot_utc=stamp,
            )
            for selection, price in zip(selections, prices, strict=True)
        )
    session.flush()
    fixtures = [
        dict(
            match_id="apif:fixture",
            kickoff_utc=at,
            member_ids=("apif:fixture", "jc:fixture", "fd:E0:fixture"),
        ),
    ]
    baseline = {
        pool: pytest.approx(dict.fromkeys(choices, 1 / len(choices)))
        for pool, choices in outcomes.items()
    }
    baseline["had"] = pytest.approx({"h": 1 / 2, "d": 1 / 3, "a": 1 / 6})
    total = sum(1 / price for _, price in archive_prices["crs"].values())
    baseline["crs"] = pytest.approx(
        {choice: 1 / price / total for choice, (_, price) in archive_prices["crs"].items()}
    )
    assert Comparisons(session).markets(fixtures) == {"apif:fixture": baseline}


def _prediction(week, score, *, stat_tier="xg"):
    at = datetime(2026, 10, 5, tzinfo=UTC) + timedelta(weeks=week)
    goals = dict(home_goals=score, away_goals=score, ht_home_goals=0, ht_away_goals=0)
    grid = [[0.0] * 10 for _ in range(10)]
    grid[score][score] = 1.0
    model = _pools(grid)
    uniform = {pool: dict.fromkeys(values, 1 / len(values)) for pool, values in model.items()}
    return dict(
        match_id=f"jc:{week}-{score}",
        league="英超",
        kickoff_utc=at.isoformat(),
        cutoff_utc=(at - timedelta(days=1)).isoformat(),
        stat_tier=stat_tier,
        actual=goals,
        score_matrix=grid,
        expected_home_goals=score,
        expected_away_goals=score,
        probabilities=dict(
            model=model,
            team=uniform,
            shots=uniform,
            blind=uniform,
            market=uniform,
            score_only=uniform,
        ),
    )


def test_paired_comparisons_calibration_coverage_and_market_exclusion():
    from zucai.predict.goal_pricing.evaluation import evaluate

    rows = [
        _prediction(week, score, stat_tier="none" if score == 0 else "xg")
        for week in range(3)
        for score in range(3)
    ]
    leakage = dict(checked=200, identical=True, used_after_cutoff=0)
    report = evaluate(rows, leakage=leakage)
    assert report == evaluate(reversed(rows), leakage=leakage)
    assert report["passed"]
    assert report["markets"]["crs"]["models"]["model"]["top_accuracy"] == 1
    paired = report["markets"]["ttg"]["paired"]["shots"]
    assert paired["n"] == 9 and paired["blocks"] == 3
    assert paired["interval"][1] < 0
    assert [x["n"] for x in report["calibration"]["goal_tertiles"]] == [3, 3, 3]
    assert report["league_statistics_coverage"]["英超"] == dict(n=9, with_statistics=6, share=2 / 3)

    changed = deepcopy(rows)
    changed[0]["probabilities"]["market"] = changed[0]["probabilities"]["model"]
    market_report = evaluate(changed, leakage=leakage)
    assert market_report["gates"] == report["gates"]
    assert (
        market_report["markets"]["ttg"]["paired"]["market"]
        != report["markets"]["ttg"]["paired"]["market"]
    )
    changed[0]["probabilities"]["blind"].pop("ttg")
    assert not evaluate(changed, leakage=leakage)["gates"]["blind"]["passed"]
    assert not evaluate(rows, leakage=dict(leakage, checked=199))["passed"]


def test_zero_or_unpaired_markets_and_regulation_score_bucket():
    from zucai.predict.goal_pricing.evaluation import actual_buckets, evaluate

    assert actual_buckets(dict(home_goals=6, away_goals=5)) == {
        "had": "h",
        "crs": "胜其他",
        "ttg": "7+",
    }
    assert actual_buckets(dict(home_goals=1, away_goals=1, ht_home_goals=2, ht_away_goals=0)) == {
        "had": "d",
        "crs": "1:1",
        "ttg": "2",
    }
    report = evaluate([_prediction(0, 2)], leakage={})
    assert not report["passed"]
    assert report["markets"]["had"]["paired"]["team"]["interval"] is None
    assert not evaluate([], leakage={})["passed"]


def test_bootstrap_uses_match_counts_in_each_utc_week_block():
    from zucai.predict.goal_pricing.evaluation import evaluate

    rows = [_prediction(0, score) for score in range(3)]
    for row in rows:
        row["kickoff_utc"] = "2026-10-12T07:30:00+08:00"  # Still Sunday in UTC.
    later = _prediction(1, 1)
    later["kickoff_utc"] = "2026-10-12T08:30:00+08:00"
    perfect_team = {**later["probabilities"]["team"], "had": {"h": 0, "d": 1, "a": 0}}
    later["probabilities"]["team"] = perfect_team
    paired = evaluate([*rows, later], leakage={})["markets"]["had"]["paired"]["team"]
    assert paired["n"] == 4 and paired["blocks"] == 2
    assert paired["difference"] == pytest.approx(-3 * log(3) / 4)
    assert paired["interval"] == pytest.approx([-log(3), 0])
