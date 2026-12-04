"""Offline web facts attachment integrity and post-push publication."""

import json
from datetime import datetime, timedelta

import pytest

from sfc_publication_support import commit_report, prepare_remote
from test_forecast_archive import staged_run
from zucai import forecast_archive, forecast_publication
from zucai.cloud_feeds import digest

DAY = "2026-11-03"
RUN = "offline-t146"


@pytest.fixture
def forecast_with_web_window(tmp_path):
    archive = tmp_path / "archive"
    stage, run = staged_run(tmp_path / "staging", RUN)
    forecast_archive.publish_forecasts(archive, stage, run)
    batch = run["forecasts"][DAY]
    generated = datetime.fromisoformat(batch["generated_utc"]) + timedelta(minutes=2)
    document = dict(
        schema_version=1,
        batch_id=batch["batch_id"],
        run_id=RUN,
        as_of_utc=batch["generated_utc"],
        generated_utc=generated.isoformat(),
        enabled_at_utc=None,
        matches={},
    )
    return archive, document, generated


def test_web_facts_path_and_hash_are_frozen_once(forecast_with_web_window):
    archive, document, generated = forecast_with_web_window
    old = forecast_archive.verify_forecasts(archive, require_web_facts_receipts=True)
    frozen = {name: (archive / name).read_bytes() for name in old["files"]}
    run = forecast_archive.attach_web_facts(archive, document, RUN, DAY)
    entry = run["forecasts"][DAY]
    assert entry["web_facts_path"] == f"forecasts/{DAY}/{RUN}/web_facts.json"
    path = archive / entry["web_facts_path"]
    original = path.read_bytes()
    manifest = forecast_archive.verify_forecasts(archive)
    assert manifest["files"][entry["web_facts_path"]] == digest(path)
    assert json.loads(original) == document
    assert all((archive / name).read_bytes() == raw for name, raw in frozen.items())
    later = dict(document, generated_utc=(generated + timedelta(minutes=1)).isoformat())
    assert forecast_archive.attach_web_facts(archive, later, RUN, DAY) == run
    assert path.read_bytes() == original
    assert forecast_archive.verify_forecasts(archive) == manifest


@pytest.mark.parametrize("tamper", ["location", "bytes"])
def test_web_facts_integrity_rejects_moved_or_modified_attachment(forecast_with_web_window, tamper):
    archive, document, _ = forecast_with_web_window
    forecast_archive.attach_web_facts(archive, document, RUN, DAY)
    manifest = forecast_archive.verify_forecasts(archive)
    entry = manifest["runs"][RUN]["forecasts"][DAY]
    original = entry["web_facts_path"]
    if tamper == "location":
        other = f"forecasts/2026-11-04/{RUN}/web_facts.json"
        (archive / original).rename(archive / other)
        entry["web_facts_path"] = other
        manifest["files"][other] = manifest["files"].pop(original)
        forecast_archive._write(archive / forecast_archive.MANIFEST, manifest)
        message = "联网记录清单路径"
    else:
        (archive / original).write_bytes(b"{}\n")
        message = "SHA256 不符"
    with pytest.raises(ValueError, match=message):
        forecast_archive.verify_forecasts(archive)


def test_web_facts_needs_a_post_push_receipt_after_attachment_generation(forecast_with_web_window):
    archive, document, generated = forecast_with_web_window
    early = generated - timedelta(minutes=1)
    later = generated + timedelta(minutes=1)
    prepare_remote(archive, early.isoformat())
    run = forecast_archive.attach_web_facts(archive, document, RUN, DAY)
    path = run["forecasts"][DAY]["web_facts_path"]
    manifest = forecast_archive.verify_forecasts(archive)
    assert path not in forecast_publication.publication_times(archive, manifest)
    with pytest.raises(ValueError, match="缺少有效发布回执"):
        forecast_archive.verify_forecasts(archive, require_web_facts_receipts=True)

    assert path not in forecast_publication.confirm_publication(archive, clock=lambda: later)
    published_commit = commit_report(archive, generated.isoformat())
    assert path not in forecast_publication.confirm_publication(archive, clock=lambda: early)
    assert forecast_publication.confirm_publication(archive, clock=lambda: later) == [path]
    manifest = forecast_archive.verify_forecasts(archive, require_web_facts_receipts=True)
    receipt = forecast_publication.publication_times(archive, manifest)[path]
    assert receipt["commit"] == published_commit
    assert receipt["candidate_sha256"] == digest(archive / path)
    assert receipt["published_utc"] == later.isoformat()

    entry = manifest["runs"][RUN]["forecasts"][DAY]
    entry["web_facts_published_utc"] = early.isoformat()
    entry["web_facts_publication_evidence"]["published_utc"] = early.isoformat()
    forecast_archive._write(archive / forecast_archive.MANIFEST, manifest)
    assert path not in forecast_publication.publication_times(archive, manifest)
    with pytest.raises(ValueError, match="缺少有效发布回执"):
        forecast_archive.verify_forecasts(archive, require_web_facts_receipts=True)


def test_web_facts_registration_failure_preserves_old_bytes(forecast_with_web_window, monkeypatch):
    archive, document, _ = forecast_with_web_window
    original = forecast_archive.verify_forecasts(archive)
    frozen = {p: p.read_bytes() for p in archive.rglob("*") if p.is_file()}
    write = forecast_archive._atomic_write

    def fail_after_registration(path, raw):
        write(path, raw)
        if "web_facts_path" in json.loads(raw)["runs"][RUN]["forecasts"][DAY]:
            raise OSError("offline manifest replacement failure")

    monkeypatch.setattr(forecast_archive, "_atomic_write", fail_after_registration)
    with pytest.raises(OSError, match="offline manifest replacement failure"):
        forecast_archive.attach_web_facts(archive, document, RUN, DAY)
    assert {p: p.read_bytes() for p in archive.rglob("*") if p.is_file()} == frozen
    assert forecast_archive.verify_forecasts(archive) == original
