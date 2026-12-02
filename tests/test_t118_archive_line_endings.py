"""Exercise archive attributes with the real publisher and offline Git checkouts."""

import hashlib
import json
import subprocess

from test_publish_script import execute, git
from test_publish_script import publication as publication
from zucai.archive_originals import scan

ATTRIBUTES = b"""# Preserve the original archive rules in order.
state/** -text whitespace=cr-at-eol
matches/*.csv -text whitespace=cr-at-eol
feed_manifest.json -text whitespace=cr-at-eol
README.md text eol=lf

models/** -text
forecasts/** -text whitespace=cr-at-eol
forecast_manifest.json -text
scoreboard/** -text
daily/** -text
sfc/** -text whitespace=cr-at-eol
web_research/** -text
"""
ORIGINAL = "acceptance/t118-fixture/root.html"
RAW = b"<!doctype html>\n<html>offline archive fixture</html>\n"
EXPERIMENT = "experiments/t118-fixture/notes.txt"


def _seed_archive(publication):
    _, seed, checkout, _, env = publication
    git(seed, "config", "core.autocrlf", "false")
    git(checkout, "config", "core.autocrlf", "false")
    (seed / ".gitattributes").write_bytes(ATTRIBUTES)
    original = seed / ORIGINAL
    original.parent.mkdir(parents=True)
    original.write_bytes(RAW)
    original.with_suffix(".html.meta.json").write_text(
        json.dumps({"sha256": hashlib.sha256(RAW).hexdigest()}) + "\n", encoding="utf-8"
    )
    experiment = seed / EXPERIMENT
    experiment.parent.mkdir(parents=True)
    experiment.write_bytes(b"offline experiment\n")
    experiment.with_name("SHA256SUMS").write_text(
        f"{hashlib.sha256(experiment.read_bytes()).hexdigest()}  notes.txt\n", encoding="utf-8"
    )
    git(seed, "add", ".gitattributes", "acceptance/", "experiments/")
    git(seed, "commit", "-m", "archive acceptance original before T118")
    subprocess.run(
        [env["TEST_REAL_GIT"], "-C", str(seed), "push", "origin", "HEAD"],
        env=env,
        check=True,
        capture_output=True,
    )
    git(checkout, "restore", "state/teams.jsonl")
    git(checkout, "pull", "--ff-only")
    return git(checkout, "rev-parse", "HEAD")


def test_daily_publication_protects_acceptance_and_retains_old_archive_bytes(publication, tmp_path):
    remote, _, checkout, _, _ = publication
    base = _seed_archive(publication)
    windows = tmp_path / "old-windows-checkout"
    git(
        tmp_path,
        "clone",
        "-c",
        "core.autocrlf=true",
        "--branch",
        "data/football-feeds",
        str(remote),
        str(windows),
    )
    assert (windows / ORIGINAL).read_bytes() == RAW.replace(b"\n", b"\r\n")
    assert [issue["path"] for issue in scan(windows)["issues"]] == [ORIGINAL]
    assert scan(checkout)["status"] == "ok"

    result = execute(publication)

    assert result.returncode == 0, result.stderr
    expected_attributes = ATTRIBUTES + b"\nacceptance/** -text\n"
    assert (checkout / ".gitattributes").read_bytes() == expected_attributes
    head = git(remote, "rev-parse", "data/football-feeds")
    assert git(remote, "diff", "--name-only", base, head) == ".gitattributes"
    assert (
        git(checkout, "check-attr", "text", "--", EXPERIMENT) == f"{EXPERIMENT}: text: unspecified"
    )
    second = execute(publication)
    assert second.returncode == 0, second.stderr
    assert git(remote, "rev-parse", "data/football-feeds") == head
    assert (checkout / ".gitattributes").read_bytes() == expected_attributes
    assert scan(checkout)["status"] == "ok"

    git(windows, "pull", "--ff-only")
    assert (windows / ORIGINAL).read_bytes() == RAW.replace(b"\n", b"\r\n")
    assert git(windows, "diff", "--ignore-cr-at-eol", "HEAD", "--", "acceptance/") == ""
    index = git(windows, "write-tree")
    backup = tmp_path / "acceptance-before-t118"
    backup.mkdir()
    (windows / "acceptance").rename(backup / "acceptance")
    acceptance_paths = subprocess.check_output(
        ["git", "-C", str(windows), "ls-files", "-z", "--", "acceptance/"]
    )
    subprocess.run(
        ["git", "-C", str(windows), "checkout-index", "-z", "--stdin"],
        check=True,
        input=acceptance_paths,
    )
    assert (backup / ORIGINAL).read_bytes() == RAW.replace(b"\n", b"\r\n")
    assert (windows / ORIGINAL).read_bytes() == RAW
    assert scan(windows)["status"] == "ok"
    assert git(windows, "write-tree") == index

    fresh = tmp_path / "fresh-windows-checkout"
    git(
        tmp_path,
        "clone",
        "-c",
        "core.autocrlf=true",
        "--branch",
        "data/football-feeds",
        str(remote),
        str(fresh),
    )
    assert (fresh / ORIGINAL).read_bytes() == RAW
    assert scan(fresh)["status"] == "ok"


def test_pinned_publication_keeps_legacy_acceptance_attributes(publication):
    remote, _, checkout, _, env = publication
    base = _seed_archive(publication)
    env["PUBLISH_EXPECTED_BASE"] = base
    (checkout / "state/teams.jsonl").write_bytes(b"reviewed data\n")

    result = execute(publication)

    assert result.returncode == 0, result.stderr
    assert (checkout / ".gitattributes").read_bytes() == ATTRIBUTES
    assert git(remote, "diff", "--name-only", base, "data/football-feeds") == "state/teams.jsonl"
