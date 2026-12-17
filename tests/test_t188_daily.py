"""Offline daily restore, worker limits and write-free Actions trial."""

import json
import re
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy.exc import OperationalError

from sfc_publication_support import commit_report, prepare_remote
from test_cloud_predict import NOW, scheduled_archive  # noqa: F401
from test_injuries_storage import injury_database as injury_database
from test_injury_features import setup_complete
from test_stats_rows import LocalRelease
from test_stats_workflow import WORKFLOW, condition, evaluate, jobs
from test_t147_goal_pricing_publication import _add_release_technical_rows
from zucai import (
    cloud_predict,
    experimental_archive,
    forecast_archive,
    forecast_publication,
    job_technical,
    prediction_trial,
    previous_goal_pricing,
    run_resources,
)
from zucai.db import read_only_engine, session_scope
from zucai.digest_views import formal_fallback_lines
from zucai.features.injuries import InjuryLookup
from zucai.formal_model import FORMAL_MODEL_PATH, FormalModel
from zucai.predict.goal_pricing import technical
from zucai.predict.goal_pricing.health_check import Reads
from zucai.stats_release import sha256

RUN = "188-1"
LINUX = pytest.mark.skipif(sys.platform != "linux", reason="Actions Linux process accounting")


def test_paged_injury_read_preserves_health_inventory(injury_database):
    setup_complete(injury_database)
    reads = Reads()
    with reads.observe(), session_scope(read_only_engine(injury_database)) as session:
        rows = InjuryLookup(session, ("id", "league", "match_id"))
        assert rows and rows.get(1)["id"] == 1
    assert reads.columns["match_injuries"] == {"id", "league", "match_id"}


@pytest.fixture
def daily_job(scheduled_archive, tmp_path, monkeypatch):  # noqa: F811
    archive, params = scheduled_archive
    release = LocalRelease(tmp_path / "release")
    _add_release_technical_rows(archive, tmp_path, release)
    prepare_remote(archive, (NOW - timedelta(minutes=1)).isoformat())
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    monkeypatch.setenv("ZUCAI_RESOURCE_LOG", str(tmp_path / "resources"))
    monkeypatch.setattr(cloud_predict, "_now", lambda: NOW)
    selected = FormalModel("goal-pricing", "t148-v1", previous_version="t142-v1")
    monkeypatch.setattr(cloud_predict, "load_formal_model", lambda **kw: selected)
    worker = cloud_predict._goal_worker

    def clocked_worker(directory, request, timeout):
        request["generated_utc"] = NOW.isoformat()
        return worker(directory, request, timeout)

    monkeypatch.setattr(cloud_predict, "_goal_worker", clocked_worker)
    return archive, params, tmp_path / "production", release


def _confirm(archive, monkeypatch, **options):
    published = cloud_predict._now() + timedelta(seconds=2)
    commit_report(archive, (published - timedelta(seconds=1)).isoformat())
    forecast_publication.confirm_publication(archive, clock=lambda: published, **options)
    commit_report(archive, published.isoformat())
    monkeypatch.setattr(cloud_predict, "_now", lambda: published + timedelta(seconds=1))


def test_one_real_restore_across_publication_and_both_background_readers(daily_job, monkeypatch):
    archive, params, state, release = daily_job
    restored = []
    restore = technical.restore_rows

    def count(*args, **kwargs):
        restored.append(args[0])
        return restore(*args, **kwargs)

    monkeypatch.setattr(technical, "restore_rows", count)
    monkeypatch.setattr(experimental_archive, "restore_rows", count)
    # Run the restore worker inline so the counter sees the actual restore_rows call.
    monkeypatch.setattr(
        job_technical, "supervise", lambda cmd, *a, **kw: job_technical._restore(Path(cmd[-1]))
    )
    result = cloud_predict.run(
        archive, params, RUN, production_state=state, technical_cache=release.root
    )
    # This 24-match sample has no injury fit. Exercise a real second attempt.
    assert result["formal_fallback_reason"] == "goal_pricing_version_unavailable"
    assert result["formal_model_version"] == "t142-v1"
    _confirm(archive, monkeypatch)
    prior = previous_goal_pricing.run(archive, RUN, state, code_sha="a" * 40)
    for entry in prior["forecasts"].values():
        doc = json.loads((archive / entry["goal_pricing_previous_path"]).read_bytes())
        assert doc["technical_rows"]["match_stats"] == 48
        assert doc["reason_code"] is None
    _confirm(archive, monkeypatch, previous_goal_run=RUN)
    cloud_predict.run_dixon_coles(archive, RUN, state, params=params)
    _confirm(archive, monkeypatch, dixon_coles_run=RUN)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cloud_predict",
            "experiments",
            "--archive",
            str(archive),
            "--run-id",
            RUN,
            "--production-state",
            str(state),
            "--params",
            str(params),
            "--offline-experiments",
        ],
    )
    cloud_predict.main()
    result = forecast_archive.verify_forecasts(archive)["runs"][RUN]
    for item in ("asset", "checksum_asset"):
        receipt = result["experimental_release"][item]
        path = state / "offline-experiments" / receipt["tag"] / receipt["name"]
        assert sha256(path) == receipt["sha256"]
    root = state / "technical"
    database = root / "restored.db"
    assert restored == [database]
    assert sha256(database) in job_technical.final_check(state)
    engine = read_only_engine(database)
    try:
        with engine.connect() as connection, pytest.raises(OperationalError, match="readonly"):
            connection.exec_driver_sql("DELETE FROM match_stats")
    finally:
        engine.dispose()
    for path in [
        state / "zucai.db",
        root / technical._PROOF,
        root / "state/stats_rows_manifest.json",
        database,
    ]:
        before = path.read_bytes()
        path.chmod(0o600)
        path.write_bytes(before + b" ")
        with pytest.raises(technical.TechnicalRestoreError, match="校验失败"):
            job_technical.verified(root, state / "zucai.db", result)
        if path == database:
            assert "已变化" in job_technical.final_check(state)
        path.write_bytes(before)
    receipt = root / "receipt.json"
    data = json.loads(receipt.read_bytes())
    data["rows"]["match_stats"] += 1
    receipt.write_text(json.dumps(data))
    with pytest.raises(technical.TechnicalRestoreError, match="行数"):
        job_technical.verified(root, state / "zucai.db", result)


