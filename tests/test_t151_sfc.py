"""SFC consumes the verified formal forecast, including T149's global target leagues."""

import json
from copy import deepcopy
from datetime import timedelta
from pathlib import Path

import pytest

from sfc_publication_support import REF, commit_report, prepare_remote
from test_sfc_daily import install_results
from test_sfc_report import NOW, build
from test_sfc_report import complete_issue as complete_issue
from test_t149_model_archive import _stage_goal_run
from zucai import forecast_archive, forecast_publication
from zucai.cloud_feeds import export_feeds
from zucai.db import session_scope
from zucai.formal_model import DIXON_COLES, GOAL_PRICING, FormalModel
from zucai.models import Match
from zucai.report.render import _json_bytes, load_batch, write_report
from zucai.report.sfc import pick_nine_multi_lines, pick_nine_multi_plan
from zucai.scoreboard.score import read_results
from zucai.scoreboard.sfc import _formal_statistics, render_diagnostics, settle
from zucai.sfc_digest import section
from zucai.sfc_publication import with_publication
from zucai.sfc_reports import confirm_publication, publish_reports, read_reports
from zucai.upset import assess
from zucai.upset_review import sfc_prematch_rows


@pytest.fixture
def goal_inputs(complete_issue, tmp_path):
    """Put the T07 issue in T149's frozen goal format, with a distinct market favorite."""
    engine, issue, old = complete_issue
    template, run, _ = _stage_goal_run(tmp_path)
    run["generated_utc"] = NOW.isoformat()
    stage = tmp_path / "goal-stage"
    unavailable_league = "西甲"
    for index, entry in enumerate(run["forecasts"].values()):
        directory = entry["path"]
        batch = load_batch(template / directory / "forecast.json")
        evidence = json.loads((template / entry["goal_pricing_path"]).read_bytes())
        leg, original = batch["predictions"][0], evidence["predictions"][0]
        batch.update(generated_utc=NOW.isoformat(), as_of_utc=NOW.isoformat(), predictions=[])
        evidence.update(generated_utc=NOW.isoformat(), as_of_utc=NOW.isoformat(), predictions=[])
        batch["models"][0].update(
            league=GOAL_PRICING,
            prediction_leagues=sorted(
                {p["league"] for p in old["predictions"]} - {unavailable_league}
            ),
            model_as_of_utc=NOW.isoformat(),
            last_available_utc=(NOW - timedelta(days=1)).isoformat(),
        )
        for row in old["predictions"] if index == 0 else []:
            identity = {k: row[k] for k in ("match_id", "home", "away", "league", "kickoff_utc")}
            market = {
                "prices": {"h": 10, "d": 10, "a": 1.25},
                "probabilities": {"h": 0.1, "d": 0.1, "a": 0.8},
                "snapshot_utc": (NOW - timedelta(minutes=5)).isoformat(),
            }
            forecast = dict(leg, **identity, source=row["source"], market=market)
            source = dict(original, **identity, as_of_utc=NOW.isoformat())
            if row["league"] == unavailable_league:
                reason = "competition_not_in_training"
                forecast.update(
                    status="excluded",
                    reason="本赛事没有截点前的训练比赛",
                    reason_code=reason,
                    model_probabilities=None,
                    score_matrix=None,
                )
                source.update(
                    status="unavailable",
                    reason_code=reason,
                    score_matrix=None,
                    expected_home_goals=None,
                    expected_away_goals=None,
                    probabilities=None,
                    half_share_reason_code=None,
                )
            batch["predictions"].append(forecast)
            evidence["predictions"].append(source)
        evidence["predictions"].sort(key=lambda r: r["match_id"])
        excluded = sum(p["status"] == "excluded" for p in batch["predictions"])
        entry.update(
            generated_utc=NOW.isoformat(),
            predicted=len(batch["predictions"]) - excluded,
            excluded=excluded,
        )
        write_report(batch, stage / directory)
        (stage / entry["goal_pricing_path"]).write_bytes(_json_bytes(evidence))
    path = next(iter(run["forecasts"].values()))["path"]
    return engine, issue, load_batch(stage / path / "forecast.json"), stage, run


