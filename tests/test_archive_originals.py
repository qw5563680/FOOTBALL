"""T108 integrity contracts, using tiny offline originals and temporary local Git history."""

import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from zucai.archive_originals import main, scan, write_summary

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "data/fixtures/t108"
RAW = "state/catalogue/synthetic/backfill/api-football/2026-12-01/fixtures_108.json"
META = RAW + ".meta.json"
AUDIT = "state/audit/archive_originals_repairs.csv"
ACCEPTANCE = "acceptance/synthetic/[r].html"
ACCEPTANCE_RAW = b"<!doctype html>\n<p>Offline fixture $Id$</p>\n"
ACCEPTANCE_CRLF = b"<!doctype html>\r\n<p>Offline fixture $Id$</p>\r\n"
RECHECKOUT = "已按换行规则重新检出"
OLD_CLEAN_SCAN = b"""{
  "schema_version": 1,
  "operation": "scan",
  "status": "ok",
  "checked": 1,
  "mismatch_count": 0,
  "issues": []
}
"""
AUDIT_FIELDS = (
    "run_id",
    "path",
    "sidecar",
    "expected_sha256",
    "before_sha256",
    "after_sha256",
    "source_commit",
    "base_commit",
)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(repository, *arguments):
    return subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def commit(repository, message):
    git(repository, "add", "--all")
    git(repository, "commit", "--quiet", "-m", message)
    return git(repository, "rev-parse", "HEAD")


