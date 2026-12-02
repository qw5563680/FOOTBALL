"""Run the data publisher against an offline remote using real Git index bytes."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from test_publish_script import ROOT, execute, git
from test_publish_script import publication as publication

RAW = "state/catalogue/run-1/backfill/fixture.json"
NEW = "state/catalogue/run-2/backfill/fixture.json"
VALID = b'{"goals":{"away":1}}\n'
CORRUPT = VALID.replace(b'"away":1', b'"away"21')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def original_at(checkout, name, raw, *, expected=None):
    path = checkout / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    (checkout / (name + ".meta.json")).write_text(
        json.dumps({"sha256": expected or sha(raw)}), encoding="utf-8"
    )
    return path


def push_seed(publication):
    _, seed, _, _, env = publication
    subprocess.run(
        [env["TEST_REAL_GIT"], "-C", str(seed), "push", "origin", "HEAD"],
        env=env,
        capture_output=True,
        check=True,
    )


def seed_original(publication, *, has_sidecar=True):
    _, seed, checkout, _, _ = publication
    original_at(seed, RAW, VALID)
    if not has_sidecar:
        (seed / (RAW + ".meta.json")).unlink()
    git(seed, "add", "state")
    git(seed, "commit", "-m", "Archive provider original")
    push_seed(publication)
    git(checkout, "pull", "--ff-only")
    return git(checkout, "rev-parse", "HEAD")


@pytest.mark.parametrize("change", ["raw", "sidecar", "delete", "bad_new"])
def test_rejected_original_leaves_index_and_remote_without_new_commit(
    publication, tmp_path, change
):
    remote, _, checkout, summary, env = publication
    before = seed_original(publication)
    affected = NEW if change == "bad_new" else RAW
    if change == "raw":
        assert len(CORRUPT) == len(VALID)
        (checkout / RAW).write_bytes(CORRUPT)
        (checkout / "feed_manifest.json").write_text(
            json.dumps({"files": {RAW: sha(CORRUPT)}}), encoding="utf-8"
        )
    elif change == "sidecar":
        (checkout / (RAW + ".meta.json")).write_text(
            json.dumps({"sha256": sha(VALID), "rewritten": True}), encoding="utf-8"
        )
    elif change == "delete":
        (checkout / RAW).unlink()
        (checkout / (RAW + ".meta.json")).unlink()
    else:
        original_at(checkout, NEW, CORRUPT, expected=sha(VALID))
    recovery = tmp_path / "recovery"
    env["PUBLISH_RECOVERY_DIR"] = str(recovery)

    result = execute(publication)

    assert result.returncode != 0
    assert git(checkout, "rev-parse", "HEAD") == before
    assert git(remote, "rev-parse", "refs/heads/data/football-feeds") == before
    commands = Path(env["TEST_GIT_LOG"]).read_text().splitlines()
    assert not any(command.startswith(("commit ", "push ", "fetch ")) for command in commands)
    assert affected in result.stderr and affected in summary.read_text()
    evidence = recovery / "rejected-originals.txt"
    assert affected in evidence.read_text()
    report = json.loads((recovery / "rejected-originals.json").read_bytes())
    assert report["status"] == "mismatch"
    assert any(item["path"] in {affected, affected + ".meta.json"} for item in report["issues"])
    assert affected in (recovery / "rejected.patch").read_text()
    assert not (recovery / "unpublished.bundle").exists()


def test_accepts_new_valid_original_and_normal_feed_bytes(publication):
    remote, _, checkout, _, _ = publication
    before = seed_original(publication)
    normal = b'{"team":"new observation"}\n'
    (checkout / "state/teams.jsonl").write_bytes(normal)
    original_again = b'{"result":3}\n'
    original_at(checkout, NEW, original_again)
    manifest = json.dumps(
        {"files": {RAW: sha(VALID), NEW: sha(original_again), "state/teams.jsonl": sha(normal)}}
    ).encode()
    (checkout / "feed_manifest.json").write_bytes(manifest)

    result = execute(publication)

    assert result.returncode == 0, result.stderr
    assert git(remote, "rev-parse", "data/football-feeds^") == before
    for path, expected in (
        (RAW, VALID),
        (NEW, original_again),
        ("state/teams.jsonl", normal),
        ("feed_manifest.json", manifest),
    ):
        assert (
            subprocess.check_output(
                ["git", "-C", str(remote), "cat-file", "blob", f"data/football-feeds:{path}"]
            )
            == expected
        )


def test_new_original_uses_filtered_staged_bytes_for_sha(publication):
    remote, seed, checkout, summary, _ = publication
    seed_original(publication)
    # A clean filter normalizes this working-tree original even though its sidecar is valid.
    (seed / ".gitattributes").write_text("state/catalogue/**/*.json text\n", encoding="utf-8")
    git(seed, "add", ".gitattributes")
    git(seed, "commit", "-m", "Enable text normalization")
    push_seed(publication)
    git(checkout, "pull", "--ff-only")
    before = git(remote, "rev-parse", "refs/heads/data/football-feeds")
    raw = VALID.replace(b"\n", b"\r\n")
    path = original_at(checkout, NEW, raw)

    result = execute(publication)

    assert result.returncode != 0
    assert git(remote, "rev-parse", "refs/heads/data/football-feeds") == before
    assert git(checkout, "rev-parse", "HEAD") == before
    assert path.read_bytes() == raw
    assert NEW in summary.read_text()


def test_retry_cannot_publish_mutation_of_newly_protected_remote_file(publication):
    remote, seed, checkout, summary, env = publication
    seed_original(publication, has_sidecar=False)
    (checkout / RAW).write_bytes(CORRUPT)
    original_at(seed, RAW, VALID)
    git(seed, "add", "state")
    git(seed, "commit", "-m", "Add source metadata before competing publication")
    competing = git(seed, "rev-parse", "HEAD")
    env["TEST_OTHER_WRITER"] = str(seed)

    result = execute(publication)

    assert result.returncode != 0
    assert git(remote, "rev-parse", "refs/heads/data/football-feeds") == competing
    assert (
        len(
            [
                line
                for line in Path(env["TEST_GIT_LOG"]).read_text().splitlines()
                if line.startswith("push ")
            ]
        )
        == 1
    )
    assert RAW in summary.read_text()


def seed_old_corruption(publication):
    _, seed, checkout, _, _ = publication
    good = seed_original(publication)
    (seed / RAW).write_bytes(CORRUPT)
    (seed / "feed_manifest.json").write_text(
        json.dumps({"files": {RAW: sha(CORRUPT)}}), encoding="utf-8"
    )
    git(seed, "add", "state", "feed_manifest.json")
    git(seed, "commit", "-m", "Simulate a bad original already in history")
    push_seed(publication)
    git(checkout, "pull", "--ff-only")
    return good, git(checkout, "rev-parse", "HEAD")


def test_old_corruption_does_not_block_unchanged_original_and_normal_update(publication):
    remote, _, _, _, _ = publication
    _, bad = seed_old_corruption(publication)

    result = execute(publication)

    assert result.returncode == 0, result.stderr
    assert git(remote, "rev-parse", "data/football-feeds^") == bad
    assert git(remote, "show", "data/football-feeds:state/teams.jsonl") == "new observation"
    assert git(remote, "show", f"data/football-feeds:{RAW}") == CORRUPT.decode().strip()


def test_publisher_accepts_only_verified_historical_restoration(publication):
    remote, _, checkout, _, env = publication
    good, bad = seed_old_corruption(publication)
    git(checkout, "restore", "state/teams.jsonl")
    restoration = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "src/zucai/archive_originals.py"),
            "repair",
            "--archive",
            str(checkout),
            "--run-id",
            "offline-t108",
        ],
        capture_output=True,
        check=False,
    )
    assert restoration.returncode == 0, restoration.stderr.decode()
    env["PUBLISH_EXPECTED_BASE"] = bad

    result = execute(publication)

    assert result.returncode == 0, result.stderr
    assert git(remote, "rev-parse", "data/football-feeds^") == bad
    assert git(remote, "show", f"data/football-feeds:{RAW}") == VALID.decode().strip()
    audit = git(remote, "show", "data/football-feeds:state/audit/archive_originals_repairs.csv")
    assert good in audit and bad in audit and sha(VALID) in audit
    changed = git(remote, "diff", "--name-only", bad, "data/football-feeds").splitlines()
    assert set(changed) == {RAW, "feed_manifest.json", "state/audit/archive_originals_repairs.csv"}
