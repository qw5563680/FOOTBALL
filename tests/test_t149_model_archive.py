"""Frozen formal and shadow model evidence using fixture batches and a local Git remote."""

import copy
import json
import shutil
from datetime import UTC, datetime, timedelta

import pytest

from sfc_publication_support import REF, commit_report, prepare_remote
from test_forecast_archive import staged_run
from zucai import forecast_archive, forecast_publication
from zucai.cloud_feeds import digest
from zucai.predict.derive import crs, had, ttg
from zucai.report.render import load_batch, write_report

RUN = "t149-formal"
DAYS = "2026-11-03", "2026-11-04"
PUBLISHED = datetime(2026, 11, 2, 19, tzinfo=UTC)


def _stage_goal_run(root):
    stage, run = staged_run(root, RUN)
    documents = {}
    run.update(formal_model="goal-pricing", formal_model_version="t142-v1", leagues={})
    for day, entry in run["forecasts"].items():
        directory = stage / entry["path"]
        batch = load_batch(directory / "forecast.json")
        old_model = batch["models"][0]
        old_model["p2_ready"] = True
        matrix = [[float(h == 1 and a == 0) for a in range(10)] for h in range(10)]
        row = {
            "match_id": f"jc:{day}",
            "league": "英超",
            "home": "A",
            "away": "B",
            "source": "jc",
            "kickoff_utc": f"{day}T12:00:00+00:00",
            "status": "predicted",
            "model_probabilities": had(matrix),
            "score_matrix": matrix,
            "top_scores": [{"score": "1-0", "probability": 1.0}],
        }
        prediction = dict(
            row,
            model_name="goal-pricing",
            model_version="t142-v1",
            p2_ready=False,
            p2_label="实验",
            paper_eligible=False,
            model_training_matches={"home": 4, "away": 6},
            team_strengths={
                "method": "goal-pricing",
                "home_expected_goals": 1.0,
                "away_expected_goals": 0.0,
            },
        )
        batch.update(
            formal_model="goal-pricing",
            formal_model_version="t142-v1",
            validation_status="experimental_unadopted",
            models=[
                dict(
                    old_model,
                    model_name="goal-pricing",
                    model_version="t142-v1",
                    p2_ready=False,
                    p2_label="实验",
                    paper_eligible=False,
                    prediction_leagues=["英超"],
                    technical_training_matches=12,
                    params_sha256="a" * 64,
                    training_database_sha256=run["database_sha256"],
                    technical_manifest_sha256="c" * 64,
                )
            ],
            predictions=[prediction],
        )
        entry.update(predicted=1, goal_pricing_path=f"{entry['path']}/goal_pricing.json")
        shutil.rmtree(directory)
        write_report(batch, directory)
        goal = {
            "schema_version": 2,
            "batch_id": batch["batch_id"],
            "run_id": RUN,
            "as_of_utc": batch["as_of_utc"],
            "generated_utc": batch["generated_utc"],
            "model_name": "goal-pricing",
            "model_version": "t142-v1",
            "status": "complete",
            "reason_code": None,
            "training_matches": 84,
            "params_sha256": "a" * 64,
            "database_sha256": run["database_sha256"],
            "technical_manifest_sha256": "c" * 64,
            "technical_rows": {
                "match_stats": 24,
                "match_events": 0,
                "match_lineups": 0,
                "match_injuries": 0,
            },
            "technical_training_matches": 12,
            "code_sha": "b" * 40,
            "timings_seconds": {
                "read": 0.1,
                "fit": 0.2,
                "predict": 0.1,
                "restore_technical": 0.1,
                "formal_train_predict": None,
            },
            "predictions": [
                {
                    "match_id": row["match_id"],
                    "league": row["league"],
                    "home": row["home"],
                    "away": row["away"],
                    "home_id": 1,
                    "away_id": 2,
                    "kickoff_utc": row["kickoff_utc"],
                    "as_of_utc": batch["as_of_utc"],
                    "model_name": "goal-pricing",
                    "model_version": "t142-v1",
                    "status": "predicted",
                    "reason_code": None,
                    "validation_status": "实验未验证",
                    "bet_allowed": False,
                    "training_matches": {"home": 4, "away": 6},
                    "uses_league_prior": {"home": False, "away": False},
                    "score_matrix": matrix,
                    "expected_home_goals": 1.0,
                    "expected_away_goals": 0.0,
                    "probabilities": {
                        "had": had(matrix),
                        "crs": crs(matrix),
                        "ttg": ttg(matrix),
                        "hafu": None,
                    },
                    "half_share": None,
                    "half_share_reason_code": "no_usable_half_time_training_sample",
                }
            ],
        }
        forecast_archive._write(stage / entry["goal_pricing_path"], goal)
        documents[day] = {
            "schema_version": 1,
            "batch_id": batch["batch_id"],
            "run_id": RUN,
            "as_of_utc": batch["as_of_utc"],
            "generated_utc": (PUBLISHED + timedelta(minutes=1)).isoformat(),
            "status": "complete",
            "reason_code": None,
            "train_predict_seconds": 3.25,
            "models": [old_model],
            "predictions": [
                dict(
                    row,
                    model_name="dixon-coles",
                    model_version=old_model["model_version"],
                    p2_ready=True,
                    p2_label="P2 可用",
                )
            ],
        }
    return stage, run, documents


