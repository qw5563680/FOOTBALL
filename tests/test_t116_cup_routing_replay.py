"""Replay the daily training, freeze, coverage, and digest on synthetic fixture data."""

import csv
import json
import shutil
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from itertools import islice
from pathlib import Path

import pytest

from forecast_publication_support import confirm_fixture
from test_digest_review_regressions import install
from zucai import cloud_predict
from zucai.cloud_feeds import export_feeds
from zucai.coverage_baseline import MODEL_NAME
from zucai.daily_digest import generate
from zucai.db import get_engine, init_db, session_scope
from zucai.forecast_coverage import read_coverage
from zucai.models import Match, Result, Team
from zucai.report.render import load_batch

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 2, 0, 0, tzinfo=UTC)
DAY = NOW.date().isoformat()
CUPS = {
    "德国杯": ("德甲A", "德乙A", "德杯薄队"),
    "意大利杯": ("意甲A", "意甲B", "意杯薄队"),
}
ADDED_POOL_FIXTURES = {
    "英格兰杯赛": ("英联赛杯", "英超A", "英冠A"),
    "西班牙杯赛": ("西国王杯", "西甲A", "西甲B"),
    "日联赛杯": ("日联赛杯", "日职A", "日职B"),
    "韩国杯": ("韩国杯", "韩职A", "韩职B"),
    "亚冠精英": ("亚冠精英", "日职A", "韩职A"),
}


def _seed_archive(tmp, leagues):
    """Reuse the T16 schedule and score sample with synthetic teams in each league."""
    with (ROOT / "data/fixtures/t16/train_history.csv").open() as stream:
        history = list(islice(csv.DictReader(stream), 28))
    database = tmp / "seed.db"
    engine = get_engine(database)
    init_db(engine)
    catalog = []
    domestic = [league for league in leagues if league != "欧战"]
    with session_scope(engine) as session:
        teams = {
            name: Team(name=name)
            for name in [
                *(league + side for league in domestic for side in "ABCD"),
                *(thin for _, _, thin in CUPS.values()),
                "德杯陌生队",
            ]
        }
        session.add_all(teams.values())
        session.flush()

        def finished(league, home, away, index, *, cup=False):
            match_id = f"jc:t116-history-{league}-{index}"
            kickoff = NOW - timedelta(days=150 - index)
            home_goals = int(history[index]["home_goals"])
            away_goals = int(history[index]["away_goals"])
            session.add(
                Match(
                    match_id=match_id,
                    source="jc",
                    league=league,
                    kickoff_utc=kickoff,
                    home_team_id=teams[home].id,
                    away_team_id=teams[away].id,
                    status="finished",
                )
            )
            session.flush()
            session.add(
                Result(
                    match_id=match_id,
                    home_goals=home_goals,
                    away_goals=away_goals,
                    ht_home_goals=home_goals if cup else home_goals // 2,
                    ht_away_goals=away_goals if cup else away_goals // 2,
                    available_utc=kickoff + timedelta(hours=2),
                    available_source="captured",
                )
            )

        def upcoming(league, home, away):
            number = len(catalog) + 1
            match_id = f"jc:t116-upcoming-{number}"
            jc_num = f"周三{number:03d}"
            kickoff = NOW + timedelta(hours=10, minutes=number)
            session.add(
                Match(
                    match_id=match_id,
                    source="jc",
                    league=league,
                    kickoff_utc=kickoff,
                    home_team_id=teams[home].id,
                    away_team_id=teams[away].id,
                    jc_num=jc_num,
                )
            )
            catalog.append(
                dict(
                    match_id=match_id,
                    home=home,
                    away=away,
                    league=league,
                    jc_num=jc_num,
                    kickoff_utc=kickoff.isoformat(),
                    captured_utc=NOW.isoformat(),
                    business_date=DAY,
                )
            )

        for league in domestic:
            # Four clubs each get 14 of the 28 finished matches.
            for index, row in enumerate(history):
                finished(league, league + row["home"], league + row["away"], index)
            upcoming(league, league + "A", league + "B")

        european = leagues["欧战"]
        for index, league in enumerate(
            (name for name in european["training_leagues"] if name in domestic),
        ):
            if league != "德甲":
                cup = european["leagues"][index % 3]
                finished(cup, "德甲A", league + "A", index)
        upcoming("欧冠", "德甲A", "西甲A")

        for league, (home, away, thin) in CUPS.items():
            # One cup row joins league clubs. The cup-only club remains visible for diagnosis.
            finished(league, home, away, 0, cup=True)
            finished(league, thin, home, 1, cup=True)
            upcoming(league, home, away)
            upcoming(league, home, thin)
        for league, home, away in ADDED_POOL_FIXTURES.values():
            finished(league, home, away, 0, cup=True)
            upcoming(league, home, away)
        upcoming("德国杯", "德甲A", "德杯陌生队")
    engine.dispose()
    archive = tmp / "seed"
    export_feeds(database, archive, NOW.date(), "t116-fixture")
    install(archive, catalog)
    return archive


def _replay(tmp, seed, params, config, patch):
    archive = tmp / "archive"
    shutil.copytree(seed, archive)
    params.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    start = iter((NOW,))
    patch.setattr(cloud_predict, "_now", lambda: next(start, NOW + timedelta(seconds=1)))
    run = cloud_predict.run(archive, params, "t116", production_state=tmp / "working")
    batch_file = archive / run["forecasts"][DAY]["path"] / "forecast.json"
    return archive, run, load_batch(batch_file)


