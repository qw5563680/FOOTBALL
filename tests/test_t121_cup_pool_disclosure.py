"""Offline training-to-digest disclosure for a configured cup pool."""

import json
from datetime import timedelta

import pytest

from forecast_publication_support import confirm_fixture
from test_cloud_predict import NOW, ROOT
from test_daily_digest import snapshot
from test_digest_review_regressions import install
from zucai import cloud_predict, digest_notify
from zucai.cloud_feeds import export_feeds
from zucai.daily_digest import generate
from zucai.db import get_engine, init_db, session_scope
from zucai.forecast_coverage import read_coverage
from zucai.models import Match, Result, Team
from zucai.report.render import load_batch

POOL = "亚冠精英"
NOTICE = "杯赛模型池有球队暂未纳入："
SALE_DAY = "2026-11-03"


@pytest.fixture(params=[True, False], ids=["disconnected", "connected"])
def cup_archive(tmp_path, request):
    disconnected = request.param
    engine = get_engine(tmp_path / "cup.db")
    init_db(engine)
    catalog = []
    try:
        with session_scope(engine) as session:
            teams = {
                name: Team(name=name)
                for name in ("甲队", "乙队", "薄历史队", "利雅新月", "沙职乙队", "杯赛队", "未见队")
            }
            session.add_all(teams.values())
            session.flush()

            def add_match(identifier, league, home, away, kickoff, score=None, jc_num=None):
                session.add(
                    Match(
                        match_id=identifier,
                        source="jc",
                        league=league,
                        kickoff_utc=kickoff,
                        status="finished" if score is not None else "scheduled",
                        home_team_id=teams[home].id,
                        away_team_id=teams[away].id,
                        jc_num=jc_num,
                    )
                )
                session.flush()
                if score is not None:
                    session.add(
                        Result(
                            match_id=identifier,
                            home_goals=score[0],
                            away_goals=score[1],
                            available_utc=kickoff + timedelta(hours=2),
                            available_source="captured",
                        )
                    )

            for i in range(12):
                kickoff = NOW - timedelta(days=i + 2)
                add_match(f"jc:j-league-{i}", "日职", "甲队", "乙队", kickoff, (i % 4, i % 3))
            add_match("jc:thin", "日职", "乙队", "薄历史队", NOW - timedelta(days=15), (1, 1))
            add_match("jc:cup-kept", POOL, "甲队", "乙队", NOW - timedelta(days=16), (2, 1))
            add_match("jc:cup-skipped", POOL, "甲队", "杯赛队", NOW - timedelta(days=17), (1, 0))
            if disconnected:
                add_match(
                    "jc:saudi-league",
                    "沙职",
                    "利雅新月",
                    "沙职乙队",
                    NOW - timedelta(days=18),
                    (1, 2),
                )

            pairs = [("甲队", "乙队"), ("甲队", "薄历史队"), ("甲队", "未见队")]
            if disconnected:
                pairs.append(("甲队", "利雅新月"))
            for i, (home, away) in enumerate(pairs, 1):
                key, number = f"jc:cup-future-{i}", f"周二{i:03d}"
                kickoff = NOW + timedelta(hours=12 + i)
                add_match(key, POOL, home, away, kickoff, jc_num=number)
                catalog.append(
                    dict(
                        match_id=key,
                        league=POOL,
                        kickoff_utc=kickoff.isoformat(),
                        home=home,
                        away=away,
                        jc_num=number,
                        business_date=SALE_DAY,
                        captured_utc=NOW.isoformat(),
                    )
                )
    finally:
        engine.dispose()
    archive = tmp_path / "archive"
    export_feeds(tmp_path / "cup.db", archive, NOW.date(), "t121-seed")
    install(archive, catalog)
    config = json.loads((ROOT / "data/model/params.json").read_bytes())
    config["leagues"] = {POOL: config["leagues"][POOL]}
    params = tmp_path / "params.json"
    params.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    return archive, params, disconnected


def test_cup_forecasts_reach_coverage_and_daily_digest(cup_archive, tmp_path, monkeypatch):
    archive, params, disconnected = cup_archive
    run_id = "t121-disclosure"
    monkeypatch.setattr(cloud_predict, "_now", lambda: NOW)
    run = cloud_predict.run(archive, params, run_id, production_state=tmp_path / "work")
    pool = run["leagues"][POOL]
    assert pool["status"] == "trained", pool.get("reason")
    training = json.loads((archive / pool["training_json_path"]).read_bytes())
    selection = {
        "skipped_cup_rows": 1,
        "excluded_teams": ["利雅新月", "沙职乙队"] if disconnected else [],
        "excluded_match_rows": int(disconnected),
    }
    assert pool["cup_training_selection"] == training["cup_training_selection"] == selection

    batch = load_batch(archive / run["forecasts"][SALE_DAY]["path"] / "forecast.json")
    rows = read_coverage(archive, run)["jc"][SALE_DAY]
    assert len(rows) == len(batch["predictions"]) == 3 + int(disconnected)
    success = rows[0]
    assert success["formal"] is True and success["p2_label"] == "P2 实验"
    assert success["baseline"] is None
    assert batch["predictions"][0]["paper_eligible"] is batch["bet_allowed"] is False
    reasons = ["薄历史队近一年的联赛比赛不足 10 场", "缺少球队已核实的对阵连接：甲队 / 未见队"]
    if disconnected:
        reasons.append("利雅新月与本池其他球队没有交手记录")
    for row, prediction, reason in zip(rows[1:], batch["predictions"][1:], reasons, strict=True):
        assert reason in row["reason"] == prediction["reason"]
        assert prediction["status"] == "excluded"
        assert row["formal"] is False
        assert row["baseline"]["model_name"] == "historical-1x2-baseline"

    confirm_fixture(archive, (NOW + timedelta(minutes=1)).isoformat())
    frozen = snapshot(archive)
    digest = generate(
        archive, tmp_path / "daily", now=NOW + timedelta(minutes=2), run_id=run_id
    ).read_text()
    header, coverage = digest.split("## 预测覆盖明细", 1)
    detail = coverage.split("\n## ", 1)[0]
    notice = [line for line in header.splitlines() if line.startswith(NOTICE)]
    assert notice == ([f"{NOTICE}{POOL} 2 支（与入选球队没有交手记录）"] if disconnected else [])
    assert any("周二001" in line and "P2 实验" in line for line in detail.splitlines())
    assert "该赛事尚未配置模型或模型池" not in detail
    for i, reason in enumerate(reasons, 2):
        line = next(line for line in detail.splitlines() if f"周二{i:03d}" in line)
        assert "基准（无球队信息）" in line and reason in line
    assert snapshot(archive) == frozen


def test_cup_disclosure_survives_shortened_digest():
    notice = f"{NOTICE}{POOL} 2 支（与入选球队没有交手记录）"
    body = (
        f"{digest_notify.DISCLAIMER}\n<!-- zucai-daily:{SALE_DAY} -->\n\n"
        f"# 每日摘要 {SALE_DAY}（北京时间）\n\n本档自动保险检查没有运行。\n\n"
        f"{notice}\n覆盖情况｜竞彩今日：正式预测 1/4，基准 3/4。\n\n"
        "## 预测覆盖明细\n\n" + "长" * 1000
    )
    shortened = digest_notify._shortened_body(body, "https://example.test/daily", 600, "超长")
    assert shortened and notice in shortened and "覆盖情况｜" in shortened
