"""Historical model selection may materialize pinned Git bytes in disposable outputs."""

import hashlib
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[1] / "scripts"
MODEL = "models/46172315042-1/英超.pkl"
TRAINING = "models/46172315042-1/英超.train.json"
SOURCE = {MODEL: b"fixture model bytes\x00", TRAINING: b'{"fixture":"frozen training"}\n'}
MATCH = {"source": "jc", "league": "英超"}


def script(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


@pytest.fixture
def pinned(tmp_path):
    archive = tmp_path / "archive"
    model = archive / MODEL
    model.parent.mkdir(parents=True)
    for name, body in SOURCE.items():
        (archive / name).write_bytes(body)
    hashes = {name: hashlib.sha256(body).hexdigest() for name, body in SOURCE.items()}
    entry = {
        "status": "trained",
        "model_path": MODEL,
        "training_json_path": TRAINING,
        "sha256": hashes[MODEL],
    }
    (archive / "models/latest.json").write_text(json.dumps({"models": {"英超": entry}}))
    (archive / "forecast_manifest.json").write_text(
        json.dumps({"files": hashes, "runs": {"46172315042-1": {"leagues": {"英超": entry}}}})
    )
    git(archive, "init", "--quiet")
    git(archive, "add", ".")
    git(
        archive,
        "-c",
        "user.name=Offline",
        "-c",
        "user.email=offline@example.invalid",
        "commit",
        "-qm",
        "seed",
    )
    return archive, git(archive, "rev-parse", "HEAD"), hashes


def _pretend_to_load(paths, as_of, *, sfc_only):
    assert sfc_only is True
    assert len(paths) == 1 and paths[0].read_bytes() == SOURCE[MODEL]
    return {("jc", "英超"): (object(), {}, None)}


def test_prematch_uses_the_same_pinned_model_after_worktree_pruning(tmp_path, pinned, monkeypatch):
    archive, commit, hashes = pinned
    module = script("prematch_trial_prepare")
    monkeypatch.setattr(module, "MODEL_SNAPSHOT", commit)
    monkeypatch.setattr(module, "_models", _pretend_to_load)
    before, before_sha = module.frozen_model(archive, MATCH)
    assert before == archive / MODEL
    for name in SOURCE:
        (archive / name).unlink()
    # Make the live pointer unusable to enforce selection from the pinned snapshot.
    (archive / "models/latest.json").write_text('{"models": {}}')
    work = tmp_path / "trial"
    after, after_sha = module.frozen_model(archive, MATCH, work=work)
    assert before_sha == after_sha == hashes[MODEL]
    assert after == work / MODEL and after.read_bytes() == SOURCE[MODEL]
    assert not (work / TRAINING).exists()
    assert all(not (archive / name).exists() for name in SOURCE)


def test_prematch_rejects_tampered_retained_model_instead_of_falling_back(
    tmp_path, pinned, monkeypatch
):
    archive, commit, _ = pinned
    module = script("prematch_trial_prepare")
    monkeypatch.setattr(module, "MODEL_SNAPSHOT", commit)
    monkeypatch.setattr(module, "_models", _pretend_to_load)
    (archive / MODEL).write_bytes(b"altered retained bytes")
    work = tmp_path / "trial"
    with pytest.raises(ValueError, match="冻结文件哈希不符"):
        module.frozen_model(archive, MATCH, work=work)
    assert not work.exists()


def test_t57_can_supply_only_the_legacy_comparison_with_checked_models(
    tmp_path, pinned, monkeypatch
):
    archive, commit, hashes = pinned
    module = script("verify-t57-publication-history")
    monkeypatch.setattr(module, "COMMIT", commit)
    for name in SOURCE:
        (archive / name).unlink()
    work = tmp_path / "legacy"
    module.restore_legacy_models(archive, work, hashes)
    assert all((work / name).read_bytes() == body for name, body in SOURCE.items())
    assert all(not (archive / name).exists() for name in SOURCE)
    with pytest.raises(ValueError, match="冻结模型哈希不符"):
        module.restore_legacy_models(archive, tmp_path / "wrong", {MODEL: "f" * 64})