def test_formal_and_shadow_receipts_preserve_existing_frozen_batches(tmp_path):
    archive = tmp_path / "archive"
    old_stage, old_run = staged_run(tmp_path, "older")
    frozen = forecast_archive.publish_forecasts(archive, old_stage, old_run)
    old_files = {
        name: (archive / name).read_bytes()
        for name in frozen["files"]
        if name != forecast_archive.LATEST
    }
    stage, run, documents = _stage_goal_run(tmp_path)
    index = forecast_archive.publish_forecasts(archive, stage, run)
    entries = index["runs"][RUN]["forecasts"]
    assert index["runs"][RUN]["leagues"] == {}
    assert all(
        index["files"][f["goal_pricing_path"]] == digest(archive / f["goal_pricing_path"])
        for f in entries.values()
    )
    with pytest.raises(ValueError, match="缺少同一发布提交的有效回执"):
        forecast_archive.verify_forecasts(archive, require_goal_pricing_receipts=True)
    with pytest.raises(ValueError, match="缺少同一发布提交的有效回执"):
        forecast_archive.attach_dixon_coles(archive, documents[DAYS[0]], RUN, DAYS[0])
    prepare_remote(archive, (PUBLISHED - timedelta(seconds=1)).isoformat())
    formal_paths = {
        name
        for f in entries.values()
        for name in (f"{f['path']}/forecast.json", f["goal_pricing_path"])
    }
    assert formal_paths <= set(
        forecast_publication.confirm_publication(
            archive, published_ref=REF, clock=lambda: PUBLISHED
        )
    )
    confirmed = forecast_archive.verify_forecasts(archive, require_goal_pricing_receipts=True)
    published_batch = confirmed["runs"][RUN]["forecasts"][DAYS[0]]
    assert published_batch["published_utc"] == PUBLISHED.isoformat()
    assert published_batch["goal_pricing_published_utc"] == PUBLISHED.isoformat()
    assert (
        published_batch["publication_evidence"]["commit"]
        == (published_batch["goal_pricing_publication_evidence"]["commit"])
    )
    formal_files = {
        name: (archive / name).read_bytes()
        for name in formal_paths
        | {
            f"{entry['path']}/{filename}"
            for entry in entries.values()
            for filename in forecast_archive.REPORT_FILES
        }
    }
    with pytest.raises(ValueError, match="旧模型后台附件不得早于正式预测发布回执"):
        forecast_archive.attach_dixon_coles(
            archive,
            dict(
                documents[DAYS[0]],
                generated_utc=(PUBLISHED - timedelta(minutes=1)).isoformat(),
            ),
            RUN,
            DAYS[0],
        )
    # Attach one successful legacy output and an explicit, empty timeout for the other day.
    unavailable = dict(
        documents[DAYS[1]],
        status="unavailable",
        reason_code="dixon_coles_timeout",
        train_predict_seconds=None,
        models=[],
        predictions=[],
    )
    forecast_archive.attach_dixon_coles(archive, documents[DAYS[0]], RUN, DAYS[0])
    forecast_archive.attach_dixon_coles(archive, unavailable, RUN, DAYS[1])
    index = forecast_archive.verify_forecasts(archive)
    dixon_paths = {entry["dixon_coles_path"] for entry in index["runs"][RUN]["forecasts"].values()}
    proof_time = PUBLISHED + timedelta(minutes=2)
    with pytest.raises(ValueError, match="旧模型后台附件缺少有效发布回执"):
        forecast_archive.verify_forecasts(archive, require_dixon_coles_receipts=True)
    with pytest.raises(ValueError, match="旧模型后台附件缺少有效发布回执"):
        forecast_publication.confirm_publication(
            archive, published_ref=REF, clock=lambda: proof_time, dixon_coles_run=RUN
        )
    pushed = commit_report(archive, proof_time.isoformat())
    with pytest.raises(ValueError, match="旧模型后台附件缺少有效发布回执"):
        forecast_publication.confirm_publication(
            archive,
            published_ref=REF,
            clock=lambda: PUBLISHED + timedelta(seconds=30),
            dixon_coles_run=RUN,
        )
    assert not dixon_paths.intersection(
        forecast_publication.confirm_publication(
            archive, published_ref=REF, clock=lambda: proof_time
        )
    )
    assert dixon_paths == set(
        forecast_publication.confirm_publication(
            archive, published_ref=REF, clock=lambda: proof_time, dixon_coles_run=RUN
        )
    )
    final = forecast_archive.verify_forecasts(
        archive, require_goal_pricing_receipts=True, require_dixon_coles_receipts=True
    )
    for entry in final["runs"][RUN]["forecasts"].values():
        path = entry["dixon_coles_path"]
        receipt = entry["dixon_coles_publication_evidence"]
        assert receipt["commit"] == pushed
        assert receipt["published_utc"] == proof_time.isoformat()
        assert receipt["candidate_sha256"] == digest(archive / path)
    assert (
        forecast_archive.attach_dixon_coles(
            archive, dict(unavailable, reason_code="dixon_coles_failed"), RUN, DAYS[1]
        )
        == final["runs"][RUN]
    )
    assert all(
        (archive / name).read_bytes() == raw for name, raw in (old_files | formal_files).items()
    )
    attachment = archive / final["runs"][RUN]["forecasts"][DAYS[1]]["dixon_coles_path"]
    original = attachment.read_bytes()
    attachment.write_bytes(b"{}\n")
    with pytest.raises(ValueError, match="SHA256 不符"):
        forecast_archive.verify_forecasts(archive)
    attachment.write_bytes(original)
    wrong_path = f"forecasts/{DAYS[0]}/{RUN}/wrong-dixon-coles.json"
    attachment.rename(archive / wrong_path)
    original_path = attachment.relative_to(archive).as_posix()
    final["runs"][RUN]["forecasts"][DAYS[1]]["dixon_coles_path"] = wrong_path
    final["files"][wrong_path] = final["files"].pop(original_path)
    forecast_archive._write(archive / forecast_archive.MANIFEST, final)
    with pytest.raises(ValueError, match="旧模型后台附件路径"):
        forecast_archive.verify_forecasts(archive)


