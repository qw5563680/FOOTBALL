"""Exercise the actual self-hosted runner steps, only in disposable workspaces."""

import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).parents[1] / ".github/workflows/football-feeds.yml"
CONFIG = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
JOBS = CONFIG["jobs"]
RUNNERS = ("jc-catalogue", "sporttery")
KEEP = ("42950468933", "44282122691", "44350174789", "50502997101")
START = "Clean old collection folders and check disk space"
FINISH = "Finish the current collection folder"


def steps(job):
    return {step.get("name"): step for step in JOBS[job]["steps"]}


def test_only_both_collection_jobs_have_the_same_inline_cleanup():
    assert CONFIG["env"]["PSExecutionPolicyPreference"] == "RemoteSigned"
    for name in (START, FINISH):
        assert {job for job in JOBS if name in steps(job)} == set(RUNNERS)
        a, b = (steps(job)[name] for job in RUNNERS)
        assert a["run"] == b["run"]
        for step in (a, b):
            assert step["shell"] == "powershell"
            assert step["run"].isascii()
            assert step["run"].startswith("try { [Console]::OutputEncoding")
            assert step["env"]["KEEP_RUNS"].split() == list(KEEP)
    env = steps("sporttery")[START]["env"]
    assert env == steps("jc-catalogue")[START]["env"]
    assert [env[k] for k in ("STOP_GB", "WARN_GB", "KEEP_DAYS", "CLEAN_MINUTES")] == [
        "5",
        "20",
        "7",
        "10",
    ]


@pytest.mark.parametrize("job", RUNNERS)
def test_checkout_publish_upload_and_cleanup_order(job):
    run = "${{ github.run_id }}-${{ github.run_attempt }}"
    assert JOBS[job]["env"]["WORK_DIR"] == f"work-{job}-{run}"
    pipeline = JOBS[job]["steps"]
    assert pipeline[0]["name"] == START
    assert "continue-on-error" not in pipeline[0]
    checkouts = [s for s in pipeline if s.get("uses", "").startswith("actions/checkout@")]
    assert [s["with"]["path"] for s in checkouts] == ["app", "cloud-data"]
    assert checkouts[1]["with"]["fetch-depth"] == 0
    (publish,) = [s for s in pipeline if "publish-football-feeds.sh" in s.get("run", "")]
    upload = [s for s in pipeline if s.get("uses", "").startswith("actions/upload-artifact@")]
    assert len(upload) == (2 if job == "sporttery" else 1)
    end = steps(job)[FINISH]
    for step in upload:
        assert pipeline.index(publish) < pipeline.index(step) < pipeline.index(end)
        assert step["with"]["retention-days"] == 90
        assert step["with"]["if-no-files-found"] == "ignore"
    assert end["if"] == "${{ always() }}"
    assert end["continue-on-error"] is True
    condition = " && ".join(f"steps.{s['id']}.outcome == 'success'" for s in upload)
    assert end["env"]["UPLOADED"] == "${{ " + condition + " }}"
    assert end["env"]["PUBLISHED"] == "${{ steps." + publish["id"] + ".outcome }}"


@pytest.fixture(scope="module")
def powershell():
    executable = shutil.which("pwsh")
    if executable is None and os.environ.get("GITHUB_ACTIONS") != "true":
        executable = shutil.which("powershell") if os.name == "nt" else None
        if not executable:
            pytest.skip("Install PowerShell to run the offline workspace cleanup tests")
    assert executable, "GitHub's ubuntu-latest check image must have pwsh"
    return executable


