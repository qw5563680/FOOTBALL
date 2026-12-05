"""Official score history follows the frozen batch, including pre-T151 score files."""

import json
import math
import shutil
from datetime import date, timedelta
from statistics import fmean

import pytest

from forecast_publication_support import confirm_fixture
from test_forecast_archive import staged_run
from test_scoreboard_command import scoreboard_archive as scoreboard_archive
from test_scoreboard_score import NOW
from test_t149_model_archive import DAYS, PUBLISHED, RUN, _stage_goal_run
from zucai.cloud_feeds import digest, export_feeds
from zucai.daily_digest import generate
from zucai.db import get_engine, session_scope
from zucai.forecast_archive import attach_dixon_coles, publish_forecasts
from zucai.formal_model import DIXON_COLES, GOAL_PRICING
from zucai.models import Match, Result, Team
from zucai.predict.derive import crs, had, hafu, ttg
from zucai.predict.hafu_share import HAFU_SELECTIONS
from zucai.report.render import load_batch, write_report
from zucai.scoreboard.command import _json, _jsonl, read_state, run
from zucai.scoreboard.evidence import read_evidence
from zucai.scoreboard.score import instant, load_forecasts, record_key, summarize_scores

AFTER_RESULT = "2026-11-04T08:00:00Z"


def _half(probabilities):
    return {
        "status": "experimental",
        "probabilities": probabilities,
        "share": 0.5,
        "share_tier": "all",
        "share_ht_matches": 10,
        "share_ht_goals": 5,
        "share_full_goals": 10,
    }


def _add_observations(archive, database):
    engine = get_engine(database)
    with session_scope(engine) as session:
        for match_id in ("jc:one", "jc:two", "jc:three", "jc:nosp"):
            result = session.get(Result, match_id)
            result.ht_home_goals = result.ht_away_goals = 0
            result.available_utc = (
                instant(result.available_utc) + timedelta(seconds=1)
            ).isoformat()
        home, away = Team(name="A"), Team(name="B")
        session.add_all([home, away])
        session.flush()
        for day in DAYS:
            match_id = f"jc:{day}"
            session.add(
                Match(
                    match_id=match_id,
                    source="jc",
                    league="英超",
                    home_team_id=home.id,
                    away_team_id=away.id,
                    kickoff_utc=f"{day}T12:00:00+00:00",
                    status="finished",
                )
            )
            session.flush()
            session.add(
                Result(
                    match_id=match_id,
                    home_goals=2,
                    away_goals=0,
                    ht_home_goals=0,
                    ht_away_goals=0,
                    available_utc=f"{day}T16:00:00+00:00",
                    available_source="captured",
                )
            )
    engine.dispose()
    export_feeds(database, archive, date(2026, 11, 4), "observed")


def _publish_goal(archive, staging):
    stage, run_info, shadows = _stage_goal_run(staging)
    grid = [[0.0] * 10 for _ in range(10)]
    grid[2][0], grid[1][1], grid[1][0], grid[0][0], grid[0][2] = 0.4, 0.2, 0.15, 0.1, 0.15
    probabilities = {"had": had(grid), "crs": crs(grid), "ttg": ttg(grid), "hafu": hafu(grid)}
    for entry in run_info["forecasts"].values():
        directory = stage / entry["path"]
        batch = load_batch(directory / "forecast.json")
        path = stage / entry["goal_pricing_path"]
        attachment = json.loads(path.read_bytes())
        row = batch["predictions"][0]
        row.update(
            model_probabilities=probabilities["had"],
            score_matrix=grid,
            top_scores=[{"score": "2-0", "probability": 0.4}],
            half_full_time=_half(probabilities["hafu"]),
        )
        row["team_strengths"].update(home_expected_goals=1.15, away_expected_goals=0.5)
        shutil.rmtree(directory)
        write_report(batch, directory)
        attachment["predictions"][0].update(
            probabilities=probabilities,
            score_matrix=grid,
            expected_home_goals=1.15,
            expected_away_goals=0.5,
            half_share=dict(tier="all", share=0.5, ht_matches=10, ht_goals=5, full_goals=10),
            half_share_reason_code=None,
        )
        path.write_bytes(_json(attachment))
    publish_forecasts(archive, stage, run_info)
    confirm_fixture(archive, PUBLISHED.isoformat(), only_unpublished=True)
    # This old-model attachment assigns probability 1 to 1:0 in the very same batch.
    attach_dixon_coles(archive, shadows[DAYS[0]], RUN, DAYS[0])
    confirm_fixture(archive, (PUBLISHED + timedelta(minutes=2)).isoformat(), only_unpublished=True)


