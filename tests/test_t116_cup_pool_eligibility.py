"""Offline contracts for the additional domestic support required by a cup pool."""

import pandas as pd
import pytest

from zucai.db import get_engine, init_db, session_scope
from zucai.models import Match, Team
from zucai.predict.dixon_coles import DixonColes, InsufficientHistory
from zucai.predict.parameters import (
    PARAMS_PATH,
    model_readiness,
    read_parameters,
    resolve_parameters,
)
from zucai.predict.pooled import configured_targets
from zucai.report.batch import predict_batch

CUTOFF = pd.Timestamp("2026-12-03T12:00:00Z")
WINDOW_START = pd.Timestamp("2025-12-03T12:00:00Z")


def game(number, kickoff, *, league="德乙", **changes):
    return (
        dict(
            match_id=f"jc:t116-synthetic-{number}",
            source="jc",
            league=league,
            counterpart_id=None,
            kickoff_utc=kickoff,
            available_utc=kickoff + pd.Timedelta(hours=2),
            available_source="captured",
            home="甲队",
            away="乙队",
            home_goals=number % 4,
            away_goals=number % 3,
        )
        | changes
    )


def fit_pool(*extra, targets=("德国杯",), name="德国杯"):
    rows = [game(i, CUTOFF - pd.Timedelta(days=i + 11)) for i in range(9)]
    rows[0] = game(0, pd.Timestamp("2026-11-22T23:00:00Z"))
    rows.append(game(9, CUTOFF - pd.Timedelta(days=10), league=targets[0], away="杯赛队"))
    history = pd.DataFrame([*rows, *extra])
    history.attrs.update(
        pool_name=name,
        prediction_leagues=list(targets),
        training_leagues=sorted({"德甲", "德乙", *targets}),
        linked_source_selection=True,
    )
    return DixonColes(pooled=True).fit(history, as_of=CUTOFF)


def target(**changes):
    return (
        dict(
            league="德国杯",
            home="甲队",
            away="乙队",
            source="jc",
            kickoff_utc=CUTOFF + pd.Timedelta(days=1),
        )
        | changes
    )


@pytest.mark.parametrize(
    ("pool", "super_cup", "scope"),
    [
        ("德国杯", "德超杯", ["德甲", "德乙", "德国杯", "德超杯"]),
        ("意大利杯", "意超杯", ["意甲", "意大利杯", "意超杯"]),
    ],
)
def test_production_cup_parameters_route_with_fixed_untuned_decay(pool, super_cup, scope):
    config, _ = read_parameters(PARAMS_PATH)
    routes = configured_targets(config["leagues"])
    assert {
        target: routes.get(target) for target in (pool, super_cup, "欧冠", "欧罗巴", "欧协联")
    } == {
        pool: pool,
        super_cup: pool,
        "欧冠": "欧战",
        "欧罗巴": "欧战",
        "欧协联": "欧战",
    }
    entry = config["leagues"][pool]
    assert entry["leagues"] == [pool, super_cup]
    assert set(entry["training_leagues"]) == set(scope)
    assert entry["sources"] == ["apif", "fd", "jc"]
    assert entry["p2_ready"] is entry["draw_calibration"] is False
    assert "固定 365 天，未调参" in entry["selection_basis"]
    assert resolve_parameters(pool, as_of=CUTOFF, params_file=PARAMS_PATH)["half_life_days"] == 365


def test_both_teams_with_ten_distinct_league_days_can_predict_after_loading(tmp_path):
    model = fit_pool(game(10, WINDOW_START, league="德甲", home="乙队", away="甲队"))
    path = tmp_path / "cup.pkl"
    model.save(path)
    artifact = DixonColes.load(path)
    assert artifact.predict_score_matrix(target()).sum() == pytest.approx(1)
    readiness = model_readiness(artifact, as_of=CUTOFF, params_file=PARAMS_PATH)
    assert readiness["p2_label"] == "P2 实验"
    assert readiness["p2_ready"] is readiness["paper_eligible"] is readiness["bet_allowed"] is False


def test_reused_artifact_expires_by_prediction_cutoff_and_keeps_the_latest_game_that_day():
    model = fit_pool(game(10, WINDOW_START), game(11, WINDOW_START + pd.Timedelta(hours=5)))
    grid, _ = model.predict_with_metadata(target(), as_of=CUTOFF + pd.Timedelta(hours=5))
    assert grid.sum() == pytest.approx(1)
    with pytest.raises(InsufficientHistory, match="不足 10 场"):
        model.predict_with_metadata(target(), as_of=CUTOFF + pd.Timedelta(hours=5, seconds=1))


