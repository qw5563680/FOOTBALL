"""Daily model packages with a fake Release and a local data-branch remote."""

import os
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_forecast_archive import staged_run
from zucai import model_package_command
from zucai.forecast_archive import MANIFEST, publish_forecasts, verify_forecasts
from zucai.model_package_command import collect_models, restore_model, verify_downloads
from zucai.model_packages import INDEX, load_packages, package_name
from zucai.stats_release import descriptor

NOW = datetime(2026, 12, 7, 14, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[1]


class Release:
    def __init__(self, root):
        self.root = root
        self.uploads = []
        self.interrupt = False
        self.corrupt = False
        self.elapsed = 0

    def has_asset(self, tag, name):
        return (self.root / tag / name).is_file()

    def model_package_locations(self, names):
        return {
            name: tuple(file.parent.name for file in sorted(self.root.glob(f"*/{name}")))
            for name in names
        }

    def asset_usage(self, tag):
        return {"tag": tag, "used": len(list((self.root / tag).glob("*.zip")))}

    def select_monthly_release(self, tag):
        return SimpleNamespace(tag=tag, usage=lambda: self.asset_usage(tag))

    def upload(self, tag, source):
        path = self.root / tag / source.name
        path.parent.mkdir(parents=True, exist_ok=True)
        assert not path.exists(), "attempt to re-upload an existing immutable Release file"
        shutil.copyfile(source, path)
        self.uploads.append((tag, source.name))
        self.elapsed += 901
        if self.interrupt:
            raise KeyboardInterrupt("upload acknowledgement not received")
        return descriptor(tag, path)

    def download(self, tag, name, dest):
        shutil.copyfile(self.root / tag / name, dest)
        if self.corrupt:
            with dest.open("ab") as stream:
                stream.write(b"bad download")
        return dest


@pytest.fixture
def archives(tmp_path):
    archive = tmp_path / "data"
    for n in range(1, 8):
        stage, run = staged_run(tmp_path / "staged", f"{n}-1", failed=n != 1)
        publish_forecasts(archive, stage, run)
    return archive, Release(tmp_path / "release")


def _tree(root):
    return {file.relative_to(root): file.read_bytes() for file in root.rglob("*") if file.is_file()}


def _runs(archive):
    return {path.name for path in (archive / "models").iterdir() if path.is_dir()}


def test_daily_current_first_and_keeps_current_latest_pointer_and_last_three(archives, tmp_path):
    archive, release = archives
    original_manifest = (archive / MANIFEST).read_bytes()
    old_model = (archive / "models/3-1/英超.train.json").read_bytes()
    all_bytes = _tree(archive)
    result = collect_models(archive, release, "2-1", clock=lambda: NOW)
    assert result == {
        "packaged": 7,
        "historical": 6,
        "retained": 5,
        "remaining": 0,
        "usage": {"tag": "models-202612", "used": 7},
        "reason": None,
    }
    assert release.uploads == [
        ("models-202612", package_name(run))
        for run in ("2-1", "1-1", "3-1", "4-1", "5-1", "6-1", "7-1")
    ]
    assert _runs(archive) == {"1-1", "2-1", "5-1", "6-1", "7-1"}
    assert (archive / MANIFEST).read_bytes() == original_manifest
    assert _tree(archive) == {
        key: value
        for key, value in all_bytes.items()
        if key.parts[:2] not in {("models", "3-1"), ("models", "4-1")}
    } | {Path(INDEX): (archive / INDEX).read_bytes()}
    assert verify_forecasts(archive) is not None
    assert verify_downloads(archive, release, ["3-1", "2-1", "3-1"]) == ["3-1", "2-1"]
    assert len(verify_downloads(archive, release)) == 7
    restore = restore_model(archive, tmp_path / "recover", release, "3-1")
    assert restore == tmp_path / "recover/models/3-1"
    assert (restore / "英超.train.json").read_bytes() == old_model
    with pytest.raises(FileExistsError):
        restore_model(archive, tmp_path / "recover", release, "3-1")

    # A retained, indexed historical copy is pruned once it is neither current nor recent.
    again = collect_models(archive, release, "7-1", clock=lambda: NOW)
    assert again["packaged"] == 0
    assert again["retained"] == 4 and _runs(archive) == {"1-1", "5-1", "6-1", "7-1"}
    assert len(release.uploads) == 7


def test_count_limit_keeps_unpacked_old_models(archives):
    archive, release = archives
    assert model_package_command.DAILY_LIMIT == 60
    report = collect_models(archive, release, "7-1", limit=2, clock=lambda: NOW)
    assert report["reason"] == "已到份数上限"
    assert report["packaged"] == 2 and report["remaining"] == 5
    assert _runs(archive) == {f"{i}-1" for i in range(1, 8)}
    assert list(load_packages(archive)) == ["7-1", "1-1"]


def test_time_limit_stops_after_verified_progress(archives):
    archive, release = archives
    assert model_package_command.DAILY_SECONDS == 900
    report = collect_models(archive, release, "7-1", timer=lambda: release.elapsed)
    assert report["reason"] == "已到时间上限"
    assert report["packaged"] == 1 and report["remaining"] == 6
    assert list(load_packages(archive)) == ["7-1"]
    assert _runs(archive) == {f"{i}-1" for i in range(1, 8)}


@pytest.mark.parametrize("failure", ["interrupted", "corrupt_download", "save"])
def test_failed_batch_leaves_entire_tree_and_resumes_without_uploading_again(
    archives, monkeypatch, failure
):
    archive, release = archives
    original = _tree(archive)
    with monkeypatch.context() as patch:
        if failure == "interrupted":
            release.interrupt = True
            expected = KeyboardInterrupt
        elif failure == "corrupt_download":
            release.corrupt = True
            expected = ValueError
        else:

            def reject(*args):
                raise OSError("model package index save failed")

            patch.setattr(model_package_command, "write_packages", reject)
            expected = OSError
        with pytest.raises(expected):
            collect_models(archive, release, "7-1", clock=lambda: NOW)
    assert _tree(archive) == original
    before = list(release.uploads)
    assert before
    release.interrupt = release.corrupt = False
    report = collect_models(archive, release, "7-1", clock=lambda: datetime(2027, 1, 1, tzinfo=UTC))
    assert report["packaged"] == 7
    assert release.uploads[: len(before)] == before
    assert len(release.uploads) == 7
    assert load_packages(archive)["7-1"]["tag"] == "models-202612"
    assert set(load_packages(archive)) == {f"{i}-1" for i in range(1, 8)}


def _git(path, *args):
    result = subprocess.run(
        ["git", "-C", str(path), *args], capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def _publish(archive, base):
    env = {
        **os.environ,
        "GITHUB_RUN_ID": "869",
        "GITHUB_RUN_ATTEMPT": "1",
        "PUBLISH_EXPECTED_BASE": base,
        "GITHUB_STEP_SUMMARY": str(archive.parent / "summary.md"),
        "GIT_ALLOW_PROTOCOL": "file",
    }
    return subprocess.run(
        ["bash", str(ROOT / "scripts/publish-football-feeds.sh")],
        cwd=archive,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_publish_failure_and_clean_checkout_retry_save_index_and_deletes_together(
    archives, tmp_path
):
    archive, release = archives
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "--bare", str(remote))
    _git(archive, "init", "-b", "data/football-feeds")
    for name in ("state", "matches"):
        (archive / name).mkdir()
        (archive / name / ".keep").touch()
    (archive / "feed_manifest.json").write_text("{}\n")
    _git(archive, "add", ".")
    _git(
        archive,
        "-c",
        "user.name=Offline",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "-m",
        "Original",
    )
    _git(archive, "remote", "add", "origin", str(remote))
    _git(archive, "push", "origin", "HEAD")
    ref = "refs/heads/data/football-feeds"
    before = _git(remote, "rev-parse", ref)
    collect_models(archive, release, "7-1", clock=lambda: NOW)
    hook = remote / "hooks/pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    rejected = _publish(archive, before)
    assert rejected.returncode != 0
    assert _git(remote, "rev-parse", ref) == before
    assert INDEX not in _git(remote, "ls-tree", "-r", "--name-only", ref).splitlines()
    retry = tmp_path / "retry"
    _git(tmp_path, "clone", "--branch", "data/football-feeds", str(remote), str(retry))
    hook.unlink()
    original = (retry / MANIFEST).read_bytes()
    collect_models(retry, release, "7-1", clock=lambda: NOW)
    assert len(release.uploads) == 7
    published = _publish(retry, before)
    assert published.returncode == 0, published.stderr
    assert len(_git(remote, "rev-list", f"{before}..{ref}").splitlines()) == 1
    actual = tmp_path / "published"
    _git(tmp_path, "clone", "--branch", "data/football-feeds", str(remote), str(actual))
    assert _runs(actual) == {"1-1", "5-1", "6-1", "7-1"}
    assert len(load_packages(actual)) == 7
    assert (actual / MANIFEST).read_bytes() == original
    assert verify_forecasts(actual)