@pytest.fixture
def run_step(tmp_path, powershell):
    def run(job="sporttery", name=START, **overrides):
        step = steps(job)[name]
        script = tmp_path / "runner.ps1"
        script.write_text(
            "$ErrorActionPreference = 'stop'\n"
            + step["run"]
            + "\nif ((Test-Path -LiteralPath variable:\\LASTEXITCODE)) { exit $LASTEXITCODE }\n",
            encoding="ascii",
        )
        env = {
            **os.environ,
            "PSExecutionPolicyPreference": CONFIG["env"]["PSExecutionPolicyPreference"],
            **step["env"],
            "WORK_DIR": f"work-{job}-100-1",
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
            "POWERSHELL_TELEMETRY_OPTOUT": "1",
            # The real disk can be small. Only threshold tests should depend on free space.
            "STOP_GB": "0",
            "WARN_GB": "0",
            **overrides,
        }
        return subprocess.run(
            [powershell, "-NoProfile", "-NonInteractive", "-File", str(script)],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            timeout=45,
            encoding="utf-8",
        )

    return run


def folder(root, name, days=9):
    path = root / name
    path.mkdir()
    (path / "row").write_bytes(b"saved")
    stamp = time.time() - days * 86400
    os.utime(path, (stamp, stamp))
    return path


@pytest.mark.parametrize("job", RUNNERS)
def test_only_expired_or_uploaded_real_work_folders_are_removed(tmp_path, run_step, job):
    for name in (
        "work-other-1-1",
        "work-sporttery-abc-1",
        "app",
        "cloud-data",
        "work-sporttery-1-1-old",
        "work-Sporttery-1-1",
        f"work-{job}-100-1",
    ):
        folder(tmp_path, name)
    hidden = tmp_path / "cloud-data/.git"
    hidden.mkdir()
    with (hidden / "pack").open("wb") as pack:
        pack.truncate(128 * 1024**2)
    (tmp_path / "work-sporttery-55-1").touch()
    protected = [folder(tmp_path, f"work-sporttery-{run}-2") for run in KEEP]
    protected[1].with_suffix(".uploaded").touch()
    recent = folder(tmp_path, "work-jc-catalogue-2-1", 1)
    failed = folder(tmp_path, "work-jc-catalogue-3-1")
    failed.with_suffix(".keep").touch()
    failed.with_suffix(".uploaded").touch()
    old = folder(tmp_path, "work-sporttery-4-1")
    folder(old, "raw").joinpath("row").chmod(0o444)
    stamp = time.time() - 9 * 86400
    os.utime(old, (stamp, stamp))
    uploaded = folder(tmp_path, "work-jc-catalogue-5-1", 0)
    marker = uploaded.with_suffix(".uploaded")
    marker.touch()
    before = set(tmp_path.iterdir())
    result = run_step(job)
    assert result.returncode == 0, result.stderr
    assert before - set(tmp_path.iterdir()) == {old, uploaded, marker}
    assert re.search(
        r"T244 found=8 deleted=2 kept=6 free_before_gb=\d+\.\d+ free_after_gb=\d+\.\d+ "
        r"cloud_data_gb=0\.1",
        result.stdout,
    )
    line = (tmp_path / "summary").read_text(encoding="utf-8-sig").strip()
    assert line in result.stdout and "找到 8" in line and "删掉 2" in line and "保留 6" in line
    assert str(tmp_path) not in line
    for path in [*protected, recent, failed]:
        assert path.name in line and (path / "row").read_bytes() == b"saved"


def test_never_follow_links_and_retry_partial_deletion(tmp_path, run_step):
    other = folder(tmp_path, "unrelated")
    link = tmp_path / "work-sporttery-2-1"
    link.symlink_to(other, target_is_directory=True)
    if os.utime in os.supports_follow_symlinks:
        old = time.time() - 9 * 86400
        os.utime(link, (old, old), follow_symlinks=False)
    recent = folder(tmp_path, "work-sporttery-6-1", 0)
    recent.with_suffix(".uploaded").symlink_to(other / "row")
    real = folder(tmp_path, "work-sporttery-3-1", 0)
    marker = real.with_suffix(".uploaded")
    marker.touch()
    (real / "linked").symlink_to(other, target_is_directory=True)
    result = run_step()
    assert result.returncode == 0, result.stderr
    assert link.is_symlink() and marker.is_file() and (other / "row").is_file()
    assert real.name in result.stdout
    assert (recent / "row").is_file() and recent.with_suffix(".uploaded").is_symlink()
    (real / "linked").unlink()
    assert run_step().returncode == 0
    assert not real.exists() and not marker.exists()