def test_formal_goal_receipts_reject_separately_published_files(tmp_path):
    archive = tmp_path / "archive"
    stage, run, _ = _stage_goal_run(tmp_path)
    forecast_archive.publish_forecasts(archive, stage, run)
    path = archive / run["forecasts"][DAYS[0]]["goal_pricing_path"]
    hidden = tmp_path / "delayed-goal.json"
    path.rename(hidden)
    prepare_remote(archive, PUBLISHED.isoformat())
    hidden.rename(path)
    commit_report(archive, (PUBLISHED + timedelta(minutes=1)).isoformat())
    index = archive / forecast_archive.MANIFEST
    original = index.read_bytes()
    with pytest.raises(ValueError, match="缺少同一发布提交的有效回执"):
        forecast_publication.confirm_publication(
            archive, published_ref=REF, clock=lambda: PUBLISHED + timedelta(minutes=2)
        )
    assert index.read_bytes() == original


def test_formal_goal_probability_mismatch_rolls_back_frozen_run(tmp_path):
    archive = tmp_path / "archive"
    old_stage, old_run = staged_run(tmp_path, "older")
    forecast_archive.publish_forecasts(archive, old_stage, old_run)
    before = {path: path.read_bytes() for path in archive.rglob("*") if path.is_file()}
    stage, run, _ = _stage_goal_run(tmp_path)
    path = stage / run["forecasts"][DAYS[0]]["goal_pricing_path"]
    document = json.loads(path.read_bytes())
    matrix = [[float(h == 0 and a == 1) for a in range(10)] for h in range(10)]
    document["predictions"][0].update(
        score_matrix=matrix,
        probabilities={"had": had(matrix), "crs": crs(matrix), "ttg": ttg(matrix), "hafu": None},
    )
    forecast_archive._write(path, document)
    with pytest.raises(ValueError, match="进球定价正式预测概率与附件不符"):
        forecast_archive.publish_forecasts(archive, stage, run)
    assert before == {path: path.read_bytes() for path in archive.rglob("*") if path.is_file()}


@pytest.mark.parametrize("problem", ["match", "cutoff", "before_formal", "bad_status", "model"])
def test_shadow_dixon_validates_scope_clock_status_and_model(tmp_path, problem):
    stage, run, documents = _stage_goal_run(tmp_path)
    entry = run["forecasts"][DAYS[0]]
    batch = load_batch(stage / entry["path"] / "forecast.json")
    document = copy.deepcopy(documents[DAYS[0]])
    if problem == "match":
        document["predictions"][0]["match_id"] = "jc:wrong-match"
    elif problem == "cutoff":
        document["as_of_utc"] = PUBLISHED.isoformat()
    elif problem == "before_formal":
        document["generated_utc"] = (PUBLISHED - timedelta(hours=2)).isoformat()
    elif problem == "bad_status":
        document.update(status="unavailable", reason_code="dixon_coles_failed")
    else:
        document["models"][0]["model_name"] = "goal-pricing"
    with pytest.raises(ValueError, match="旧模型后台"):
        forecast_archive.validate_dixon_coles(document, batch, RUN)
