"""T129 offline national-team training and daily rollout regressions."""

import csv
import json
from datetime import timedelta

import numpy as np
import pytest

from test_cloud_predict import NOW as BASE_CLOCK
from test_cloud_predict import ROOT
from test_digest_review_regressions import install
from zucai.cloud_feeds import export_feeds
from zucai.db import get_engine, init_db, session_scope
from zucai.forecast_coverage import read_coverage
from zucai.models import Match, Result, Team
from zucai.predict.command import load_corpus, train
from zucai.predict.dixon_coles import DixonColes, InsufficientHistory
from zucai.predict.parameters import PARAMS_PATH, model_readiness
from zucai.report.render import load_batch

NATIONS = "欧国联"
NOW = BASE_CLOCK + timedelta(days=14)
SALE_DAY = "2026-11-17"


@pytest.fixture
def national_database(tmp_path):
    database = tmp_path / "national.db"
    engine = get_engine(database)
    init_db(engine)
    try:
        with session_scope(engine) as session:
            leagues = [NATIONS, "世界杯", "国际友谊赛"]
            teams = {}
            for number, name in enumerate("甲乙丙丁", 10001):
                teams[name] = Team(
                    name=name, aliases=[f"apif:{league}:team:{number}" for league in leagues]
                )
            teams["俱乐部"] = Team(
                name="俱乐部",
                aliases=[
                    f"apif:{league}:team:41000" for league in ("国际友谊赛", "世界杯", "英超")
                ],
            )
            teams["青年队"] = Team(name="apif:team:42000")
            teams["无成年记录"] = Team(name="apif:team:43000")
            session.add_all(teams.values())
            session.flush()

            def add(match_id, league, home, away, kickoff, goals=None, *, available=None):
                session.add(
                    Match(
                        match_id=match_id,
                        source=match_id.split(":", 1)[0],
                        league=league,
                        home_team_id=teams[home].id,
                        away_team_id=teams[away].id,
                        kickoff_utc=kickoff,
                        status="finished" if goals is not None else "scheduled",
                        jc_num="周二00" + match_id[-1] if match_id.startswith("jc:") else None,
                    )
                )
                if goals is not None:
                    session.flush()
                    session.add(
                        Result(
                            match_id=match_id,
                            home_goals=goals[0],
                            away_goals=goals[1],
                            ht_home_goals=(goals[0] + (league != NATIONS)) // 2,
                            ht_away_goals=goals[1] // 2,
                            available_utc=available or kickoff + timedelta(hours=2),
                            available_source="captured",
                        )
                    )

            with (ROOT / "data/fixtures/t21/model-history.csv").open() as stream:
                scores = list(csv.DictReader(line for line in stream if not line.startswith("#")))
            pairs = [(home, away) for home in "甲乙丙丁" for away in "甲乙丙丁" if home != away] * 3
            for league_index, league in enumerate([*leagues, "英超"]):
                for i, (home, away) in enumerate(pairs):
                    row = scores[(i + league_index * len(pairs)) % len(scores)]
                    add(
                        f"{'fd' if league == '英超' else 'apif'}:{league_index}-{i}",
                        league,
                        home,
                        away,
                        NOW - timedelta(days=100 + i + league_index * 20),
                        (int(row["home_goals"]), int(row["away_goals"])),
                    )
            for i, (league, home) in enumerate(
                [
                    ("英超", "俱乐部"),
                    ("世界杯", "俱乐部"),
                    ("国际友谊赛", "俱乐部"),
                    ("欧锦赛21", "青年队"),
                    ("国际友谊赛", "青年队"),
                    ("国际友谊赛", "无成年记录"),
                ]
            ):
                add(f"apif:excluded-{i}", league, home, "甲", NOW - timedelta(days=20 - i), (1, 2))
            add(
                "apif:unavailable",
                "世界杯",
                "无成年记录",
                "甲",
                NOW - timedelta(days=1),
                (7, 1),
                available=NOW + timedelta(days=1),
            )
            add("jc:1", NATIONS, "甲", "乙", NOW + timedelta(hours=4))
            add("jc:2", NATIONS, "无成年记录", "甲", NOW + timedelta(hours=6))
            add("jc:3", "英超", "甲", "乙", NOW + timedelta(hours=8))
    finally:
        engine.dispose()
    return database