def test_score_matrix_uses_the_supplied_prediction_cutoff():
    model = fit_pool(game(10, WINDOW_START))
    with pytest.raises(InsufficientHistory, match="不足 10 场"):
        model.predict_score_matrix(target(), as_of=CUTOFF + pd.Timedelta(seconds=1))


def test_report_batch_uses_its_cutoff_for_a_reused_pool_artifact(tmp_path):
    artifact = tmp_path / "pool.pkl"
    fit_pool(game(10, WINDOW_START)).save(artifact)
    engine = get_engine(tmp_path / "fixture.db")
    init_db(engine)
    future = target()
    cutoff = CUTOFF + pd.Timedelta(seconds=1)
    try:
        with session_scope(engine) as session:
            home, away = Team(name=future["home"]), Team(name=future["away"])
            session.add_all((home, away))
            session.flush()
            session.add(
                Match(
                    match_id="jc:t116-reused-artifact",
                    source="jc",
                    league=future["league"],
                    kickoff_utc=future["kickoff_utc"],
                    status="scheduled",
                    home_team_id=home.id,
                    away_team_id=away.id,
                )
            )
            session.flush()
            batch = predict_batch(
                session,
                model_files=[artifact],
                match_ids=["jc:t116-reused-artifact"],
                as_of=cutoff,
                generated=cutoff,
                params_file=PARAMS_PATH,
                persist=False,
            )
    finally:
        engine.dispose()
    prediction = batch["predictions"][0]
    assert prediction["status"] == "excluded"
    assert prediction["reason"] == "甲队、乙队近一年的联赛比赛不足 10 场"


def test_pre_rule_cup_artifact_must_be_refitted_to_verify_league_days(tmp_path):
    model = fit_pool(game(10, WINDOW_START))
    model.__dict__.pop("recent_league_days")
    path = tmp_path / "pre-rule-pool.pkl"
    model.save(path)
    with pytest.raises(InsufficientHistory, match="缺少近一年联赛记录，须重新训练"):
        DixonColes.load(path).predict_score_matrix(target())


@pytest.mark.parametrize("changes", [{}, {"home": "乙队", "away": "甲队"}])
def test_either_team_with_only_nine_league_days_is_named(changes):
    model = fit_pool(game(10, WINDOW_START, league="德甲", away="杯赛队"))
    with pytest.raises(InsufficientHistory, match="^乙队近一年的联赛比赛不足 10 场$"):
        model.predict_score_matrix(target(**changes))


def test_cup_only_team_is_thin_and_unseen_team_keeps_existing_reason():
    model = fit_pool(game(10, WINDOW_START))
    with pytest.raises(InsufficientHistory, match="^杯赛队近一年的联赛比赛不足 10 场$"):
        model.predict_score_matrix(target(away="杯赛队"))
    with pytest.raises(
        InsufficientHistory, match="^德国杯 缺少球队已核实的对阵连接：杯赛队 / 未见队$"
    ):
        model.predict_score_matrix(target(home="杯赛队", away="未见队"))


@pytest.mark.parametrize(
    ("day", "league", "changes"),
    [
        (pd.Timestamp("2025-12-03T11:59:59Z"), "德乙", {}),
        (pd.Timestamp("2026-11-22T22:00:00Z"), "德甲", {}),
        (CUTOFF - pd.Timedelta(days=8), "德国杯", {}),
        (CUTOFF - pd.Timedelta(days=8), "样本杯", {}),
        (CUTOFF - pd.Timedelta(hours=3), "德乙", {"available_utc": CUTOFF}),
        (CUTOFF + pd.Timedelta(hours=1), "德乙", {}),
        (
            CUTOFF - pd.Timedelta(days=8),
            "德甲",
            {"source": "apif", "match_id": "apif:t116-unverified"},
        ),
        (
            pd.Timestamp("2026-11-23T01:00:00Z"),
            "德乙",
            {
                "source": "apif",
                "match_id": "apif:t116-linked",
                "counterpart_id": "jc:t116-synthetic-0",
                "home_goals": 0,
                "away_goals": 0,
            },
        ),
    ],
)
def test_rows_outside_selected_recent_non_target_days_do_not_count(day, league, changes):
    model = fit_pool(game(10, day, league=league, **changes), targets=("德国杯", "样本杯"))
    with pytest.raises(InsufficientHistory, match="^甲队、乙队近一年的联赛比赛不足 10 场$"):
        model.predict_score_matrix(target())


def test_european_pool_still_predicts_with_both_teams_below_ten_league_days():
    model = fit_pool(targets=("欧冠", "欧罗巴", "欧协联"), name="欧战")
    assert model.predict_score_matrix(target(league="欧冠")).sum() == pytest.approx(1)