@pytest.fixture(scope="module")
def replays(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("t116-replay")
    config = json.loads((ROOT / "data/model/params.json").read_bytes())
    cup_pools = CUPS.keys() | ADDED_POOL_FIXTURES.keys()
    legacy = {
        **config,
        "leagues": {key: entry for key, entry in config["leagues"].items() if key not in cup_pools},
    }
    seed = _seed_archive(tmp, legacy["leagues"])
    params = tmp / "params.json"
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("GITHUB_STEP_SUMMARY", raising=False)
        before = _replay(tmp / "before", seed, params, legacy, patch)
        after = _replay(tmp / "after", seed, params, config, patch)
    return before, after


def _rows(batch):
    return {item["match_id"]: item for item in batch["predictions"]}


def test_cup_forecasts_and_actionable_baselines_reach_published_digest(replays, tmp_path):
    _, (archive, run, batch) = replays
    coverage = read_coverage(archive, run)
    assert not coverage["jc_leagues_without_model"]
    fixtures = {key: item for key, item in _rows(batch).items() if item["league"] in CUPS}
    cup_rows = [row for row in coverage["jc"][DAY] if row["league"] in CUPS]
    assert len(cup_rows) == len(fixtures) == 5
    assert batch["bet_allowed"] is False

    confirm_fixture(archive, (NOW + timedelta(minutes=1)).isoformat())
    report = generate(archive, tmp_path, now=NOW + timedelta(minutes=2), run_id="t116").read_text()
    detail = report.split("## 预测覆盖明细", 1)[1].split("\n## ", 1)[0]
    for row in cup_rows:
        item = fixtures[row["match_id"]]
        lines = [line for line in detail.splitlines() if f"| {row['jc_num']} |" in line]
        assert len(lines) == 1
        line = lines[0]
        assert "未生成" not in line
        home, away, thin = CUPS[row["league"]]
        if row["away"] == away:
            assert item["status"] == "predicted"
            assert item["paper_eligible"] is False and item["p2_ready"] is False
            assert item["p2_label"] == row["p2_label"] == "P2 实验"
            assert row["formal"] and row["formal_probabilities"] == item["model_probabilities"]
            assert row["baseline"] is None and row["reason"] is None
            assert "P2 实验" in line
        else:
            reason = (
                f"{thin}近一年的联赛比赛不足 10 场"
                if row["away"] == thin
                else f"德国杯 缺少球队已核实的对阵连接：{home} / 德杯陌生队"
            )
            assert item["status"] == "excluded" and "model_probabilities" not in item
            assert reason == item["reason"] == row["reason"]
            assert row["action"] and not row["formal"] and row["formal_probabilities"] is None
            assert row["baseline"]["model_name"] == MODEL_NAME
            assert sum(row["baseline"]["probabilities"].values()) == pytest.approx(1)
            assert "基准（无球队信息）" in line and reason in line and "% / " in line


def test_cup_expansion_preserves_all_22_existing_fits_and_full_time_probabilities(replays):
    (before_archive, before, initial), (after_archive, after, final) = replays
    assert before["training_cutoff_utc"] == after["training_cutoff_utc"] == NOW.isoformat()
    assert before["database_sha256"] == after["database_sha256"]
    assert before["params_sha256"] != after["params_sha256"]
    assert before["status"] == after["status"] == "complete"
    legacy = before["leagues"]
    assert len(legacy) == 22
    assert len(after["leagues"]) == 29
    assert set(after["leagues"]) - set(legacy) == CUPS.keys() | ADDED_POOL_FIXTURES.keys()
    assert all(row["status"] == "trained" for row in after["leagues"].values())
    previous_digest = before["params_sha256"].encode()
    expanded_digest = after["params_sha256"].encode()
    for league, left in legacy.items():
        right = after["leagues"][league]
        assert left["predicted"] == right["predicted"] == 1
        assert left["training_rows"] == right["training_rows"], league
        old_bytes = (before_archive / left["model_path"]).read_bytes()
        new_bytes = (after_archive / right["model_path"]).read_bytes()
        assert left["sha256"] == sha256(old_bytes).hexdigest(), league
        assert right["sha256"] == sha256(new_bytes).hexdigest(), league
        assert left["sha256"] != right["sha256"], league
        # The embedded digest of the complete parameter file is the only changed pickle field.
        assert new_bytes.count(expanded_digest) == 1, league
        assert old_bytes == new_bytes.replace(expanded_digest, previous_digest, 1), league

    for league in CUPS:
        added = after["leagues"][league]
        training = json.loads((after_archive / added["training_json_path"]).read_bytes())
        assert training["evaluation_fallback_half_life_days"] == added["half_life_days"] == 365
        assert added["training_leagues"][league] == 1
        for member, count in added["training_leagues"].items():
            if member != league:
                assert count == legacy[member]["training_rows"]

    targets = set(CUPS) | {fixture[0] for fixture in ADDED_POOL_FIXTURES.values()}
    expected = [row for row in initial["predictions"] if row["league"] not in targets]
    assert len(expected) == 22
    final_rows = _rows(final)
    for left in expected:
        right = final_rows[left["match_id"]]
        assert left["status"] == right["status"] == "predicted"
        for key in ("model_probabilities", "score_matrix"):
            assert json.dumps(left[key]) == json.dumps(right[key]), (left["league"], key)

    # The added cup scores do affect combined half-time estimates on this fixture.
    left, right = (run["leagues"]["芬超"]["half_share"] for run in (before, after))
    assert left["tier"] == right["tier"] == "all"
    assert left["share"] < right["share"]
    left = next(row for row in expected if row["league"] == "芬超")
    right = final_rows[left["match_id"]]
    assert left["half_full_time"]["probabilities"] != right["half_full_time"]["probabilities"]