def test_published_issue_pick_nine_and_upset_use_the_formal_file(
    goal_inputs, complete_issue, tmp_path
):
    engine, issue, goal, stage, run = goal_inputs
    archive = tmp_path / "archive"
    database = Path(engine.url.database)
    export_feeds(database, archive, NOW.date(), "offline")
    forecast_archive.publish_forecasts(archive, stage, run)
    prepare_remote(archive, NOW.isoformat())
    forecast_publication.confirm_publication(archive, published_ref=REF, clock=lambda: NOW)
    old = complete_issue[2]
    models = {m["league"]: dict(m, sources=[m["source"]], p2_ready=True) for m in old["models"]}
    day, entry = next(iter(run["forecasts"].items()))
    clock = NOW + timedelta(minutes=1)
    shadow = dict(
        schema_version=1,
        run_id=run["run_id"],
        batch_id=entry["batch_id"],
        as_of_utc=NOW.isoformat(),
        generated_utc=clock.isoformat(),
        status="complete",
        reason_code=None,
        models=list(models.values()),
        predictions=[dict(r, p2_ready=True, p2_label="P2 可用") for r in old["predictions"]],
    )
    forecast_archive.attach_dixon_coles(archive, shadow, run["run_id"], day)
    assert publish_reports(archive, now=clock) == [issue.issue_no]
    commit_report(archive, clock.isoformat())
    confirm_publication(archive, published_ref=REF)
    [(path, report)] = read_reports(archive)
    assert len(report["forecast_sources"]) == 2
    assert report["missing_models"] == 1
    assert report["combo"]["coverage_probability"] == 1
    predicted = [r for r in report["rows"] if r["probabilities"]]
    assert {r["model_version"] for r in predicted} == {goal["formal_model_version"]}
    for leg in predicted:
        assert leg["probabilities"] == {"h": 1, "d": 0, "a": 0}
        assert leg["p2_label"] == "实验" and leg["paper_eligible"] is False
        assert assess(leg, sfc=True)["probability"] == 0
    assert pick_nine_multi_plan(report)["coverage_probability"] == 1
    assert "九场全中概率 100.00%" in "\n".join(pick_nine_multi_lines(report))
    assert "进球定价（实验，版本 t142-v1）" in (archive / path / "report.md").read_text()
    [missing] = [r for r in report["rows"] if r["probabilities"] is None]
    assert missing["probabilities"] is None and missing["selection"] == list("hda")
    assert "进球定价未生成：本赛事没有截点前的训练比赛" in missing["reason"]
    feed = json.loads((archive / "feed_manifest.json").read_bytes())
    daily = "\n".join(section(archive, feed, None, clock, str))
    assert "本期预测来自进球定价" in daily and "进球定价未生成" in daily
    install_results(database)
    added, statistics = settle(
        archive, read_results(database), [], NOW + timedelta(days=2), feed=feed
    )
    assert added[0]["single_evaluated"] == 13 and added[0]["formal_model"] == GOAL_PRICING
    assert statistics["by_formal_model"][GOAL_PRICING]["issues"] == 1


def test_global_target_leagues_include_cups_national_teams_and_second_divisions(goal_inputs):
    engine, issue, batch, _, _ = goal_inputs
    targets = ["意大利杯", "欧国联", "法乙"]
    for prediction, leg, league in zip(
        batch["predictions"][:3], issue.snapshot[:3], targets, strict=True
    ):
        prediction["league"] = leg["league"] = leg["matched_identity"]["league"] = league
        with session_scope(engine) as session:
            session.get(Match, prediction["match_id"]).league = league
    batch["models"][0]["prediction_leagues"] = sorted({r["league"] for r in batch["predictions"]})
    report = build(engine, issue, batch)
    assert [r["league"] for r in report["rows"][:3]] == targets
    assert all(r["probabilities"]["h"] == 1 for r in report["rows"][:3])
    batch["predictions"][0]["home"] = "身份冲突"
    assert "身份或开球时间冲突" in build(engine, issue, batch)["rows"][0]["reason"]
    batch["predictions"][1]["source_variant"] = "expanded"
    assert "不是本赛事的SFC主版" in build(engine, issue, batch)["rows"][1]["reason"]
    batch["models"][0]["prediction_leagues"].remove("法乙")
    with pytest.raises(ValueError, match="预测的赛事"):
        build(engine, issue, batch)