@pytest.mark.parametrize("minutes", ["0", "invalid"])
def test_timeout_and_cleanup_errors_leave_old_folders(tmp_path, run_step, minutes):
    old = folder(tmp_path, "work-sporttery-1-2")
    first = folder(tmp_path, "work-sporttery-9-1", 14)
    result = run_step(CLEAN_MINUTES=minutes)
    assert result.returncode == 0 and (old / "row").is_file(), result.stderr
    assert "deleted=0" in result.stdout
    if minutes == "invalid":
        assert "::warning::" in result.stdout
    else:
        assert (first / "row").is_file()
        assert result.stdout.index(first.name) < result.stdout.index(old.name)


@pytest.mark.parametrize("stop", [True, False])
def test_low_disk_after_cleanup_and_missing_cloud_data(tmp_path, run_step, stop):
    old = folder(tmp_path, "work-sporttery-1-2")
    huge = "999999999"
    result = run_step(STOP_GB=huge if stop else "0", WARN_GB=huge)
    assert (result.returncode != 0) == stop, result.stderr
    assert not old.exists()
    assert "T244 found=1 deleted=1 kept=0" in result.stdout
    assert "cloud_data_gb=unknown" in result.stdout
    summary = (tmp_path / "summary").read_text(encoding="utf-8-sig")
    assert "量不了" in summary
    if stop:
        assert "::error::" in result.stdout and "不够跑这一班" in summary
    else:
        assert "::warning::" in result.stdout and "请清理" in summary


def test_unwritable_summary_is_not_a_failed_job(tmp_path, run_step):
    result = run_step(GITHUB_STEP_SUMMARY=str(tmp_path))
    assert result.returncode == 0, result.stderr
    assert "::warning::" in result.stdout and "T244 found=0" in result.stdout


@pytest.mark.parametrize("job", RUNNERS)
@pytest.mark.parametrize(
    "uploaded,published,expected",
    [
        ("false", "success", "keep"),
        ("false", "skipped", "keep"),
        ("true", "failure", "later"),
        ("true", "skipped", "later"),
        ("true", "success", "deleted"),
        ("true", "success", "absent"),
    ],
)
def test_finish_only_uses_this_run_and_both_outcomes(
    tmp_path, run_step, job, uploaded, published, expected
):
    other = folder(tmp_path, f"work-{job}-100-2")
    current = tmp_path / f"work-{job}-100-1"
    if expected != "absent":
        folder(tmp_path, current.name, 0)
    result = run_step(job, FINISH, UPLOADED=uploaded, PUBLISHED=published)
    assert result.returncode == 0, result.stderr
    assert (other / "row").is_file()
    assert current.exists() == (expected in ("keep", "later"))
    assert not current.with_suffix(".uploaded").exists()
    marker = current.with_suffix(".keep")
    if expected == "keep":
        assert marker.read_bytes() == b""
    else:
        assert not marker.exists()
    if expected != "absent":
        assert current.name in result.stdout and str(tmp_path) not in result.stdout
    else:
        assert not result.stdout


def test_finish_retains_uploaded_marker_until_next_cleanup(tmp_path, run_step):
    other = folder(tmp_path, "outside")
    work = folder(tmp_path, "work-sporttery-100-1", 0)
    (work / "link").symlink_to(other, target_is_directory=True)
    result = run_step("sporttery", FINISH, UPLOADED="true", PUBLISHED="success")
    assert result.returncode == 0, result.stderr
    assert work.with_suffix(".uploaded").read_bytes() == b""
    assert (other / "row").is_file() and work.name in result.stdout
    (work / "link").unlink()
    assert run_step("jc-catalogue").returncode == 0
    assert not work.exists() and not work.with_suffix(".uploaded").exists()
