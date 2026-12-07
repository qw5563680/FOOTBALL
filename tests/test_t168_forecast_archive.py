"""The default model reader trusts only exact indexes for absent bytes."""

import hashlib
import json
import shutil

import pytest

from test_forecast_archive import staged_run
from test_t63_source_version_archive import attach, prepared
from test_t168_model_package_command import NOW, Release
from zucai.forecast_archive import (
    MANIFEST,
    publish_forecasts,
    verify_forecast_run,
    verify_forecasts,
)
from zucai.model_package_command import collect_models, restore_model, verify_downloads
from zucai.model_packages import INDEX


@pytest.fixture
def packaged(tmp_path):
    archive, stage, run, outcomes, documents = prepared(tmp_path)
    attach(archive, stage, run, outcomes, documents)
    stage, latest = staged_run(tmp_path / "stages", "2-1")
    publish_forecasts(archive, stage, latest)
    release = Release(tmp_path / "release")
    collect_models(archive, release, "2-1", clock=lambda: NOW)
    return archive, release, outcomes["英超"]


def test_pruned_source_candidate_verifies_locally_and_on_download(packaged, tmp_path):
    archive, release, result = packaged
    manifest = (archive / MANIFEST).read_bytes()
    shutil.rmtree(archive / "models/source-run")
    assert verify_forecasts(archive) == json.loads(manifest)
    assert verify_downloads(archive, release, ["source-run"]) == ["source-run"]
    restored = restore_model(archive, tmp_path / "restored", release, "source-run")
    assert (
        hashlib.sha256((restored / "英超.source-expanded.pkl").read_bytes()).hexdigest()
        == (result["sha256"])
    )
    assert (archive / MANIFEST).read_bytes() == manifest
    with pytest.raises(ValueError, match="SHA256"):
        verify_forecast_run(archive, json.loads(manifest), "source-run")


@pytest.mark.parametrize(
    "case", ["fewer_files", "wrong_hash", "no_index_for_run", "missing_latest"]
)
def test_default_verifier_refuses_corrupt_or_incomplete_package_evidence(packaged, case):
    archive, _, _ = packaged
    index_path = archive / INDEX
    stored = json.loads(index_path.read_bytes())
    entries = stored["packages"]
    if case == "missing_latest":
        (archive / "models/2-1/英超.pkl").unlink()
        with pytest.raises(ValueError, match="最新模型"):
            verify_forecasts(archive)
        return
    shutil.rmtree(archive / "models/source-run")
    files = entries["source-run"]["files"]
    if case == "fewer_files":
        files.pop("英超.source-expanded.pkl")
    elif case == "wrong_hash":
        files["英超.source-expanded.pkl"] = "a" * 64
    else:
        entries.pop("source-run")
    index_path.write_text(json.dumps(stored), encoding="utf-8")
    with pytest.raises(ValueError, match="SHA256|预测清单"):
        verify_forecasts(archive)


def test_partial_retained_source_still_checks_present_training_content(packaged):
    archive, _, result = packaged
    (archive / result["model_path"]).unlink()
    assert verify_forecasts(archive)

    path = archive / result["training_json_path"]
    document = json.loads(path.read_bytes())
    document["training_database_sha256"] = "c" * 64
    path.write_text(json.dumps(document), encoding="utf-8")
    new_digest = hashlib.sha256(path.read_bytes()).hexdigest()
    fixture_manifest = json.loads((archive / MANIFEST).read_bytes())
    fixture_manifest["files"][result["training_json_path"]] = new_digest
    (archive / MANIFEST).write_text(json.dumps(fixture_manifest), encoding="utf-8")
    stored = json.loads((archive / INDEX).read_bytes())
    stored["packages"]["source-run"]["files"][path.name] = new_digest
    (archive / INDEX).write_text(json.dumps(stored), encoding="utf-8")
    with pytest.raises(ValueError, match="来源候选训练 JSON 与本次训练库不符"):
        verify_forecasts(archive)
