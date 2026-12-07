"""End-to-end freeze and Release isolation with only checked-in feed fixtures."""
# ruff: noqa: F811

import hashlib
import json
import zipfile

import pytest

from test_cloud_predict import NOW, scheduled_archive  # noqa: F401
from test_stats_rows import LocalRelease
from zucai import cloud_predict, experimental_archive
from zucai.forecast_archive import verify_forecasts
from zucai.predict.experiments.global_rating_contract import RATING_NAME
from zucai.stats_release import ReleaseRejectedError


@pytest.mark.parametrize("failure", [None, "fit", "upload", "rejected", "restore", "rating_fit"])
def test_production_freezes_even_when_experiment_fails(
    scheduled_archive, tmp_path, monkeypatch, failure
):
    archive, params = scheduled_archive
    release = LocalRelease(tmp_path / "release")
    initial = release.root / "experiments-202611"
    initial.mkdir(parents=True)
    for i in range(701):
        (initial / f"existing-{i}").touch()
    summary = tmp_path / "experiment-summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    original = experimental_archive.freeze_parallel
    monkeypatch.setattr(cloud_predict, "_now", lambda: NOW)

    def fail(*args, **kwargs):
        raise OSError("synthetic failure")

    if failure == "fit":
        monkeypatch.setattr(experimental_archive, "compute", fail)
    elif failure == "upload":
        monkeypatch.setattr(release, "upload", fail)
    elif failure == "rejected":
        upload = release.upload

        def reject_checksums(tag, path):
            if path.name.startswith("SHA256SUMS"):
                raise ReleaseRejectedError(422, "offline rejection")
            return upload(tag, path)

        monkeypatch.setattr(release, "upload", reject_checksums)
    elif failure == "restore":
        monkeypatch.setattr(experimental_archive, "restore_rows", fail)
    elif failure == "rating_fit":
        from zucai.predict.experiments import global_rating_runtime

        monkeypatch.setattr(global_rating_runtime, "fit_and_forecast", fail)
    monkeypatch.setattr(
        experimental_archive,
        "freeze_parallel",
        lambda *a, **k: original(*a, **k, release_factory=lambda: release),
    )
    result = cloud_predict.run(archive, params, "parallel-offline")
    manifest = verify_forecasts(archive)
    assert result["forecasts"]["2026-11-04"]["predicted"] == 1
    frozen = {}
    for day, entry in result["forecasts"].items():
        path = archive / entry["experimental_path"]
        raw = path.read_bytes()
        assert hashlib.sha256(raw).hexdigest() == manifest["files"][entry["experimental_path"]]
        doc = json.loads(raw)
        assert doc["training_availability_mode"] == "backfill_replay"
        assert doc["target_availability_mode"] == "strict_capture_time"
        (rating,) = [r for r in doc["predictions"] if r["model_name"] == RATING_NAME]
        technical = [r for r in doc["predictions"] if r["model_name"] != RATING_NAME]
        assert all(r["p2_ready"] is False and r["model_probabilities"] is None for r in technical)
        assert all(r["fallback_reason"] for r in technical)
        assert rating["p2_ready"] is rating["bet_allowed"] is rating["paper_eligible"] is False
        if failure is None:
            assert rating["status"] == "predicted"
        else:
            assert rating["model_probabilities"] is None and "failed" in rating["fallback_reason"]
        if failure == "rejected":
            assert rating["fallback_reason"] == "experiment_archive_failed:release_rejected"
        if failure in ("fit", "upload", "restore"):
            assert all(
                r["fallback_reason"] == "already_started" or "failed" in r["fallback_reason"]
                for r in technical
            )
        frozen[day] = raw
        parlay_path = entry["parlay_path"]
        parlay_raw = (archive / parlay_path).read_bytes()
        assert hashlib.sha256(parlay_raw).hexdigest() == manifest["files"][parlay_path]
        parlay = json.loads(parlay_raw)
        assert parlay["groups"] == []  # Fixture has no usable injury snapshot; never invent it.
        assert parlay["bet_allowed"] is False
        if failure == "restore":
            absences = json.loads((archive / entry["absences_path"]).read_bytes())
            assert absences["matches"]
            for record in absences["matches"].values():
                for side in ("home", "away"):
                    assert record[side]["reason_code"] == "rows_restore_failed"
                    assert record[side]["missing_n"] is None
    if failure in (None, "rating_fit"):
        asset = result["experimental_release"]["asset"]
        assert asset["tag"] == "experiments-202611-2"
        assert result["experimental_release"]["checksum_asset"]["tag"] == asset["tag"]
        assert "`experiments-202611-2` 已用 2 / 1000" in summary.read_text()
        with zipfile.ZipFile(release.root / asset["tag"] / asset["name"]) as bundle:
            assert "training.json" in bundle.namelist()
            assert (RATING_NAME in bundle.read("training.json").decode()) == (failure is None)
            for day, raw in frozen.items():
                assert bundle.read(day + "/experimental.json") == raw
    else:
        assert "experimental_release" not in result
        if failure == "rejected":
            assert "`experiments-202611-2` 已用 1 / 1000" in summary.read_text()
    before = (archive / "forecast_manifest.json").read_bytes()
    with pytest.raises(ValueError, match="已存在"):
        cloud_predict.run(archive, params, "parallel-offline")
    assert (archive / "forecast_manifest.json").read_bytes() == before
    any_path = archive / next(iter(result["forecasts"].values()))["experimental_path"]
    any_path.write_bytes(any_path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="SHA256"):
        verify_forecasts(archive)
