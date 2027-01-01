"""Offline rehearsal of both formal pointers against the same frozen feed snapshot."""

import json
import subprocess
from datetime import timedelta
from shutil import copytree

import pytest

from sfc_publication_support import commit_report, prepare_remote
from test_cloud_predict import NOW, scheduled_archive  # noqa: F401
from test_stats_rows import LocalRelease
from test_t147_goal_pricing_publication import _add_release_technical_rows
from zucai import (
    cloud_predict,
    daily_digest,
    experimental_archive,
    forecast_archive,
    forecast_publication,
)
from zucai.forecast_coverage import read_coverage
from zucai.report.render import load_batch


def _run(archive, params, run_id, state, release, *, goal=True):
    return cloud_predict.run(
        archive,
        params,
        run_id,
        production_state=state,
        formal_model="goal-pricing:t142-v1" if goal else "dixon-coles",
        technical_cache=release.root,
    )


def _batch(archive, entry):
    return load_batch(archive / entry["path"] / "forecast.json")


def _confirm(archive, at):
    commit_report(archive, (at - timedelta(seconds=1)).isoformat())
    forecast_publication.confirm_publication(archive, clock=lambda: at)
    commit_report(archive, at.isoformat())


def test_real_technical_worker_then_published_legacy_and_revert(
    scheduled_archive,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    archive, params = scheduled_archive
    state = tmp_path / "production-state"
    release = LocalRelease(tmp_path / "release")
    _add_release_technical_rows(archive, tmp_path, release)
    pristine = tmp_path / "pristine"
    copytree(archive, pristine)
    prepare_remote(archive, (NOW - timedelta(minutes=2)).isoformat())
    prepare_remote(pristine, (NOW - timedelta(minutes=2)).isoformat())
    monkeypatch.setattr(cloud_predict, "_now", lambda: NOW)
    original = cloud_predict._goal_worker

    def clocked_worker(directory, request, timeout):
        request["generated_utc"] = NOW.isoformat()
        return original(directory, request, timeout)

    monkeypatch.setattr(cloud_predict, "_goal_worker", clocked_worker)
    legacy_state = tmp_path / "legacy-state"
    legacy = _run(pristine, params, "legacy", legacy_state, release, goal=False)
    trainer = cloud_predict.train

    def no_training(**_):
        pytest.fail("Dixon-Coles trained before goal-pricing publication")

    monkeypatch.setattr(cloud_predict, "train", no_training)
    goal = _run(archive, params, "switched", state, release)
    assert goal["formal_model"] == "goal-pricing"
    assert goal["formal_model_version"] == "t142-v1"
    assert not goal["leagues"]
    assert len(goal["forecasts"]) == 2
    assert read_coverage(archive, goal) is not None
    frozen_db = (state / "zucai.db").read_bytes()
    frozen_output = {}
    for day, entry in goal["forecasts"].items():
        output = _batch(archive, entry)
        attached = json.loads((archive / entry["goal_pricing_path"]).read_bytes())
        assert attached["technical_rows"]["match_stats"] == 48
        assert attached["technical_training_matches"] == 24
        assert output["formal_model"] == "goal-pricing"
        for formal, candidate in zip(output["predictions"], attached["predictions"], strict=True):
            if formal["status"] == "predicted":
                assert formal["model_probabilities"] == candidate["probabilities"]["had"]
                assert formal["score_matrix"] == candidate["score_matrix"]
                assert not formal["p2_ready"] and not formal["paper_eligible"]
        frozen_output[day] = (archive / entry["path"] / "forecast.json").read_bytes()

    with pytest.raises(ValueError, match="有效发布回执"):
        cloud_predict.run_dixon_coles(archive, "switched", state, params=params)
    published = NOW + timedelta(seconds=2)
    _confirm(archive, published)
    assert all(
        entry["publication_evidence"]["commit"]
        == entry["goal_pricing_publication_evidence"]["commit"]
        for entry in forecast_archive.verify_forecasts(archive)["runs"]["switched"][
            "forecasts"
        ].values()
    )
    monkeypatch.setattr(cloud_predict, "_now", lambda: published + timedelta(seconds=1))
    monkeypatch.setattr(cloud_predict, "train", trainer)
    shadow = cloud_predict.run_dixon_coles(archive, "switched", state, params=params)
    for day, entry in shadow["forecasts"].items():
        evidence = json.loads((archive / entry["dixon_coles_path"]).read_bytes())
        assert evidence["status"] == "complete"
        assert evidence["models"] == _batch(pristine, legacy["forecasts"][day])["models"]
        assert evidence["predictions"] == _batch(pristine, legacy["forecasts"][day])["predictions"]
        assert (archive / entry["path"] / "forecast.json").read_bytes() == frozen_output[day]
    before_shadow_receipt = published + timedelta(seconds=2)
    commit_report(archive, before_shadow_receipt.isoformat())
    forecast_publication.confirm_publication(
        archive, dixon_coles_run="switched", clock=lambda: before_shadow_receipt
    )
    commit_report(archive, (before_shadow_receipt + timedelta(seconds=1)).isoformat())
    assert (state / "zucai.db").read_bytes() == frozen_db
    for day, entry in shadow["forecasts"].items():
        manifest = forecast_archive.verify_forecasts(archive)
        current = manifest["runs"]["switched"]["forecasts"][day]
        assert (
            current["dixon_coles_publication_evidence"]["candidate_path"]
            == entry["dixon_coles_path"]
        )

    experiments_clock = before_shadow_receipt + timedelta(seconds=2)
    monkeypatch.setattr(cloud_predict, "_now", lambda: experiments_clock)
    freeze = experimental_archive.freeze_parallel

    def offline_experiments(*args, **kwargs):
        return freeze(*args, **kwargs, release_factory=lambda: release)

    monkeypatch.setattr(experimental_archive, "freeze_parallel", offline_experiments)
    old_experiments = cloud_predict.run_experiments(pristine, params, "legacy", legacy_state)
    new_experiments = cloud_predict.run_experiments(archive, params, "switched", state)
    assert old_experiments["experimental_release"] and new_experiments["experimental_release"]
    for day, entry in new_experiments["forecasts"].items():
        old_entry = old_experiments["forecasts"][day]
        legacy_result = json.loads((pristine / old_entry["experimental_path"]).read_bytes())
        switched_result = json.loads((archive / entry["experimental_path"]).read_bytes())
        legacy_result["batch_id"] = switched_result["batch_id"]
        assert switched_result == legacy_result
    assert new_experiments["source_version_status"]["status"] == "complete"

    monkeypatch.setattr(cloud_predict, "_now", lambda: NOW)
    reverted = _run(archive, params, "reverted", tmp_path / "reverted", release, goal=False)
    for day, entry in reverted["forecasts"].items():
        comparison = _batch(pristine, legacy["forecasts"][day])
        observed = _batch(archive, entry)
        comparison["batch_id"] = observed["batch_id"]
        assert observed == comparison
    print("同一输入：旧模型正式 → 新模型正式 → 旧模型正式；后台旧模型逐场等于原旧模型。")


@pytest.mark.parametrize(
    "mode,reason",
    [
        ("missing_shard", "technical_restore_failed"),
        ("bad_hash", "technical_data_invalid"),
        ("bad_count", "technical_data_invalid"),
        ("crash", "goal_pricing_failed"),
        ("no_transfers", "goal_pricing_transfers_missing"),
        ("timeout", "goal_pricing_timeout"),
    ],
)
def test_whole_batch_falls_back_after_formal_worker_failure(
    scheduled_archive,  # noqa: F811
    tmp_path,
    monkeypatch,
    mode,
    reason,
):
    from zucai.cloud_feeds import digest
    from zucai.stats_archive import ROWS_MANIFEST

    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    archive, params = scheduled_archive
    release = LocalRelease(tmp_path / "release")
    _add_release_technical_rows(archive, tmp_path, release)
    path = archive / ROWS_MANIFEST
    manifest = json.loads(path.read_bytes())
    descriptor = manifest["row_shards"][0]
    assets = (
        release.root / descriptor["tag"] / descriptor["name"],
        release.root / (descriptor["sha256"] + ".jsonl.zst"),
    )
    for shard in assets:
        if mode == "missing_shard":
            shard.unlink(missing_ok=True)
        if mode == "bad_hash" and shard.is_file():
            shard.write_bytes(shard.read_bytes() + b"bad")
    if mode == "bad_count":
        manifest["counts"]["match_stats"] += 1
        manifest["snapshot"]["counts"]["match_stats"] += 1
        descriptor["counts"]["match_stats"] += 1
        descriptor["rows"] += 1
        path.write_text(json.dumps(manifest), encoding="utf-8")
        path = archive / "feed_manifest.json"
        portable = json.loads(path.read_bytes())
        portable["files"][ROWS_MANIFEST] = digest(archive / ROWS_MANIFEST)
        portable["technical_data"] = manifest
        path.write_text(json.dumps(portable), encoding="utf-8")
    prepare_remote(archive, (NOW - timedelta(minutes=1)).isoformat())
    if mode in {"crash", "no_transfers", "timeout"}:

        def broken_worker(*_):
            if mode == "no_transfers":
                return dict(reason_code=reason)
            if mode == "crash":
                raise subprocess.CalledProcessError(2, "worker")
            raise subprocess.TimeoutExpired("worker", 0.01)

        monkeypatch.setattr(cloud_predict, "_goal_worker", broken_worker)
    monkeypatch.setattr(cloud_predict, "_now", lambda: NOW)
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    run = _run(archive, params, "fallback", tmp_path / "production-state", release)
    assert run["formal_model"] == "dixon-coles" and run["formal_model_version"] is None
    assert run["formal_fallback_reason"] == reason
    assert all(
        _batch(archive, entry)["formal_fallback_reason"] == reason
        and _batch(archive, entry)["formal_model"] == "dixon-coles"
        and "goal_pricing_path" not in entry
        for entry in run["forecasts"].values()
    )
    assert f"`{reason}`），正式预测由旧模型出。" in summary.read_text()
    if mode == "timeout":
        _confirm(archive, NOW + timedelta(seconds=2))
        path = daily_digest.generate(
            archive, tmp_path / "digest", run_id="fallback", now=NOW + timedelta(seconds=3)
        )
        assert f"`{reason}`），正式预测由旧模型出。" in "\n".join(
            path.read_text().splitlines()[:10]
        )
        manifest = forecast_archive.verify_forecasts(archive)
        assert all(
            entry["publication_evidence"]
            for entry in manifest["runs"]["fallback"]["forecasts"].values()
        )
    print(f"{mode}: {reason} → dixon-coles")


def test_invalid_tracked_pointer_keeps_predictions_running_and_discloses_issue(
    scheduled_archive,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    from zucai import formal_model

    archive, params = scheduled_archive
    pointer = tmp_path / "malformed-pointer.json"
    pointer.write_text('{"formal": "unsupported"}', encoding="utf-8")
    monkeypatch.setattr(formal_model, "FORMAL_MODEL_PATH", pointer)
    monkeypatch.setattr(cloud_predict, "_now", lambda: NOW)
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    run = cloud_predict.run(
        archive, params, "bad-pointer", production_state=tmp_path / "production-state"
    )
    assert run["formal_model"] == "dixon-coles"
    assert run["formal_configuration_error"] == "formal_model_pointer_invalid"
    assert sum(entry["predicted"] for entry in run["forecasts"].values()) == 2
    assert "正式模型指针无效（formal_model_pointer_invalid）" in summary.read_text()