def _mean_loss(*probabilities):
    return fmean(-math.log(max(value, 1e-15)) for value in probabilities)


@pytest.mark.parametrize(
    "scoreboard_archive",
    [{"half_full_time": _half(dict(dict.fromkeys(HAFU_SELECTIONS, 0.05), dh=0.4, dd=0.2, da=0.1))}],
    indirect=True,
)
def test_mixed_official_archive_preserves_scores_and_splits_all_four_markets(
    scoreboard_archive, tmp_path, monkeypatch
):
    archive = scoreboard_archive
    monkeypatch.setattr("zucai.formal_model.load_formal_model", lambda **_: pytest.fail("pointer"))
    _add_observations(archive, tmp_path / "seed.db")
    run(archive, as_of=NOW)
    previous = run(archive, as_of=NOW)
    board = archive / "scoreboard"
    old_scored = (board / "scored.jsonl").read_bytes()
    old_markets = (board / "markets.jsonl").read_bytes()
    old_markdown = (board / "scoreboard.md").read_bytes()
    assert "formal_model_periods" not in previous
    _publish_goal(archive, tmp_path / "goal-stage")

    # A future switch in the manifest cannot alter an earlier replay.
    assert run(archive, as_of=NOW)["probability"] == previous["probability"]
    assert (board / "scoreboard.md").read_bytes() == old_markdown
    summary = run(archive, as_of=AFTER_RESULT)
    assert summary["formal_model_periods"] == {
        DIXON_COLES: {"first_date": "2026-11-01", "last_date": "2026-11-01"},
        GOAL_PRICING: {"first_date": "2026-11-03", "last_date": "2026-11-03"},
    }
    scores, _, saved_summary, appended = read_state(archive)
    assert saved_summary == summary and appended.startswith(old_scored)
    assert (board / "markets.jsonl").read_bytes().startswith(old_markets)
    assert len(scores) == 5 and len({r["record_id"] for r in scores}) == 5
    assert not any("dixon_coles.json" in r["forecast_path"] for r in scores)
    new = next(r for r in scores if r["model_name"] == GOAL_PRICING)
    assert (new["formal_model"], new["formal_model_version"]) == (GOAL_PRICING, "t142-v1")
    assert new["record_id"] == record_key(new["match_id"], new["batch_id"])
    assert new["forecast_sha256"] == digest(archive / new["forecast_path"])
    assert all("formal_model" not in r for r in scores if r["model_name"] == DIXON_COLES)
    assert summary["probability"].keys() == summary["market_scores"].keys() == {"by_formal_model"}
    quality = summary["probability"]["by_formal_model"]
    markets = summary["market_scores"]["by_formal_model"]
    cases = {
        DIXON_COLES: (
            4,
            (0.48, 0.46, 0.25, 0.3),
            (0, 0.46, 0.25, 0),
            (0, 0.7, 0.68, 0),
            (0.4, 0.4, 0.1, 0.2),
        ),
        GOAL_PRICING: (1, (0.55,), (0.4,), (0.75,), (0.175,)),
    }
    for name, (count, wdl, exact, goals, half) in cases.items():
        assert quality[name]["total"]["n"] == count
        assert quality[name]["total"]["model"]["log_loss"] == pytest.approx(_mean_loss(*wdl))
        for market, probabilities in (
            ("score", exact),
            ("total_goals", goals),
            ("half_full_time", half),
        ):
            block = markets[name]["total"][market]
            assert block["n"] == count
            assert block["model_log_loss"] == pytest.approx(_mean_loss(*probabilities))
    markdown = (board / "scoreboard.md").read_text()
    for title in ("旧模型，到 11 月 1 日 21:00 止", "新模型，自 11 月 3 日 02:00 起"):
        assert title in markdown.split("## 概率质量")[1].split("## 比分、总进球、半全场")[0]
        assert title in markdown.split("## 比分、总进球、半全场")[1].split("## 虚拟账户")[0]
        assert title in markdown.split("## 14 场胜负彩诊断")[1]
    assert f"| 总计 | 1 | 0 | {_mean_loss(0.55):.4f}" in markdown
    assert "| 总计 | 比分 | 5 |" not in markdown

    # A board created with T149 can have goal scores and sidecars with no explicit
    # formal_model and a flat summary. Keep its old bytes and rebuild the views.
    legacy = dict(
        summary, files=dict(summary["files"]), probability=summarize_scores(scores, AFTER_RESULT)
    )
    del legacy["formal_model_periods"]
    legacy["market_scores"] = previous["market_scores"]
    for name in ("scored.jsonl", "markets.jsonl"):
        path = board / name
        rows = [json.loads(line) for line in path.read_bytes().splitlines()]
        for row in rows:
            row.pop("formal_model", None)
            row.pop("formal_model_version", None)
        path.write_bytes(_jsonl(rows))
        legacy["files"][name] = digest(path)
    (board / "summary.json").write_bytes(_json(legacy))
    existing = {name: (board / name).read_bytes() for name in ("scored.jsonl", "markets.jsonl")}
    updated = run(archive, as_of=AFTER_RESULT, replay_days=1)
    assert updated["audit"]["newly_scored"] == 0
    for field in ("probability", "market_scores", "formal_model_periods"):
        assert updated[field] == summary[field]
    assert {name: (board / name).read_bytes() for name in existing} == existing
    evidence = read_evidence(archive, instant(updated["generated_utc"]) + timedelta(seconds=1))
    assert set(evidence["leagues"]) == {"测试联赛"} and evidence["leagues"]["测试联赛"]["n"] == 4

    # An invalid primary receipt cannot be replaced by a valid shadow receipt,
    # even when an earlier scoreboard has already appended both market records.
    manifest_path = archive / "forecast_manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    entry = manifest["runs"][RUN]["forecasts"][DAYS[0]]
    entry["publication_evidence"]["candidate_sha256"] = "f" * 64
    manifest_path.write_bytes(_json(manifest))
    corrected = run(archive, as_of=AFTER_RESULT)
    assert new["record_id"] not in corrected["audit"]["active_keys"]
    assert corrected["probability"]["by_formal_model"][GOAL_PRICING]["total"]["n"] == 0
    assert corrected["market_scores"]["by_formal_model"][GOAL_PRICING]["total"]["score"]["n"] == 0
    assert (board / "scored.jsonl").read_bytes() == existing["scored.jsonl"]