def update_manifest(repository):
    files = {
        path.relative_to(repository).as_posix(): sha(path)
        for path in sorted((repository / "state").rglob("*"))
        if path.is_file()
    }
    (repository / "feed_manifest.json").write_text(
        json.dumps({"version": 2, "files": files}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


@pytest.fixture
def archive(tmp_path):
    repository = tmp_path / "archive"
    repository.mkdir()
    git(repository, "init", "--quiet")
    git(repository, "config", "user.name", "Synthetic offline fixture")
    git(repository, "config", "user.email", "synthetic@example.invalid")
    raw = repository / RAW
    raw.parent.mkdir(parents=True)
    shutil.copyfile(FIXTURES / "original.synthetic.json", raw)
    (repository / META).write_text(
        json.dumps(
            {
                "url": "https://example.invalid/synthetic/fixtures",
                "status_code": 200,
                "fetched_at_utc": "2026-12-01T12:00:00Z",
                "sha256": sha(raw),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (repository / "state/matches.jsonl").write_text('[1,"synthetic"]\n', encoding="utf-8")
    update_manifest(repository)
    commit(repository, "Synthetic immutable original")
    return repository


def cli(repository, operation, report, *arguments):
    return subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "zucai.archive_originals",
            operation,
            "--archive",
            str(repository),
            "--report",
            str(report),
            *arguments,
        ],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        capture_output=True,
        text=True,
        timeout=20,
    )


def report_document(path, operation):
    document = json.loads(path.read_bytes())
    assert document["schema_version"] == 1
    assert document["operation"] == operation
    assert isinstance(document["status"], str)
    assert type(document["checked"]) is int
    assert type(document["mismatch_count"]) is int
    assert isinstance(document["issues"], list)
    for issue in document["issues"]:
        assert {"path", "sidecar", "reason", "expected_sha256", "actual_sha256"} <= issue.keys()
        assert issue["reason"]
    return document


def count(value):
    return len(value) if isinstance(value, list) else value


def inventory(repository):
    return {
        path.relative_to(repository).as_posix(): path.read_bytes()
        for path in repository.rglob("*")
        if path.is_file() and ".git" not in path.relative_to(repository).parts
    }


def metadata(repository):
    return json.loads((repository / META).read_bytes())


def write_metadata(repository, value):
    (repository / META).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def add_original(repository, *, valid=True):
    raw = repository / "state/catalogue/synthetic/new-original.json"
    shutil.copyfile(FIXTURES / "original.synthetic.json", raw)
    proof = metadata(repository)
    proof["sha256"] = sha(raw) if valid else sha(FIXTURES / "changed.synthetic.json")
    raw.with_suffix(".json.meta.json").write_text(json.dumps(proof), encoding="utf-8")
    update_manifest(repository)
    return raw.relative_to(repository).as_posix()


def corrupt_and_commit(repository):
    shutil.copyfile(FIXTURES / "changed.synthetic.json", repository / RAW)
    update_manifest(repository)
    return commit(repository, "Synthetic corruption with rewritten manifest")


def test_guard_cli_accepts_clean_archived_original(archive, tmp_path):
    report = tmp_path / "guard-clean.json"
    outcome = cli(archive, "guard", report)
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    document = report_document(report, "guard")
    assert document["mismatch_count"] == 0 and document["issues"] == []


def test_guard_cli_rejects_one_byte_change_to_archived_original(archive, tmp_path):
    shutil.copyfile(FIXTURES / "changed.synthetic.json", archive / RAW)
    report = tmp_path / "guard-corrupt.json"
    outcome = cli(archive, "guard", report)
    assert outcome.returncode != 0
    document = report_document(report, "guard")
    assert RAW in json.dumps(document, ensure_ascii=False)


@pytest.mark.parametrize(
    "change",
    [
        "raw",
        "sidecar",
        "sidecar_whitespace",
        "delete_raw",
        "delete_sidecar",
        "raw_sidecar",
        "all_hashes",
        "rename",
    ],
)
def test_guard_forbids_any_change_to_existing_original_or_sidecar(archive, tmp_path, change):
    if change in {"raw", "raw_sidecar", "all_hashes"}:
        shutil.copyfile(FIXTURES / "changed.synthetic.json", archive / RAW)
    if change in {"sidecar", "raw_sidecar", "all_hashes"}:
        proof = metadata(archive)
        proof["url"] += "/changed"
        proof["sha256"] = sha(archive / RAW)
        write_metadata(archive, proof)
    if change == "sidecar_whitespace":
        (archive / META).write_bytes((archive / META).read_bytes() + b"\n")
    if change == "delete_raw":
        (archive / RAW).unlink()
    elif change == "delete_sidecar":
        (archive / META).unlink()
    elif change == "rename":
        (archive / RAW).rename((archive / RAW).with_name("renamed.json"))
        (archive / META).rename((archive / META).with_name("renamed.json.meta.json"))
    if change == "all_hashes":
        update_manifest(archive)
    before = inventory(archive)
    report = tmp_path / "rejected.json"
    outcome = cli(archive, "guard", report)
    assert outcome.returncode == 1, outcome.stdout + outcome.stderr
    assert report_document(report, "guard")["issues"]
    assert inventory(archive) == before


@pytest.mark.parametrize("candidate", ["WORKTREE", "INDEX", "HEAD"])
def test_guard_checks_the_actual_selected_git_candidate(archive, tmp_path, candidate):
    base = git(archive, "rev-parse", "HEAD")
    shutil.copyfile(FIXTURES / "changed.synthetic.json", archive / RAW)
    proof = metadata(archive)
    proof["sha256"] = sha(archive / RAW)
    write_metadata(archive, proof)
    update_manifest(archive)
    if candidate == "INDEX":
        git(archive, "add", "--all")
        # An unmodified worktree must not hide already-staged malicious bytes.
        git(
            archive,
            "restore",
            "--source",
            base,
            "--worktree",
            "--",
            RAW,
            META,
            "feed_manifest.json",
        )
    elif candidate == "HEAD":
        commit(archive, "Synthetic malicious replacement")
    report = tmp_path / "candidate.json"
    outcome = cli(archive, "guard", report, "--base", base, "--candidate", candidate)
    assert outcome.returncode == 1, outcome.stdout + outcome.stderr
    assert report_document(report, "guard")["issues"]


@pytest.mark.parametrize("candidate", ["WORKTREE", "INDEX"])
def test_new_matching_original_and_normal_state_changes_are_allowed(archive, tmp_path, candidate):
    added = add_original(archive)
    (archive / "state/matches.jsonl").write_text('[2,"normal state update"]\n', encoding="utf-8")
    update_manifest(archive)
    if candidate == "INDEX":
        git(archive, "add", "--all")
    before = inventory(archive)
    report = tmp_path / "new-valid.json"
    outcome = cli(archive, "guard", report, "--candidate", candidate)
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    assert report_document(report, "guard")["mismatch_count"] == 0
    assert added in inventory(archive)
    assert inventory(archive) == before


def test_new_original_with_wrong_sidecar_hash_is_rejected(archive, tmp_path):
    added = add_original(archive, valid=False)
    report = tmp_path / "new-invalid.json"
    outcome = cli(archive, "guard", report)
    assert outcome.returncode == 1
    assert added in json.dumps(report_document(report, "guard"))


@pytest.mark.parametrize("mismatch", [False, True])
def test_scan_reports_without_mutating_or_failing_the_daily_run(archive, tmp_path, mismatch):
    if mismatch:
        shutil.copyfile(FIXTURES / "changed.synthetic.json", archive / RAW)
    before = inventory(archive)
    report = tmp_path / "scan.json"
    outcome = cli(archive, "scan", report)
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    document = report_document(report, "scan")
    assert document["mismatch_count"] == int(mismatch)
    assert document["checked"] == 1
    if mismatch:
        [issue] = document["issues"]
        assert issue["path"] == RAW and issue["sidecar"] == META
        assert issue["expected_sha256"] == sha(FIXTURES / "original.synthetic.json")
        assert issue["actual_sha256"] == sha(FIXTURES / "changed.synthetic.json")
    assert inventory(archive) == before


@pytest.fixture
def collection_checkout(tmp_path):
    repository = tmp_path / "collection-checkout"
    repository.mkdir()
    git(repository, "init", "--quiet")
    git(repository, "config", "user.name", "Synthetic offline fixture")
    git(repository, "config", "user.email", "synthetic@example.invalid")
    git(repository, "config", "core.autocrlf", "true")
    original = repository / ACCEPTANCE
    original.parent.mkdir(parents=True)
    original.write_bytes(ACCEPTANCE_RAW)
    original.with_name(original.name + ".meta.json").write_bytes(
        json.dumps({"sha256": hashlib.sha256(ACCEPTANCE_RAW).hexdigest()}).encode()
    )
    original.with_name("r.html").write_bytes(b"unrelated file\n")
    commit(repository, "Archive a fixture before adding the line-ending rule")
    original.unlink()
    git(repository, "checkout-index", "--force", "--", ACCEPTANCE)
    assert original.read_bytes() == ACCEPTANCE_CRLF
    (repository / ".gitattributes").write_bytes(b"acceptance/** -text\n")
    git(repository, "add", ".gitattributes")
    git(repository, "commit", "--quiet", "-m", "Protect archive bytes on future checkouts")
    return repository


@pytest.fixture
def windows_collection_job(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("RUNNER_ENVIRONMENT", "self-hosted")
    monkeypatch.setenv("GITHUB_JOB", "sporttery")


@pytest.mark.parametrize("stage_mode_change", [False, True])
def test_windows_self_check_rechecks_only_the_verified_crlf_original(
    collection_checkout, windows_collection_job, stage_mode_change, tmp_path, caplog
):
    original = collection_checkout / ACCEPTANCE
    if stage_mode_change:
        original.write_bytes(ACCEPTANCE_RAW)
        git(collection_checkout, "--literal-pathspecs", "add", "--chmod=+x", "--", ACCEPTANCE)
        original.write_bytes(ACCEPTANCE_CRLF)
    unrelated = original.with_name("r.html")
    unrelated.write_bytes(b"staged, do not touch\n")
    git(collection_checkout, "add", "--", unrelated.relative_to(collection_checkout).as_posix())
    before = inventory(collection_checkout)
    index = collection_checkout / ".git/index"
    index_before = index.read_bytes()
    summary = tmp_path / "step-summary.md"

    with caplog.at_level("INFO", logger="zucai.archive_originals"):
        report = scan(collection_checkout)
    write_summary(report, summary)

    assert report["status"] == "ok" and report["issues"] == []
    assert report["rechecked_out"] == [{"path": ACCEPTANCE, "message": RECHECKOUT}]
    assert f"{RECHECKOUT}：{ACCEPTANCE}" in caplog.text
    assert RECHECKOUT in summary.read_text(encoding="utf-8")
    assert ACCEPTANCE in summary.read_text(encoding="utf-8")
    assert inventory(collection_checkout) == {**before, ACCEPTANCE: ACCEPTANCE_RAW}
    assert index.read_bytes() == index_before

    caplog.clear()
    previous_summary = summary.read_bytes()
    with caplog.at_level("INFO", logger="zucai.archive_originals"):
        second_report = scan(collection_checkout)
    second_json = json.dumps(second_report, ensure_ascii=False, indent=2) + "\n"
    assert second_json.encode() == OLD_CLEAN_SCAN
    write_summary(second_report, summary)
    assert summary.read_bytes() == previous_summary
    assert RECHECKOUT not in caplog.text


@pytest.mark.parametrize("problem", ["contents", "index", "text", "untracked", "ident"])
def test_windows_self_check_leaves_ineligible_originals_and_index_untouched(
    collection_checkout, windows_collection_job, problem
):
    original = collection_checkout / ACCEPTANCE
    attributes = collection_checkout / ".gitattributes"
    if problem == "contents":
        original.write_bytes(ACCEPTANCE_CRLF.replace(b"Offline", b"offline"))
    elif problem == "index":
        original.write_bytes(ACCEPTANCE_RAW.replace(b"Offline", b"offline"))
        git(collection_checkout, "--literal-pathspecs", "add", "--", ACCEPTANCE)
        git(collection_checkout, "commit", "--quiet", "-m", "Original with wrong recorded hash")
        original.write_bytes(ACCEPTANCE_CRLF)
    elif problem == "text":
        attributes.write_bytes(b"acceptance/** text eol=crlf\n")
    elif problem == "untracked":
        git(collection_checkout, "--literal-pathspecs", "rm", "--cached", "-f", "--", ACCEPTANCE)
        git(collection_checkout, "commit", "--quiet", "-m", "Leave fixture original untracked")
    elif problem == "ident":
        attributes.write_bytes(b"acceptance/** -text ident\n")
    before = inventory(collection_checkout)
    index = collection_checkout / ".git/index"
    index_before = index.read_bytes()

    report = scan(collection_checkout)

    [issue] = report["issues"]
    assert issue["path"] == ACCEPTANCE and issue["reason"] == "sha256_mismatch"
    assert "rechecked_out" not in report
    assert inventory(collection_checkout) == before
    assert index.read_bytes() == index_before


def test_linux_self_check_keeps_the_same_mismatch_report(collection_checkout, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("GITHUB_JOB", raising=False)
    baseline = scan(collection_checkout)
    assert baseline["mismatch_count"] == 1
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("RUNNER_ENVIRONMENT", "self-hosted")
    monkeypatch.setenv("GITHUB_JOB", "sporttery")

    assert scan(collection_checkout) == baseline
    assert (collection_checkout / ACCEPTANCE).read_bytes() == ACCEPTANCE_CRLF


def test_scan_cli_is_read_only_even_in_the_windows_collection_job(
    collection_checkout, windows_collection_job, tmp_path, capsys
):
    report = tmp_path / "scan.json"

    assert main(["scan", "--archive", str(collection_checkout), "--report", str(report)]) == 0

    assert capsys.readouterr().out == f'"{ACCEPTANCE}": sha256_mismatch\n'
    assert report_document(report, "scan")["mismatch_count"] == 1
    assert (collection_checkout / ACCEPTANCE).read_bytes() == ACCEPTANCE_CRLF


@pytest.mark.parametrize(
    "problem",
    [
        "invalid_json",
        "duplicate_sha",
        "list",
        "missing_sha",
        "numeric_sha",
        "short_sha",
        "nonhex_sha",
        "missing_raw",
    ],
)
def test_scan_handles_malformed_or_orphaned_sidecars_as_reported_issues(archive, tmp_path, problem):
    proof = metadata(archive)
    if problem == "invalid_json":
        (archive / META).write_text("{malformed", encoding="utf-8")
    elif problem == "duplicate_sha":
        value = json.dumps(proof["sha256"])
        (archive / META).write_text(f'{{"sha256":{value},"sha256":{value}}}', encoding="utf-8")
    elif problem == "list":
        write_metadata(archive, [])
    elif problem == "missing_raw":
        (archive / RAW).unlink()
    else:
        if problem == "missing_sha":
            del proof["sha256"]
        else:
            proof["sha256"] = {"numeric_sha": 108, "short_sha": "a" * 63, "nonhex_sha": "z" * 64}[
                problem
            ]
        write_metadata(archive, proof)
    before = inventory(archive)
    report = tmp_path / "malformed.json"
    outcome = cli(archive, "scan", report)
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    assert report_document(report, "scan")["mismatch_count"] == 1
    assert inventory(archive) == before


@pytest.mark.parametrize("link", ["raw", "sidecar", "directory"])
def test_scan_rejects_symlinks_without_following_outside_the_archive(archive, tmp_path, link):
    external = tmp_path / "external"
    external.mkdir()
    if link == "directory":
        (external / "raw.json").write_bytes((archive / RAW).read_bytes())
        (external / "raw.json.meta.json").write_bytes((archive / META).read_bytes())
        (archive / "state/linked-originals").symlink_to(external, target_is_directory=True)
    else:
        target = archive / (RAW if link == "raw" else META)
        destination = external / target.name
        target.rename(destination)
        target.symlink_to(destination)
    before = {path.name: path.read_bytes() for path in external.iterdir()}
    report = tmp_path / "symlink.json"
    outcome = cli(archive, "scan", report)
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    assert report_document(report, "scan")["mismatch_count"] >= 1
    assert {path.name: path.read_bytes() for path in external.iterdir()} == before


def audit_rows(repository):
    with (repository / AUDIT).open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        assert tuple(reader.fieldnames) == AUDIT_FIELDS
        return list(reader)


def test_guard_allows_unchanged_old_corruption_but_scan_still_reports_it(archive, tmp_path):
    corrupt_and_commit(archive)
    (archive / "state/matches.jsonl").write_text('[2,"normal daily state"]\n', encoding="utf-8")
    update_manifest(archive)
    guard_report = tmp_path / "old-corruption-guard.json"
    outcome = cli(archive, "guard", guard_report)
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    assert report_document(guard_report, "guard")["mismatch_count"] == 0
    scan_report = tmp_path / "old-corruption-scan.json"
    scanned = cli(archive, "scan", scan_report)
    assert scanned.returncode == 0
    assert report_document(scan_report, "scan")["mismatch_count"] == 1


@pytest.mark.parametrize("damage", ["orphan", "malformed_sidecar"])
def test_unchanged_orphan_or_malformed_proof_does_not_block_normal_daily_state(
    archive, tmp_path, damage
):
    if damage == "orphan":
        (archive / RAW).unlink()
    else:
        (archive / META).write_text("{preexisting-invalid-sidecar", encoding="utf-8")
    update_manifest(archive)
    commit(archive, "A preexisting damaged pair must be reported, not silently repaired")
    (archive / "state/matches.jsonl").write_text('[2,"normal daily state"]\n', encoding="utf-8")
    update_manifest(archive)
    before = inventory(archive)
    guard_report = tmp_path / "preexisting-damage-guard.json"
    outcome = cli(archive, "guard", guard_report)
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    assert report_document(guard_report, "guard")["mismatch_count"] == 0
    scan_report = tmp_path / "preexisting-damage-scan.json"
    outcome = cli(archive, "scan", scan_report)
    assert outcome.returncode == 0
    document = report_document(scan_report, "scan")
    assert document["mismatch_count"] == 1
    [issue] = document["issues"]
    assert issue["path"] == RAW
    assert issue["reason"] == (
        "original_missing" if damage == "orphan" else "invalid_sidecar_or_original"
    )
    assert inventory(archive) == before


@pytest.mark.parametrize(
    "relative", ["state/unsafe\\name.json", "state/unsafe\nname.json", "C:/original.json"]
)
def test_unsafe_archive_paths_are_reported_without_reading_them(archive, tmp_path, relative):
    raw = archive / relative
    raw.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(FIXTURES / "original.synthetic.json", raw)
    raw.with_suffix(".json.meta.json").write_bytes((archive / META).read_bytes())
    report = tmp_path / "unsafe-path.json"
    outcome = cli(archive, "scan", report)
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    assert report_document(report, "scan")["mismatch_count"] >= 1


def test_scan_works_on_a_plain_non_git_archive(archive, tmp_path):
    copied = tmp_path / "plain-archive"
    shutil.copytree(archive, copied, ignore=shutil.ignore_patterns(".git"))
    report = tmp_path / "plain-scan.json"
    outcome = cli(copied, "scan", report)
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    assert report_document(report, "scan")["mismatch_count"] == 0


def test_repair_preserves_every_unrelated_manifest_byte(archive, tmp_path):
    corrupt_and_commit(archive)
    manifest_path = archive / "feed_manifest.json"
    bad_sha, trusted_sha = sha(archive / RAW), sha(FIXTURES / "original.synthetic.json")
    # Include the corrupted digest outside files too: only the raw's value token may change.
    before = manifest_path.read_bytes().replace(
        b"{\n", f'{{\n  "note" : "原件测试 {bad_sha}",\n'.encode(), 1
    )
    manifest_path.write_bytes(before)
    commit(archive, "Preserve unusual manifest layout and unrelated fields")
    report = tmp_path / "repair-layout.json"
    outcome = cli(archive, "repair", report, "--run-id", "synthetic-layout")
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    after = manifest_path.read_bytes()
    audit_token = re.escape(json.dumps(AUDIT).encode())
    reduced, removed = re.subn(rb",\s*" + audit_token + rb'\s*:\s*"[0-9a-f]{64}"', b"", after)
    assert removed == 1
    key = json.dumps(RAW).encode()
    assert reduced == before.replace(
        key + b': "' + bad_sha.encode() + b'"',
        key + b': "' + trusted_sha.encode() + b'"',
        1,
    )


@pytest.mark.parametrize("forgery", ["no_audit", "source_commit", "unrelated_manifest", "sidecar"])
def test_guard_independently_rejects_forged_or_expanded_repair_authority(
    archive, tmp_path, forgery
):
    base = corrupt_and_commit(archive)
    outcome = cli(
        archive, "repair", tmp_path / "legitimate-repair.json", "--run-id", "synthetic-proof"
    )
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    manifest_path = archive / "feed_manifest.json"
    if forgery == "no_audit":
        (archive / AUDIT).unlink()
    elif forgery == "source_commit":
        old_sha = sha(archive / AUDIT)
        rows = audit_rows(archive)
        rows[0]["source_commit"] = base  # This commit contains the wrong bytes.
        with (archive / AUDIT).open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, AUDIT_FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        manifest_path.write_bytes(
            manifest_path.read_bytes().replace(old_sha.encode(), sha(archive / AUDIT).encode())
        )
    elif forgery == "unrelated_manifest":
        manifest_path.write_bytes(
            manifest_path.read_bytes().replace(b"{", b'{"unrelated":true,', 1)
        )
    else:
        proof = metadata(archive)
        proof["url"] += "/forged-proof"
        write_metadata(archive, proof)
    report = tmp_path / "forged-proof.json"
    checked = cli(archive, "guard", report, "--base", base)
    assert checked.returncode == 1, checked.stdout + checked.stderr
    assert report_document(report, "guard")["issues"]


@pytest.mark.parametrize("failure_path", [RAW, AUDIT, "feed_manifest.json"])
def test_repair_write_failure_rolls_back_original_manifest_and_audit(
    archive, monkeypatch, failure_path
):
    from zucai import archive_originals

    corrupt_and_commit(archive)
    before = inventory(archive)
    original = archive_originals._atomic_write
    failed = False

    def fail_once_after_write(path, raw):
        nonlocal failed
        original(path, raw)
        if path == archive / failure_path and not failed:
            failed = True
            raise OSError("synthetic archive write failure")

    monkeypatch.setattr(archive_originals, "_atomic_write", fail_once_after_write)
    with pytest.raises(OSError, match="synthetic archive write"):
        archive_originals.repair(archive, "synthetic-failed-write")
    assert inventory(archive) == before


def test_actions_environment_cannot_bypass_changed_original_guard(archive, tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    shutil.copyfile(FIXTURES / "changed.synthetic.json", archive / RAW)
    proof = metadata(archive)
    proof["sha256"] = sha(archive / RAW)
    write_metadata(archive, proof)
    update_manifest(archive)
    report = tmp_path / "actions-is-not-authorization.json"
    outcome = cli(archive, "guard", report)
    assert outcome.returncode == 1
    assert report_document(report, "guard")["issues"]


def test_repair_uses_nearest_matching_history_and_is_a_guarded_idempotent_local_patch(
    archive, tmp_path
):
    corrupt_and_commit(archive)
    shutil.copyfile(FIXTURES / "original.synthetic.json", archive / RAW)
    update_manifest(archive)
    source = commit(archive, "Latest matching historical original")
    base = corrupt_and_commit(archive)
    before = inventory(archive)
    report = tmp_path / "repair.json"
    outcome = cli(archive, "repair", report, "--run-id", "synthetic-repair-108")
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    document = report_document(report, "repair")
    assert count(document["repaired"]) == 1 and count(document["unresolved"]) == 0
    assert (archive / RAW).read_bytes() == (FIXTURES / "original.synthetic.json").read_bytes()
    assert (archive / META).read_bytes() == before[META]
    [row] = audit_rows(archive)
    assert row == {
        "run_id": "synthetic-repair-108",
        "path": RAW,
        "sidecar": META,
        "expected_sha256": sha(FIXTURES / "original.synthetic.json"),
        "before_sha256": sha(FIXTURES / "changed.synthetic.json"),
        "after_sha256": sha(FIXTURES / "original.synthetic.json"),
        "source_commit": source,
        "base_commit": base,
    }
    after = inventory(archive)
    assert {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)} == {
        RAW,
        "feed_manifest.json",
        AUDIT,
    }
    manifest = json.loads(after["feed_manifest.json"])
    assert manifest["files"][RAW] == sha(archive / RAW)
    assert manifest["files"][AUDIT] == sha(archive / AUDIT)
    for candidate in ("WORKTREE", "INDEX", "HEAD"):
        if candidate == "INDEX":
            git(archive, "add", "--all")
        elif candidate == "HEAD":
            commit(archive, "Guarded historical original repair")
        guard_report = tmp_path / ("repair-guard-" + candidate + ".json")
        checked = cli(archive, "guard", guard_report, "--base", base, "--candidate", candidate)
        assert checked.returncode == 0, checked.stdout + checked.stderr
        assert report_document(guard_report, "guard")["mismatch_count"] == 0
    frozen = inventory(archive)
    again = cli(archive, "repair", tmp_path / "repair-again.json", "--run-id", "synthetic-repeat")
    assert again.returncode == 0, again.stdout + again.stderr
    assert count(report_document(tmp_path / "repair-again.json", "repair")["repaired"]) == 0
    assert inventory(archive) == frozen


def test_repair_with_no_matching_history_only_reports_and_changes_nothing(archive, tmp_path):
    corrupt_and_commit(archive)
    proof = metadata(archive)
    proof["sha256"] = sha(FIXTURES / "unseen.synthetic.json")
    write_metadata(archive, proof)
    update_manifest(archive)
    commit(archive, "No historical original can satisfy the stored proof")
    before = inventory(archive)
    report = tmp_path / "unresolved.json"
    outcome = cli(archive, "repair", report, "--run-id", "synthetic-unresolved")
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    document = report_document(report, "repair")
    assert count(document["repaired"]) == 0 and count(document["unresolved"]) == 1
    assert inventory(archive) == before


def test_clean_repair_is_a_byte_identical_no_op(archive, tmp_path):
    before = inventory(archive)
    report = tmp_path / "no-op.json"
    outcome = cli(archive, "repair", report, "--run-id", "synthetic-no-op")
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    document = report_document(report, "repair")
    assert count(document["repaired"]) == count(document["unresolved"]) == 0
    assert inventory(archive) == before


def test_partial_repair_reports_unresolved_but_preserves_daily_publishability(archive, tmp_path):
    corrupt_and_commit(archive)
    missing = archive / "state/catalogue/synthetic/no-matching-history.json"
    shutil.copyfile(FIXTURES / "original.synthetic.json", missing)
    proof = metadata(archive)
    proof["sha256"] = sha(FIXTURES / "unseen.synthetic.json")
    missing_meta = missing.with_suffix(".json.meta.json")
    missing_meta.write_text(json.dumps(proof), encoding="utf-8")
    update_manifest(archive)
    commit(archive, "One repairable original and one without matching history")
    original_unresolved = missing.read_bytes(), missing_meta.read_bytes()
    report = tmp_path / "partial-repair.json"
    outcome = cli(archive, "repair", report, "--run-id", "synthetic-partial")
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    document = report_document(report, "repair")
    assert document["status"] == "partial"
    assert count(document["repaired"]) == count(document["unresolved"]) == 1
    assert (missing.read_bytes(), missing_meta.read_bytes()) == original_unresolved
    assert len(audit_rows(archive)) == 1
    guarded = cli(archive, "guard", tmp_path / "partial-guard.json")
    assert guarded.returncode == 0, guarded.stdout + guarded.stderr


def test_repair_receipt_names_the_nearest_matching_snapshot_not_only_a_raw_change(
    archive, tmp_path
):
    (archive / "state/matches.jsonl").write_text('[2,"last good snapshot"]\n', encoding="utf-8")
    update_manifest(archive)
    nearest = commit(archive, "Unrelated state update is the last good snapshot")
    corrupt_and_commit(archive)
    outcome = cli(archive, "repair", tmp_path / "nearest.json", "--run-id", "synthetic-nearest")
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    [row] = audit_rows(archive)
    assert row["source_commit"] == nearest
    guarded = cli(archive, "guard", tmp_path / "nearest-guard.json")
    assert guarded.returncode == 0, guarded.stdout + guarded.stderr


@pytest.mark.parametrize("operation", ["scan", "guard"])
@pytest.mark.parametrize(
    "target",
    [RAW, META, "state/matches.jsonl", "feed_manifest.json", AUDIT, ".git/HEAD", ".git/new.json"],
)
def test_report_output_cannot_overwrite_an_archived_original_or_its_proof(
    archive, operation, target
):
    before = inventory(archive)
    outcome = cli(archive, operation, archive / target)
    assert outcome.returncode == 1, outcome.stdout + outcome.stderr
    assert inventory(archive) == before


@pytest.mark.parametrize("target", [RAW, "feed_manifest.json", AUDIT])
def test_invalid_repair_report_is_rejected_before_restoring_any_original(archive, target):
    corrupt_and_commit(archive)
    before = inventory(archive)
    outcome = cli(archive, "repair", archive / target, "--run-id", "synthetic-output-protected")
    assert outcome.returncode == 1, outcome.stdout + outcome.stderr
    assert inventory(archive) == before


def test_report_may_create_an_ordinary_new_json_inside_archive(archive):
    report = archive / "state/checks/originals-report.json"
    before = inventory(archive)
    outcome = cli(archive, "scan", report)
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    assert report_document(report, "scan")["mismatch_count"] == 0
    after = inventory(archive)
    assert {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)} == {
        "state/checks/originals-report.json"
    }


@pytest.mark.parametrize("candidate", ["INDEX", "TREE"])
def test_clean_git_candidate_does_not_launch_a_git_process_for_every_pair(
    archive, monkeypatch, candidate
):
    from zucai import archive_originals

    original = archive_originals._git
    calls = []

    def counted(root, *arguments):
        calls.append(arguments)
        return original(root, *arguments)

    monkeypatch.setattr(archive_originals, "_git", counted)
    selected = "INDEX" if candidate == "INDEX" else git(archive, "write-tree")
    assert archive_originals.guard(archive, candidate=selected)["mismatch_count"] == 0
    single_calls = len(calls)
    for number in range(40):
        raw = archive / f"state/catalogue/synthetic/extra-{number}.json"
        shutil.copyfile(FIXTURES / "original.synthetic.json", raw)
        proof = metadata(archive)
        proof["url"] += f"/synthetic-{number}"
        raw.with_suffix(".json.meta.json").write_text(json.dumps(proof), encoding="utf-8")
    update_manifest(archive)
    commit(archive, "Many clean pairs must use bulk git object reads")
    selected = "INDEX" if candidate == "INDEX" else git(archive, "write-tree")
    calls.clear()
    report = archive_originals.guard(archive, candidate=selected)
    assert report["checked"] == 41 and report["mismatch_count"] == 0
    assert len(calls) <= single_calls + 4, calls
    assert len(calls) < 20, calls


def test_clean_summary_does_not_create_or_touch_a_file(tmp_path):
    from zucai.archive_originals import write_summary

    path = tmp_path / "step-summary.md"
    write_summary({"issues": []}, path)
    assert not path.exists()
    path.write_bytes(b"previous summary\n")
    write_summary({"issues": []}, path)
    assert path.read_bytes() == b"previous summary\n"


def test_bad_summary_appends_escaped_paths_and_warning_logs(tmp_path, caplog):
    from zucai.archive_originals import write_summary

    path = tmp_path / "step-summary.md"
    path.write_text("previous summary\n", encoding="utf-8")
    malicious_path = "state/line\n<script>.json"
    write_summary({"issues": [{"path": malicious_path, "reason": "sha256_mismatch"}]}, path)
    text = path.read_text(encoding="utf-8")
    assert text.startswith("previous summary\n")
    assert "存档原件校验不符：1 份" in text
    assert "\\n" in text and "&lt;script&gt;" in text
    assert malicious_path not in text and "<script>" not in text
    assert "sha256_mismatch" in caplog.text
    assert malicious_path not in caplog.text


def test_repair_audit_feed_roundtrip_and_older_snapshot_cleanup(archive, tmp_path):
    from datetime import date

    from test_cloud_archive import seed_database
    from zucai.cloud_feeds import export_feeds, restore_feeds

    corrupt_and_commit(archive)
    outcome = cli(archive, "repair", tmp_path / "audit-source.json", "--run-id", "synthetic-export")
    assert outcome.returncode == 0, outcome.stdout + outcome.stderr
    database = tmp_path / "database/input.db"
    seed_database(database)
    old_archive = tmp_path / "old-feeds"
    export_feeds(database, old_archive, date(2026, 12, 1), "synthetic-old")
    target = database.parent / AUDIT
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(archive / AUDIT, target)
    repaired_archive = tmp_path / "repaired-feeds"
    manifest = export_feeds(database, repaired_archive, date(2026, 12, 1), "synthetic-repaired")
    assert manifest["files"][AUDIT] == sha(target)
    restored = tmp_path / "restored/input.db"
    restore_feeds(repaired_archive, restored)
    assert (restored.parent / AUDIT).read_bytes() == target.read_bytes()
    restore_feeds(old_archive, restored)
    assert not (restored.parent / AUDIT).exists()