def test_national_fitter_excludes_club_and_youth_matches_by_own_evidence_clock(
    national_database, tmp_path
):
    path = tmp_path / "national.pkl"
    record = train(
        db=national_database,
        league=NATIONS,
        since=NOW - timedelta(days=2),
        as_of=NOW,
        output=path,
    )
    assert record["training_leagues"] == {"世界杯": 36, "国际友谊赛": 36, NATIONS: 36}
    assert record["national_training_selection"]["excluded_match_rows"] == 4
    assert record["half_life_days"] == 730 and record["fitting_method"].startswith("pooled_dc_")
    assert record["half_share_training"]["share"] > 0
    model = DixonColes.load(path)
    assert model.league == NATIONS and model.prediction_leagues == [NATIONS]
    assert model.teams == set("甲乙丙丁")
    readiness = model_readiness(model, as_of=NOW)
    assert readiness["p2_label"] == "P2 实验" and readiness["paper_eligible"] is False

    fixture = dict(
        home="甲", away="乙", league=NATIONS, source="jc", kickoff_utc=NOW + timedelta(hours=4)
    )
    grid = model.predict_score_matrix(fixture)
    assert grid.sum() == pytest.approx(1)
    np.testing.assert_array_equal(grid, model.predict_score_matrix({**fixture, "odds": [3, 2, 1]}))
    with pytest.raises(InsufficientHistory, match="缺少球队历史"):
        model.predict_score_matrix({**fixture, "home": "apif:team:43000"})
    with pytest.raises(ValueError, match="赛事"):
        model.predict_score_matrix({**fixture, "league": "世界杯"})

    future, _, _, _ = load_corpus(db=national_database, league=NATIONS, as_of=NOW)
    later = DixonColes(730, pooled=True, unknown_team_prior=False).fit(
        future, as_of=NOW + timedelta(days=2)
    )
    assert "apif:team:43000" in later.teams
    assert later.training_leagues["国际友谊赛"] == 37


def test_daily_replaces_national_model_and_preserves_other_prediction_and_frozen_bytes(
    national_database, tmp_path, monkeypatch
):
    from zucai import cloud_predict
    from zucai.predict import parameters as model_parameters

    archive = tmp_path / "archive"
    export_feeds(national_database, archive, NOW.date(), "national-fixture")
    install(
        archive,
        [
            {
                "match_id": f"jc:{number}",
                "league": league,
                "kickoff_utc": (NOW + timedelta(hours=2 + 2 * number)).isoformat(),
                "home": home,
                "away": away,
                "jc_num": f"周二{number:03d}",
                "business_date": SALE_DAY,
                "captured_utc": (NOW - timedelta(hours=1)).isoformat(),
            }
            for number, (home, away, league) in enumerate(
                [("甲", "乙", NATIONS), ("apif:team:43000", "甲", NATIONS), ("甲", "乙", "英超")], 1
            )
        ],
    )
    committed = json.loads(PARAMS_PATH.read_bytes())
    parameters = tmp_path / "params.json"
    committed["leagues"] = {key: committed["leagues"][key] for key in (NATIONS, "英超")}
    parameters.write_text(json.dumps(committed))
    monkeypatch.setattr(cloud_predict, "_now", lambda: NOW)
    before = cloud_predict.run(archive, parameters, "previous", sporttery_status="success")
    assert before["leagues"][NATIONS]["status"] == "trained"
    old_forecast = before["forecasts"][SALE_DAY]["path"]
    old_rows = load_batch(archive / old_forecast / "forecast.json")["predictions"]
    old_domestic = next(row for row in old_rows if row["match_id"] == "jc:3")
    before_paths = {
        path: path.read_bytes()
        for directory in ("models/previous", old_forecast)
        for path in (archive / directory).rglob("*")
        if path.is_file()
    }

    # The same file now stands in for the repository's production parameters.
    monkeypatch.setattr(model_parameters, "PARAMS_PATH", parameters)
    after = cloud_predict.run(archive, parameters, "national", sporttery_status="success")
    assert after["leagues"][NATIONS]["status"] == "trained"
    assert (
        after["leagues"][NATIONS]["model_definition_id"]
        != before["leagues"][NATIONS]["model_definition_id"]
    )
    assert all(path.read_bytes() == raw for path, raw in before_paths.items())
    assert before["leagues"]["英超"]["sha256"] == after["leagues"]["英超"]["sha256"]
    assert before["leagues"]["英超"]["training_rows"] == after["leagues"]["英超"]["training_rows"]
    assert before["leagues"]["英超"]["half_share"] == after["leagues"]["英超"]["half_share"]
    batch = after["forecasts"][SALE_DAY]
    document = load_batch(archive / batch["path"] / "forecast.json")
    rows = {row["match_id"]: row for row in document["predictions"]}
    assert rows["jc:3"] == old_domestic
    assert rows["jc:1"]["status"] == "predicted" and rows["jc:1"]["p2_label"] == "P2 实验"
    assert rows["jc:1"]["paper_eligible"] is False
    assert rows["jc:2"]["status"] == "excluded" and "缺少球队历史" in rows["jc:2"]["reason"]
    coverage = read_coverage(archive, after)
    row = next(row for row in coverage["jc"][SALE_DAY] if row["match_id"] == "jc:2")
    assert row["baseline"]["model_name"] == "historical-1x2-baseline"