def test_restore_timeout_goes_straight_to_dixon_and_records_reason(daily_job, monkeypatch):
    archive, params, state, release = daily_job
    monkeypatch.setattr(cloud_predict, "_goal_worker", lambda *a: pytest.fail("model attempted"))
    result = cloud_predict.run(
        archive,
        params,
        RUN,
        production_state=state,
        technical_cache=release.root,
        restore_timeout=0.001,
    )
    assert result["formal_model"] == "dixon-coles"
    assert result["formal_fallback_reason"] == "technical_restore_timeout"
    assert "formal_previous_fallback_reason" not in result
    assert "技术统计还原超时" in formal_fallback_lines(result)[0]
    _confirm(archive, monkeypatch)
    background = cloud_predict.run_goal_pricing(archive, RUN, state, code_sha="a" * 40)
    for entry in background["forecasts"].values():
        goal = json.loads((archive / entry["goal_pricing_path"]).read_bytes())
        assert goal["reason_code"] == "technical_restore_timeout"


@LINUX
@pytest.mark.parametrize("both", [False, True])
def test_actual_model_memory_fallback_survives(daily_job, tmp_path, both):
    archive, params, state, release = daily_job
    result = cloud_predict.run(
        archive,
        params,
        RUN,
        production_state=state,
        technical_cache=release.root,
        memory_limit_mb=1,
        previous_memory_limit_mb=1 if both else 1000,
    )
    assert result["formal_fallback_reason"] == "goal_pricing_memory"
    assert "内存超过上限" in formal_fallback_lines(result)[0]
    if both:
        assert result["formal_previous_fallback_reason"] == "goal_pricing_memory"
        assert result["formal_model"] == "dixon-coles"
    else:
        assert result["formal_model_version"] == "t142-v1"
    run_resources.summarize(state)
    summary = (tmp_path / "summary").read_text()
    assert "内存峰值" in summary and "正式阶段父进程" in summary
    assert "上一任接班" in summary and "技术库还原后和收工时 SHA256 相同" in summary
    assert (tmp_path / "resources").read_text().count("内存超过上限 ⚠") == 1 + both


@LINUX
def test_descendant_rss_limit_and_timeouts_are_distinct(tmp_path, monkeypatch, caplog):
    log = tmp_path / "log"
    monkeypatch.setenv("ZUCAI_RESOURCE_LOG", str(log))
    child = "import time; x=bytearray(60_000_000); time.sleep(30)"
    worker = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {child!r}])"
    with pytest.raises(run_resources.MemoryExceeded):
        run_resources.supervise(
            [sys.executable, "-c", worker], "模型", timeout=10, limit=50_000_000
        )
    assert "资源提醒 模型 内存超过上限" in caplog.text
    with pytest.raises(subprocess.TimeoutExpired):
        run_resources.supervise(
            [sys.executable, "-c", child], "还原", timeout=0.02, warn_seconds=0.02
        )
    assert "资源提醒 还原 超时" in caplog.text
    assert len(log.read_text().splitlines()) == 2


@pytest.mark.parametrize(
    "option", ["memory_limit_mb", "previous_memory_limit_mb", "restore_timeout"]
)
def test_actions_does_not_accept_resource_overrides(tmp_path, monkeypatch, option):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    with pytest.raises(ValueError, match="仅用于离线"):
        cloud_predict.run(tmp_path, None, RUN, **{option: 1})


