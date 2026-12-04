"""Replay the shared absence evidence path with offline forecast archives."""

import hashlib
import json
import re
import shutil
from datetime import timedelta
from pathlib import Path

import pytest

import test_parlay_archive
from forecast_publication_support import confirm_fixture
from test_parlay_archive import DAY, RUN, STAMP
from test_parlay_archive import archive_setup as archive_setup
from test_t112_digest_absences import _web
from zucai import absences, cloud_predict, forecast_archive, forecast_publication
from zucai.digest_absences import section
from zucai.report.render import load_batch
from zucai.scoreboard.score import instant

ENABLED = instant("2026-11-06T01:00:00Z")
MATCHES = ("jc:146001", "jc:146002", "jc:146003")
PROTECTED = {"forecast.json", "experimental.json", "absences.json"}


@pytest.fixture
def jc_archive(tmp_path, monkeypatch, request):
    # Derive three genuine-looking JC identifiers from the existing synthetic archive fixture.
    root = tmp_path / "jc-fixtures"
    root.mkdir()
    source = (test_parlay_archive.FIX / "input.json").read_text(encoding="utf-8")
    sample = json.loads(re.sub(r"jc:t45-([0-9]+)", r"jc:14600\1", source))
    sample["batch"]["predictions"] = sample["batch"]["predictions"][:3]
    scope = getattr(request, "param", None)
    if scope == "sfc_only":
        sample["batch"]["input"]["scope"] = scope
    elif scope == "mixed":
        sample["batch"]["predictions"][-1]["sfc_only"] = True
    (root / "input.json").write_text(json.dumps(sample, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(test_parlay_archive, "FIX", root)
    monkeypatch.setattr(cloud_predict, "_now", lambda: instant(STAMP))
    publish = test_parlay_archive.publish_forecasts

    def publish_test_run(archive, stage, run):
        if scope != "legacy":
            run["web_facts_enabled_at_utc"] = None if scope == "disabled" else ENABLED.isoformat()
        return publish(archive, stage, run)

    with monkeypatch.context() as setup:
        setup.setattr(test_parlay_archive, "publish_forecasts", publish_test_run)
        return request.getfixturevalue("archive_setup")


def _batch(archive):
    run = forecast_archive.verify_forecasts(archive)["runs"][RUN]
    return load_batch(archive / run["forecasts"][DAY]["path"] / "forecast.json")


def _freeze_attachments(archive, database):
    manifest = forecast_archive.verify_forecasts(archive)
    run = manifest["runs"][RUN]
    batches = [
        load_batch(archive / entry["path"] / "forecast.json") for entry in run["forecasts"].values()
    ]
    return cloud_predict._freeze_injury_attachments(archive, database, run, batches, {})


def _web_path(match_id, run_id):
    return f"web_research/facts/{DAY}/{match_id.replace(':', '-')}/{run_id}.json"


def _web_file(archive, row, collected, run_id, *, kickoff=None):
    collected, match_id = collected.isoformat(), row["match_id"]
    document = _web(
        match_id=match_id,
        run_id=run_id,
        collected_utc=collected,
        kickoff_utc=kickoff or row["kickoff_utc"],
    )
    for record in document["away"]["records"]:
        record.update(match_id=match_id, run_id=run_id, collected_utc=collected)
        if record["source_date"] is not None:
            record["source_date"] = DAY
    path = _web_path(match_id, run_id)
    target = archive / path
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(document, ensure_ascii=False).encode()
    target.write_bytes(payload)
    return {
        "path": path,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "run_id": run_id,
        "collected_utc": collected,
        "status": document["status"],
    }


def _protected(archive):
    return {
        path.relative_to(archive): path.read_bytes()
        for path in (archive / "forecasts").rglob("*.json")
        if path.name in PROTECTED
    }


def test_batch_records_latest_visible_web_evidence_and_matches_digest(
    jc_archive, monkeypatch, tmp_path
):
    archive, database, _ = jc_archive
    monkeypatch.setattr(absences, "web_enable_time", lambda: None)
    control = tmp_path / "archive-no-web-records"
    shutil.copytree(archive, control)
    batch = _batch(archive)
    first, second, third = batch["predictions"]
    cutoff = instant(batch["as_of_utc"])
    _web_file(archive, first, cutoff - timedelta(minutes=40), "early-1")
    selected = _web_file(archive, first, cutoff - timedelta(minutes=20), "recent-1")
    _web_file(archive, first, cutoff, "at-cutoff-1")
    _web_file(archive, first, ENABLED, "at-enable-1")
    shifted = instant(first["kickoff_utc"]) + timedelta(minutes=10)
    _web_file(
        archive, first, cutoff - timedelta(minutes=5), "shifted-1", kickoff=shifted.isoformat()
    )
    _web_file(archive, second, cutoff + timedelta(minutes=10), "late-2")
    raw_path = archive / _web_path(third["match_id"], "raw-only.raw")
    raw_path.parent.mkdir(parents=True)
    raw_path.write_text("{}", encoding="utf-8")

    _freeze_attachments(control, database)
    run = _freeze_attachments(archive, database)
    assert _protected(archive) == _protected(control)
    entry = run["forecasts"][DAY]
    attachment = archive / entry["web_facts_path"]
    assert json.loads(attachment.read_bytes()) == {
        "schema_version": 1,
        "batch_id": batch["batch_id"],
        "run_id": RUN,
        "as_of_utc": cutoff.isoformat(),
        "generated_utc": STAMP,
        "enabled_at_utc": ENABLED.isoformat(),
        "matches": {
            MATCHES[0]: selected,
            MATCHES[1]: {"reason": "有联网记录但截点前无可用版本"},
            MATCHES[2]: {"reason": "这场没有任何联网记录"},
        },
    }

    confirm_fixture(archive, published=STAMP, only_unpublished=True)
    manifest = forecast_archive.verify_forecasts(archive)
    publications = forecast_publication.publication_times(archive, manifest)
    forecast_path = f"{entry['path']}/forecast.json"
    lines, hashes = section(
        archive,
        instant(STAMP),
        manifest=manifest,
        publications=publications,
        latest={
            row["match_id"]: dict(
                row,
                forecast_path=forecast_path,
                as_of_utc=batch["as_of_utc"],
                batch_id=batch["batch_id"],
            )
            for row in batch["predictions"]
        },
        planned_days=[DAY],
        web_enabled_at=ENABLED,
    )
    assert "Away A" in "\n".join(lines)
    assert {path: sha for path, sha in hashes.items() if path.startswith("web_research/")} == {
        selected["path"]: selected["sha256"]
    }


@pytest.mark.parametrize("jc_archive", ["disabled"], indirect=True)
def test_disabled_batch_records_reason_and_retry_keeps_original_bytes(jc_archive, monkeypatch):
    archive, database, _ = jc_archive
    batch = _batch(archive)
    _web_file(archive, batch["predictions"][0], instant("2026-11-06T01:30:00Z"), "visible-1")
    monkeypatch.setattr(absences, "web_enable_time", lambda: ENABLED)
    entry = _freeze_attachments(archive, database)["forecasts"][DAY]
    attachment = archive / entry["web_facts_path"]
    original = attachment.read_bytes()
    frozen = json.loads(original)
    assert frozen["enabled_at_utc"] is None
    assert frozen["matches"] == {match_id: {"reason": "每日开关没开"} for match_id in MATCHES}

    _web_file(archive, batch["predictions"][1], instant("2026-11-06T01:40:00Z"), "visible-2")
    _freeze_attachments(archive, database)
    assert attachment.read_bytes() == original


@pytest.mark.parametrize("jc_archive", ["mixed", "sfc_only"], indirect=True)
def test_facts_attachment_covers_only_jc_part_of_batch(jc_archive, monkeypatch):
    archive, database, _ = jc_archive
    monkeypatch.setattr(absences, "web_enable_time", lambda: ENABLED)
    batch = _batch(archive)
    _web_file(archive, batch["predictions"][-1], instant("2026-11-06T01:30:00Z"), "sfc-1")
    entry = _freeze_attachments(archive, database)["forecasts"][DAY]
    assert "absences_path" in entry
    if batch["input"].get("scope") == "sfc_only":
        assert "web_facts_path" not in entry
    else:
        attachment = json.loads((archive / entry["web_facts_path"]).read_bytes())
        assert set(attachment["matches"]) == set(MATCHES[:2])


@pytest.mark.parametrize("jc_archive", ["legacy"], indirect=True)
def test_legacy_run_is_not_backfilled_even_with_eligible_web_record(jc_archive, monkeypatch):
    archive, _, _ = jc_archive
    monkeypatch.setattr(absences, "web_enable_time", lambda: ENABLED)
    batch = _batch(archive)
    _web_file(archive, batch["predictions"][0], instant("2026-11-06T01:30:00Z"), "visible-1")
    manifest_path = archive / forecast_archive.MANIFEST
    before = manifest_path.read_bytes()
    run = forecast_archive.verify_forecasts(archive)["runs"][RUN]
    assert cloud_predict._freeze_web_facts_attachments(archive, run, [batch]) == run
    assert not list(archive.rglob("web_facts.json"))
    assert manifest_path.read_bytes() == before


def test_unreadable_web_directory_keeps_forecasts_and_other_attachments(
    jc_archive, monkeypatch, tmp_path, caplog
):
    archive, database, _ = jc_archive
    monkeypatch.setattr(absences, "web_enable_time", lambda: ENABLED)
    control = tmp_path / "archive-readable"
    shutil.copytree(archive, control)
    _freeze_attachments(control, database)
    protected = _protected(archive)
    directory = (archive / _web_path(MATCHES[0], "not-needed")).parent
    directory.mkdir(parents=True)
    original = Path.iterdir

    def unreadable(path):
        if path == directory:
            raise PermissionError("offline fixture directory failure")
        return original(path)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "iterdir", unreadable)
        run = _freeze_attachments(archive, database)

    entry = run["forecasts"][DAY]
    assert "web_facts_path" not in entry
    assert not (archive / entry["path"] / "web_facts.json").exists()
    assert {"absences_path", "experimental_path", "parlay_path"} <= entry.keys()
    assert "web_facts_path" in run["forecasts"]["2026-11-07"]
    assert forecast_archive.verify_forecasts(archive)["runs"][RUN] == run
    assert _protected(archive) == _protected(control)
    assert all((archive / path).read_bytes() == content for path, content in protected.items())
    assert any(
        record.exc_info and isinstance(record.exc_info[1], PermissionError)
        for record in caplog.records
        if record.name == cloud_predict.__name__
    )
