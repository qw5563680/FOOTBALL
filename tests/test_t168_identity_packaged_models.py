"""Keep the identity replay's frozen evidence complete after model packaging."""

import json
import shutil
import sys

import pytest

from test_forecast_archive import staged_run
from test_t68_daily_gate_entry import CUTOFF, ref
from test_t68_daily_gate_entry import bundle as bundle
from test_t68_evidence_generation import _seed_recent_originals
from test_t68_identity_archive_entry import archive as frozen_archive  # noqa: F401
from test_t68_identity_archive_entry import seal
from test_t168_pinned_model_scripts import script
from zucai.cloud_feeds import digest
from zucai.forecast_archive import publish_forecasts
from zucai.identity_daily_gate import build_register
from zucai.identity_gate_evidence_gen import generate
from zucai.model_packages import INDEX, make_package, model_file_groups, write_packages
from zucai.stats_release import descriptor


@pytest.fixture
def packaged_gate(bundle):  # noqa: F811
    archive, root, _ = bundle
    _seed_recent_originals(archive, root)
    for run_id in ("10-1", "11-1"):
        stage, run = staged_run(root / "model-staging", run_id)
        manifest = publish_forecasts(archive, stage, run)
    groups = model_file_groups(manifest)
    entries = {}
    for run_id, files in groups.items():
        package = make_package(archive, run_id, files, root / f"models-{run_id}.zip")
        entries[run_id] = {
            **descriptor("models-202611-2", package),
            "run_id": run_id,
            "files": files,
            "packaged_at_utc": CUTOFF,
            "packaged_run": "12-1",
        }
    write_packages(archive, entries)
    shutil.rmtree(archive / "models/10-1")
    seal(archive)
    out = root / "generated"
    return archive, out, generate(archive, "98", cutoff=CUTOFF, run_id="gen-1", out_root=out)


def _register(archive, out, evidence):
    return build_register(
        archive, CUTOFF, codes=["98"], evidence={"98": evidence}, evidence_root=out
    )["leagues"][0]


def test_identity_exports_and_verifies_retained_models_and_package_index(packaged_gate):
    archive, out, evidence = packaged_gate
    for key, path in (
        ("before_repeat", "repeat-before"),
        ("after_repeat", "repeat-after"),
        ("restored", "restored-export"),
    ):
        folder = out / "98" / path
        assert (folder / INDEX).read_bytes() == (archive / INDEX).read_bytes()
        assert not (folder / "models/10-1").exists()
        snapshot = json.loads((out / evidence["persistence"][key]["path"]).read_bytes())
        inventory = snapshot["immutable_sha256"]
        assert inventory[INDEX] == digest(archive / INDEX)
        assert inventory["models/11-1/英超.pkl"] == digest(archive / "models/11-1/英超.pkl")
        assert all(not name.startswith("models/10-1/") for name in inventory)
    result = _register(archive, out, evidence)
    assert result["status"] == "ready_for_review", result["evidence"]


@pytest.mark.parametrize("damage", ["index", "retained"])
def test_identity_rejects_changed_package_proof_even_after_resealing_export(packaged_gate, damage):
    archive, out, evidence = packaged_gate
    stored = evidence["persistence"]["restored_manifest"]
    manifest_path = out / stored["path"]
    folder = manifest_path.parent
    manifest = json.loads(manifest_path.read_bytes())
    if damage == "index":
        path = folder / INDEX
        index = json.loads(path.read_bytes())
        index["packages"]["10-1"]["packaged_run"] = "99-1"
        path.unlink()  # The other exports and the source have their own retained inode link.
        path.write_text(json.dumps(index, ensure_ascii=False))
        manifest["files"][INDEX] = digest(path)
    else:
        relative = "models/11-1/英超.pkl"
        (folder / relative).unlink()
        del manifest["files"][relative]
    manifest_path.unlink()
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False))
    stored.update(ref(out, manifest_path))
    result = _register(archive, out, evidence)
    assert "persistence" in result["missing_evidence"]


def test_t55_entry_verifies_an_archive_with_a_pruned_model_run(packaged_gate, monkeypatch):
    archive, out, _ = packaged_gate
    summary = archive / "scoreboard/summary.json"
    summary.parent.mkdir(exist_ok=True)
    summary.write_text(json.dumps({"as_of_utc": CUTOFF}))
    module = script("verify-t55-archive")

    class PublicationLookupReached(Exception):
        pass

    def publication(root, manifest, *, repository):
        assert root == repository == archive
        assert "models/10-1/英超.pkl" in manifest["files"]
        assert not (root / "models/10-1").exists()
        raise PublicationLookupReached

    monkeypatch.setattr(module, "publication_times", publication)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "verify-t55-archive.py",
            "--archive",
            str(archive),
            "--git-repository",
            str(archive),
            "--output",
            str(out / "t55"),
        ],
    )
    with pytest.raises(PublicationLookupReached):
        module.main()