def test_offline_experiments_require_job_receipt_and_reject_actions(tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    with pytest.raises(ValueError, match="本班"):
        cloud_predict.run_experiments(tmp_path, None, RUN, tmp_path, offline_experiments=True)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    with pytest.raises(ValueError, match="仅用于离线"):
        cloud_predict.run_experiments(tmp_path, None, RUN, tmp_path, offline_experiments=True)


def test_trial_workflow_has_no_write_or_data_credentials():
    job = jobs()["trial"]
    assert "contents: read" in job and "secrets." not in job and "TOKEN" not in job
    assert "retention-days: 14" in job and "actions/upload-artifact" in job
    assert "ref: data/football-feeds" in job and job.count("persist-credentials: false") == 2
    assert "fromJSON(inputs.options" in job and "zucai.prediction_trial" in job
    for forbidden in (
        "publish",
        "forecast_publication",
        "release",
        "push",
        "--formal-model",
        "_KEY",
    ):
        assert forbidden not in job
    group = re.search(r"^  group: \$\{\{ (.*?) \}\}$", WORKFLOW.read_text(), re.M)[1]
    assert evaluate(group, **{"inputs.operation": "trial"}) == "football-feed-trial-12-3"


@pytest.mark.parametrize("reference", ["football-ingest-run-test", "football-ingest-verify-test"])
def test_trial_never_activates_legacy_data_writers(reference):
    assert {
        key
        for key, job in jobs().items()
        if evaluate(condition(job), **{"inputs.operation": "trial", "github.ref_name": reference})
    } == {"trial"}


def test_cli_memory_exit_and_warning_threshold(monkeypatch, tmp_path, caplog):
    def exceed(*args, **kwargs):
        raise run_resources.MemoryExceeded

    monkeypatch.setattr(run_resources, "supervise", exceed)
    monkeypatch.setenv("ZUCAI_RESOURCE_LOG", str(tmp_path / "resources"))
    assert run_resources.main(["--stage", "实验", "--", "worker"]) == 86
    monkeypatch.setattr(run_resources.time, "monotonic", lambda: 7561)
    run_resources._record("采集", 0, 100, 0, "完成", seconds=run_resources.APIS_SECONDS)
    assert "资源提醒 采集" in caplog.text
    assert "70%" in (tmp_path / "resources").read_text()


def test_trial_uses_copy_and_never_writes_source_or_pointer(daily_job, tmp_path, monkeypatch):
    archive, params, _, release = daily_job

    def contents():
        return {
            path.relative_to(archive): sha256(path) for path in archive.rglob("*") if path.is_file()
        }

    before, pointer = contents(), FORMAL_MODEL_PATH.read_bytes()
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("ZUCAI_OPERATION", "trial")
    monkeypatch.setattr(job_technical, "_PublicAttachments", lambda: release)
    monkeypatch.setattr(
        job_technical, "supervise", lambda cmd, *a, **kw: job_technical._restore(Path(cmd[-1]))
    )
    out = tmp_path / "results"
    result = prediction_trial.trial(archive, "t142-v1", RUN, out, params=params)
    assert result["formal_model_version"] == "t142-v1"
    assert len(list(out.glob("*/forecast.json"))) == len(list(out.glob("*/goal_pricing.json"))) == 2
    assert before == contents() and pointer == FORMAL_MODEL_PATH.read_bytes()
    with pytest.raises(ValueError):
        prediction_trial.trial(archive, "../bad", RUN, out, params=params)


def test_trial_downloads_only_public_assets_without_api_or_credentials(tmp_path, monkeypatch):
    import responses

    monkeypatch.setenv("GITHUB_REPOSITORY", "sample/repository")
    monkeypatch.setenv("GITHUB_TOKEN", "unused-offline-fixture")
    release = job_technical._PublicAttachments()
    url = "https://github.com/sample/repository/releases/download/stats-raw-202611/rows.zst"
    with responses.RequestsMock() as server:
        server.get(url, status=302, headers={"Location": "https://example.invalid/signed"})
        server.get("https://example.invalid/signed", body=b"local-fixture")
        path = release.download("stats-raw-202611", "rows.zst", tmp_path / "rows")
        assert path.read_bytes() == b"local-fixture"
        assert len(server.calls) == 2
        assert all("Authorization" not in call.request.headers for call in server.calls)
        with pytest.raises(ValueError):
            release.download("stats-raw-202611", "../bad", tmp_path / "bad")


@pytest.mark.parametrize(("previous", "expected"), [(None, [45]), ("t148-v1", [35, 10])])
def test_model_budgets_exclude_restore(tmp_path, monkeypatch, previous, expected):
    attempts = []

    def compute(*args, formal, formal_deadline, budget_start, restore_timeout, **options):
        assert restore_timeout == 1200
        if formal.name == "goal-pricing":
            attempts.append((formal_deadline - budget_start) / 60)
            raise cloud_predict._FormalGoalFailed("goal_pricing_timeout")
        return formal.fields()

    monkeypatch.setattr(cloud_predict, "_run_formal", compute)
    selected = FormalModel("goal-pricing", "t164-pre", previous_version=previous)
    cloud_predict._run_selected(tmp_path, None, RUN, selected, feed_commit="a" * 40)
    assert attempts == pytest.approx(expected)
    assert (
        sum(attempts) * 60 + 1200 + cloud_predict.DIXON_FALLBACK_RESERVE_SECONDS
        <= cloud_predict.FORMAL_TIMEOUT_SECONDS
    )