def test_national_forward_count_matches_model_definition_without_inheriting_old_results(
    tmp_path, monkeypatch
):
    from zucai.scoreboard import command as scoreboard
    from zucai.scoreboard import evidence
    from zucai.scoreboard.score import _loss, record_key

    newer = "b" * 64
    older = "a" * 64
    original = NOW - timedelta(days=3)
    kickoff = NOW - timedelta(days=2)
    available = NOW - timedelta(days=1)
    probability = {"h": 0.5, "d": 0.2, "a": 0.3}

    def row(match_id, definition, national):
        return {
            "league": NATIONS,
            "match_id": match_id,
            "model_definition_id": definition,
            "model_name": "dixon-coles",
            "model_version": match_id,
            "batch_id": match_id,
            "status": "predicted",
            "mode": "prematch",
            "as_of_utc": original.isoformat(),
            "generated_utc": original.isoformat(),
            "kickoff_utc": kickoff.isoformat(),
            "published_utc": original.isoformat(),
            "metadata": {"national_team_training": "senior_men_apif_v1"} if national else {},
            "model_probabilities": probability,
        }

    forecasts = [row("earlier", older, False), row("national", newer, True)]
    scored = [
        {
            **prediction,
            "record_id": record_key(prediction["match_id"], prediction["batch_id"]),
            "p2_label": "P2 实验",
            "available_utc": available.isoformat(),
            "actual": "h",
            "model": _loss(probability, "h"),
            "uniform": _loss(dict.fromkeys(probability, 1 / 3), "h"),
            "market": None,
        }
        for prediction in forecasts
    ]
    summary = {"as_of_utc": NOW.isoformat(), "generated_utc": NOW.isoformat()}
    (tmp_path / "scoreboard").mkdir()
    (tmp_path / "scoreboard/summary.json").write_text(json.dumps(summary))
    monkeypatch.setattr(scoreboard, "read_state", lambda _: (scored, None, summary, None))
    monkeypatch.setattr(evidence, "load_forecasts", lambda *_: forecasts)
    future = row("next", newer, True)
    future["as_of_utc"] = NOW.isoformat()
    batch = {
        "mode": "prematch",
        "as_of_utc": NOW.isoformat(),
        "predictions": [future],
    }

    evidence.annotate_batch(batch, evidence.read_evidence(tmp_path, NOW))
    assert future["prospective_n"] == 1

    # First forecast of any future national definition starts at zero.
    future["model_definition_id"] = "f" * 64
    evidence.annotate_batch(batch, evidence.read_evidence(tmp_path, NOW))
    assert future["prospective_n"] == 0