def test_open_issue_waits_for_the_selected_family_and_version(
    goal_inputs, complete_issue, tmp_path
):
    engine, issue, batch, _, _ = goal_inputs
    archive = tmp_path / "archive"
    feed = export_feeds(Path(engine.url.database), archive, NOW.date(), "offline")
    stamp = NOW + timedelta(minutes=1)
    receipt = {"published_utc": stamp.isoformat(), "commit": "a" * 40}
    old = build(engine, issue, complete_issue[2], allow_missing=True)
    new = build(engine, issue, batch, allow_missing=True)
    old_published = ("old", with_publication(old, {**receipt, "candidate_path": "old/sfc.json"}))
    new_candidate = ("new", with_publication(new))
    new_published = ("new", with_publication(new, {**receipt, "candidate_path": "new/sfc.json"}))
    selected = FormalModel(GOAL_PRICING, "t142-v1")

    def display(reports, model, at=stamp):
        return "\n".join(section(archive, feed, None, at, str, reports=reports, formal_model=model))

    for reports, model in (
        ([old_published], selected),
        ([old_published, new_candidate], selected),
        ([old_published, new_published], FormalModel(GOAL_PRICING, "t148-v1")),
        ([new_published], FormalModel(DIXON_COLES, None)),
    ):
        pending = display(reports, model)
        assert "| 序号 | 对阵 | 北京开球 | 状态 |" in pending
        assert "50.00%" not in pending and "100.00%" not in pending
        assert "九场全中概率" not in pending and "复式项" not in pending
    assert "尚无当前正式模型版本" in display([old_published], selected)
    assert "九场全中概率 100.00%" in display([old_published, new_published], selected)
    # A closed historical issue still shows the choices that were actually published for it.
    assert "复式九场全中概率 16.78%" in display([old_published], selected, NOW + timedelta(days=2))


@pytest.mark.parametrize(
    "wrong", ["market", "team-market-blend", DIXON_COLES, "another-team-model", "t148-v1"]
)
def test_wrong_numeric_goal_rows_cannot_be_frozen(goal_inputs, wrong):
    engine, issue, batch, _, _ = goal_inputs
    report = build(engine, issue, batch)
    report.update(
        sale_state="published_before_deadline",
        published_utc=NOW.isoformat(),
        sale_end_utc=issue.sale_end_utc,
    )
    row = batch["predictions"][0]
    field = "model_version" if wrong == "t148-v1" else "model_name"
    row[field] = report["rows"][0][field] = wrong
    with pytest.raises(ValueError, match="进球定价逐场归属"):
        build(engine, issue, batch)
    with pytest.raises(ValueError, match="本批次冻结的正式预测"):
        pick_nine_multi_plan(report)
    if wrong in {"market", "team-market-blend", "another-team-model"}:
        assert assess(row)["tier"] is None
    assert (
        assess({**row, "formal_model": GOAL_PRICING, "formal_model_version": "t142-v1"})["tier"]
        is None
    )


def test_weekly_sfc_upsets_and_scoreboard_diagnostics_keep_both_model_observations(goal_inputs):
    engine, issue, batch, _, _ = goal_inputs
    report = build(engine, issue, batch)
    report.update(sale_state="published_before_deadline", published_utc=NOW.isoformat())
    legacy = deepcopy(report)
    legacy.pop("forecast_batch")
    for row in legacy["rows"]:
        row.pop("model_name", None)
        row["probabilities"] = {"h": 0.5, "d": 0.3, "a": 0.2}
    rows = sfc_prematch_rows(
        [("old", legacy), ("new", report)], NOW + timedelta(days=2), by_model=True
    )
    key = report["rows"][0]["match_id"]
    assert rows[(DIXON_COLES, key)]["probabilities"]["h"] == 0.5
    assert rows[(GOAL_PRICING, key)]["formal_model"] == GOAL_PRICING
    assert rows[(GOAL_PRICING, key)]["probabilities"]["h"] == 1
    old_record = {"rows": [], "single_hits": 10, "report_generated_utc": NOW.isoformat()}
    new_record = {
        **old_record,
        "single_hits": 14,
        "formal_model": GOAL_PRICING,
        "formal_model_version": "t142-v1",
        "report_generated_utc": (NOW + timedelta(days=1)).isoformat(),
    }
    summary = _formal_statistics([old_record, new_record], {})
    groups = summary["by_formal_model"]
    assert groups[DIXON_COLES]["average_single_hits"] == 10
    assert groups[GOAL_PRICING]["average_single_hits"] == 14
    assert "average_single_hits" not in summary
    text = render_diagnostics({"sfc": summary})
    assert "旧模型，到 11 月 1 日止" in text and "新模型，自 11 月 2 日起" in text