def test_formal_context_on_new_and_old_fallback_forecasts(scoreboard_archive, tmp_path):
    from zucai.formal_model import frozen_formal_model
    from zucai.scoreboard.score import formal_model_periods

    archive = scoreboard_archive
    _add_observations(archive, tmp_path / "seed.db")
    _publish_goal(archive, tmp_path / "goal-stage")
    forecasts = load_forecasts(archive, AFTER_RESULT)
    assert {r["formal_model_version"] for r in forecasts if r.get("formal_model")} == {"t142-v1"}
    assert all(r["model_name"] == GOAL_PRICING for r in forecasts if r.get("formal_model"))
    assert not any("formal_model" in r for r in forecasts if r["model_name"] == DIXON_COLES)
    assert all(r["forecast_path"].endswith("/forecast.json") for r in forecasts)
    # Only a batch with an actual visible primary receipt establishes a date.
    runs = json.loads((archive / "forecast_manifest.json").read_bytes())["runs"]
    assert formal_model_periods(runs.values(), {}, AFTER_RESULT) == {}
    scored_before = run(archive, as_of=AFTER_RESULT)
    assert scored_before["probability"]["by_formal_model"][GOAL_PRICING]["total"]["n"] == 1
    original = (archive / "scoreboard/scored.jsonl").read_bytes()

    # The following fallback freezes its own old forecast for that same match before kickoff.
    stage, cover = staged_run(tmp_path / "fallback-stage", "cover")
    stamp = "2026-11-03T07:00:00Z"
    cover.update(
        generated_utc=stamp,
        formal_model=DIXON_COLES,
        formal_model_version=None,
        formal_fallback_reason="goal_pricing_timeout",
    )
    old_path = runs[RUN]["forecasts"][DAYS[0]]["dixon_coles_path"]
    old_prediction = json.loads((archive / old_path).read_bytes())["predictions"][0]
    for day, entry in cover["forecasts"].items():
        directory = stage / entry["path"]
        batch = load_batch(directory / "forecast.json")
        batch.update(
            **frozen_formal_model(cover).fields(),
            formal_fallback_reason=cover["formal_fallback_reason"],
            predictions=[old_prediction] if day == DAYS[0] else [],
            generated_utc=stamp,
        )
        shutil.rmtree(directory)
        write_report(batch, directory)
        entry.update(generated_utc=stamp, predicted=len(batch["predictions"]))
    publish_forecasts(archive, stage, cover)
    confirm_fixture(archive, only_unpublished=True)
    (fallback,) = [
        r for r in load_forecasts(archive, AFTER_RESULT) if r.get("formal_fallback_reason")
    ]
    assert (
        "formal_model" not in fallback
        and fallback["formal_fallback_reason"] == "goal_pricing_timeout"
    )
    assert fallback["forecast_path"].endswith("/cover/forecast.json")
    updated = run(archive, as_of=AFTER_RESULT)
    quality = updated["probability"]["by_formal_model"]
    markets = updated["market_scores"]["by_formal_model"]
    assert quality[DIXON_COLES]["total"]["n"] == markets[DIXON_COLES]["total"]["score"]["n"] == 5
    assert quality[GOAL_PRICING]["total"]["n"] == markets[GOAL_PRICING]["total"]["score"]["n"] == 0
    scored, _, _, raw = read_state(archive)
    assert raw.startswith(original) and len(scored) == 6
    active = set(updated["audit"]["active_keys"])
    assert [
        r["batch_id"]
        for r in scored
        if r["match_id"] == fallback["match_id"] and r["record_id"] in active
    ] == [fallback["batch_id"]]

    after_both = instant("2026-11-04T18:00:00Z")
    run(archive, as_of=after_both)
    digest_text = generate(archive, tmp_path / "daily", now=after_both).read_text()
    weekly = digest_text.split("## 复盘（本周已开球）", 1)[1].split("### 竞彩完整清单逐号核对", 1)[
        0
    ]
    old_label, new_label = (
        "### 旧模型，到 11 月 3 日 15:00 止",
        "### 新模型，自 11 月 3 日 02:00 起",
    )
    old_week, new_week = weekly.split(old_label, 1)[1].split(new_label, 1)
    for section, actual_probability in ((old_week, 1.0), (new_week, 0.55)):
        assert "已结 1 场、猜对 1 场、猜错 0 场、待核对 0 场。" in section
        assert f"本周 Log Loss：{_mean_loss(actual_probability):.4f}（1 场）。" in section
    assert weekly.count("本周 Log Loss") == 2 and "已结 2 场" not in weekly
    assert "- 比分 5 场" in old_week and "- 总进球 5 场" in old_week
    assert "- 比分 1 场" in new_week and "- 半全场（实验） 1 场" in new_week
    yesterday = digest_text.split("## 昨日结算", 1)[1].split("## 虚拟账户", 1)[0]
    assert "模拟盈利证据" not in yesterday
    assert "旧模型纸面账户 · 模拟盈利证据" in digest_text.split("## 虚拟账户", 1)[1]
    old_day, new_day = yesterday.split(old_label, 1)[1].split(new_label, 1)
    assert "当日 LogLoss：0.0000" in old_day and "累计样本：5" in old_day
    assert "昨日无已结算场次" in new_day
    assert f"累计样本：1；累计 LogLoss：{_mean_loss(0.55):.4f}" in new_day
