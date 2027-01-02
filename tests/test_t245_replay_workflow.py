"""Offline Actions runner, artifact transport and quota boundary tests for T245."""

import io
import json
import os
import subprocess
import sys
import tarfile
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests
import responses
import yaml
import zstandard

from test_injuries_archive import archived_injury_database as archived_injury_database
from test_injuries_storage import injury_database as injury_database
from zucai.artifact_github import restore_reserve
from zucai.github_api import GitHubRateLimited
from zucai.predict.goal_pricing import t245_restore as jobs

WORKFLOW = Path(__file__).parents[1] / ".github/workflows/t164-replay.yml"
OPTIONS = dict(
    version="t164-v99",
    trial_weeks="1:3,9:3",
    sizes="4,0,2",
    leg_minutes=315,
    stop_first="",
    readiness="",
    data_commit="a" * 40,
    source_pr="T245",
    as_of="2026-12-27T00:00Z",
)
QUOTA_URL = "https://api.github.com/rate_limit"


def _workflow():
    return yaml.load(WORKFLOW.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


def test_only_manual_read_only_jobs_share_one_pinned_clock_and_kit():
    doc = _workflow()
    assert list(doc["on"]) == ["workflow_dispatch"]
    assert doc["permissions"] == {"contents": "read"}
    assert "secrets." not in WORKFLOW.read_text(encoding="utf-8")
    assert doc["concurrency"]["group"] == "t164-offline-replay"
    assert doc["env"]["OPENBLAS_CORETYPE"] == "Haswell"
    assert doc["env"]["NPY_DISABLE_CPU_FEATURES"] == "X86_V4 AVX512_ICL AVX512_SPR"
    all_jobs = doc["jobs"]
    legs = [f"select{i}" for i in range(1, 10)]
    assert list(all_jobs) == [*legs, "restore", "shard", "finish"]
    for prev, next_job in zip(legs[:-1], legs[1:], strict=True):
        assert all_jobs[next_job]["needs"] == prev
        assert all_jobs[next_job]["if"] == f"needs.{prev}.outputs.done == 'false'"
    assert all_jobs["restore"]["needs"] == legs
    assert "contains(needs.*.outputs.done, 'true')" in all_jobs["restore"]["if"]
    assert all_jobs["shard"]["needs"] == "restore"
    assert all_jobs["finish"]["needs"] == ["restore", "shard"]
    strategy = all_jobs["shard"]["strategy"]
    assert strategy["fail-fast"] == "false"
    same = "needs.restore.outputs.attempt == github.run_attempt"
    assert strategy["max-parallel"] == "${{ " + same + " && 10 || 1 }}"
    assert all_jobs["restore"]["outputs"]["attempt"] == "${{ github.run_attempt }}"
    assert all_jobs["shard"]["env"]["RESTORE_ATTEMPT"] == "${{ needs.restore.outputs.attempt }}"
    databases = []
    for job, data in all_jobs.items():
        assert "permissions" not in data and data["runs-on"] == "ubuntu-26.04"
        assert int(data["timeout-minutes"]) < 360
        steps = data["steps"]
        assert steps[0]["run"].startswith('echo "T245_STARTED=$(date +%s)')
        assert steps[1]["with"]["ref"] == "${{ inputs.code_commit }}"
        assert steps[2]["with"]["ref"] == "${{ inputs.data_commit }}"
        assert "sparse-checkout" not in steps[2]["with"]
        assert steps[3]["with"]["python-version"] == "3.12.16"
        for name in ("numpy==2.5.5", "scipy==1.18.1", "pandas==3.1.2", "SQLAlchemy==2.1.10"):
            assert name in steps[4]["run"]
        before, after = [i for i, s in enumerate(steps) if "quota(" in s.get("run", "")]
        for i, s in enumerate(steps):
            if s.get("uses", "").startswith("actions/download-artifact"):
                assert before < i < after
                assert "github-token" not in s["with"]
            if not s.get("uses", "").startswith("actions/upload-artifact"):
                continue
            info = s["with"]
            if "database.tar.zst" in info["path"]:
                assert info["retention-days"] == "1"
                databases.append(job)
            else:
                expected = 90 if job == "finish" else 3
                assert f"inputs.trial_weeks && 1 || {expected} " in info["retention-days"]
                assert "data/" not in info["path"]
    assert databases == ["restore"]


def test_shard_artifact_keeps_the_attempt_and_retries_read_all_prior_copies():
    steps = _workflow()["jobs"]["shard"]["steps"]
    (upload,) = (s for s in steps if s.get("uses", "").startswith("actions/upload-artifact"))
    assert upload["with"]["name"] == "t245-part-${{ matrix.id }}-try-${{ github.run_attempt }}"
    (prior,) = (s for s in steps if s.get("with", {}).get("path") == "prior")
    assert prior["if"] == "needs.restore.outputs.attempt != github.run_attempt"
    assert prior["with"]["pattern"] == "t245-part-${{ matrix.id }}-try-*"


def test_shards_start_in_the_attempt_that_restored_the_database(tmp_path, monkeypatch):
    from zucai.predict.goal_pricing import t164_replay

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RESTORE_ATTEMPT", "2")
    monkeypatch.setattr(t164_replay, "read_lock", Mock())
    monkeypatch.setattr(jobs, "sha256", lambda _: t164_replay.T157_SELECTION_SHA)
    restore = Mock(side_effect=RuntimeError("串行还原"))
    monkeypatch.setattr(jobs, "guarded_restore", restore)
    part = {"id": "holdout-1"}
    trial = dict(OPTIONS, stop_first=part["id"])
    with pytest.raises(ValueError, match="试跑按要求第一次停下"):
        jobs._work("shard", trial, part, 2, "holdout-1-try-2")
    with pytest.raises(ValueError, match="首轮缺少整库附件"):
        jobs._work("shard", OPTIONS, part, 2, "holdout-1-try-2")
    restore.assert_not_called()
    with pytest.raises(RuntimeError, match="串行还原"):
        jobs._work("shard", trial, part, 3, "holdout-1-try-3")
    restore.assert_called_once_with(jobs.ARCHIVE, jobs.DB.parent)


def test_deadline_is_from_job_begin(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for key, value in dict(
        GITHUB_JOB="select2",
        GITHUB_RUN_ATTEMPT="1",
        REPLAY_INPUTS=json.dumps(OPTIONS),
        T245_STARTED="100",
    ).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(jobs, "time", SimpleNamespace(time=lambda: 500))
    monkeypatch.setattr(jobs, "_instructions", lambda: None)
    monitor = Mock(return_value=True)
    monkeypatch.setattr(jobs, "_monitor", monitor)
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    jobs.workflow(False)
    assert monitor.call_args.args[1] == 100 + 315 * 60
    assert (tmp_path / "output").read_text(encoding="utf-8") == "done=true\n"
    with pytest.raises(RuntimeError, match="限时太短"):
        jobs._relay("select2", False, 0)
    file = jobs.CHECKPOINT / "_candidate_week/params/week.json"
    file.parent.mkdir(parents=True)
    file.write_bytes(b"[]")
    jobs._relay("select2", False, 0)
    assert (tmp_path / "output").read_text(encoding="utf-8").endswith("done=false\n")
    with pytest.raises(RuntimeError, match="九棒"):
        jobs._relay("select9", False, 0)


def test_only_timeout_is_a_handoff():
    assert not jobs._monitor([sys.executable, "-c", "import time; time.sleep(60)"], 0, {})
    with pytest.raises(subprocess.CalledProcessError):
        jobs._monitor([sys.executable, "-c", "raise SystemExit(124)"], jobs.time.time() + 10, {})


def test_ranges_split_every_week_once():
    windows = [["2025-01"] * 3 + ["2025-02"] * 4 + ["2025-03"] * 42, ["2026-10"] * 26]
    tasks = jobs.plan(windows, [4, 0, 2])
    assert len(tasks) == 30 and tasks[0]["weeks"] == 3
    assert sum(t["phase"] == "ablation" for t in tasks) == 4
    smaller = jobs.plan(windows, [4, 3, 2])
    for feature in ("fouls", "offsides", "saves", "goals_prevented"):
        spans = [
            range(t["first_week"], t["first_week"] + t["weeks"])
            for t in smaller
            if t.get("feature") == feature
        ]
        assert max(map(len, spans)) == 3
        assert [n for span in spans for n in span] == list(range(1, 27))
    with pytest.raises(ValueError, match="真跑"):
        jobs.validate(dict(OPTIONS, version="t164-v1", trial_weeks="", stop_first="holdout-1"))
    real = dict(OPTIONS, version="t164-v1", trial_weeks="", readiness="{}")
    jobs.validate(real)
    for wrong in (dict(version="t164-v99"), dict(readiness=""), dict(readiness="   ")):
        with pytest.raises(ValueError, match="真跑须填"):
            jobs.validate(real | wrong)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_TOKEN", "offline")
    monkeypatch.setenv("GITHUB_REPOSITORY", "fixture/repo")
    monkeypatch.setenv("ZUCAI_GITHUB_RESERVE", "0")
    manifest = {"row_shards": [{"tag": "stats-raw-202611"}], "injury_receipts": []}
    path = jobs.ARCHIVE / jobs.ROWS
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(manifest), encoding="utf-8")
    reserve = restore_reserve(manifest, {})
    waits = []
    monkeypatch.setattr(
        jobs, "time", SimpleNamespace(time=lambda: 1000 + sum(waits), sleep=waits.append)
    )
    attempts = []

    def restored(archive, root, release):
        assert archive == jobs.ARCHIVE
        assert int(os.environ["ZUCAI_GITHUB_RESERVE"]) == release._api.reserve == reserve
        attempts.append(release)
        root.mkdir()

    monkeypatch.setattr(jobs, "_restore", restored)
    return reserve, waits, attempts


def _reply(remaining, reset=1059):
    return dict(resources=dict(core=dict(remaining=remaining, limit=5000, reset=reset)))


@pytest.mark.parametrize("initial,seconds", [("enough", 0), ("low", 60), ("unknown", 180)])
@responses.activate
def test_quota_checks_before_and_after(fake, initial, seconds):
    reserve, waits, attempts = fake
    if initial == "unknown":
        responses.get(QUOTA_URL, body=requests.ConnectionError("offline"))
    if initial == "low":
        responses.get(QUOTA_URL, json=_reply(reserve + reserve // 2 - 1))
    responses.get(QUOTA_URL, json=_reply(reserve + reserve // 2))
    responses.get(QUOTA_URL, json=_reply(reserve))
    jobs.guarded_restore(jobs.ARCHIVE, jobs.DB.parent)
    assert sum(waits) == seconds and len(attempts) == 1
    assert len(responses.calls) == 2 + int(bool(seconds))


def test_two_hour_wait_bound(fake, monkeypatch):
    _, waits, attempts = fake
    monkeypatch.setattr(jobs, "quota", lambda _: None)
    with pytest.raises(RuntimeError, match="2 小时"):
        jobs.guarded_restore(jobs.ARCHIVE, jobs.DB.parent)
    assert not attempts and sum(waits) == 7200


@pytest.mark.parametrize("failures", [1, 3])
def test_live_floor_is_obeyed_then_at_most_two_retries(fake, monkeypatch, failures):
    reserve, waits, attempts = fake
    original = jobs._restore

    def restore(archive, root, release):
        original(archive, root, release)
        if len(attempts) <= failures:
            release._api.quota["core"] = (reserve, None)
            with pytest.raises(GitHubRateLimited) as exc:
                release._api.request(lambda: pytest.fail("击穿预留"), reserve=True)
            raise ValueError("还原中断") from exc.value

    monkeypatch.setattr(jobs, "_restore", restore)
    monkeypatch.setattr(
        jobs, "quota", lambda label: (reserve if label == "还原后" else 5000, jobs.time.time() + 59)
    )
    if failures == 1:
        jobs.guarded_restore(jobs.ARCHIVE, jobs.DB.parent)
        assert len(attempts) == 2 and waits == [60]
    else:
        with pytest.raises(RuntimeError, match="重来两次"):
            jobs.guarded_restore(jobs.ARCHIVE, jobs.DB.parent)
        assert len(attempts) == 3 and waits == [60, 60]


@pytest.mark.parametrize("job", ["shard", "finish"])
def test_transport_has_no_release_calls_and_keeps_all_receipts(job, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    restore = Mock()
    monkeypatch.setattr(jobs, "guarded_restore", restore)
    root = tmp_path / "example"
    sidecar = root / "state/injuries_captures/capture.json.gz"
    sidecar.parent.mkdir(parents=True)
    sidecar.write_bytes(b"roster")
    (root / "zucai.db").write_bytes(b"database")
    (root / jobs.ROWS).write_text(
        json.dumps(
            dict(
                injury_receipts=[
                    dict(
                        relative_path=sidecar.relative_to(root).as_posix(),
                        sha256=jobs.sha256(sidecar),
                        size=6,
                    )
                ]
            )
        ),
        encoding="utf-8",
    )
    jobs.DATABASE_PACK.parent.mkdir()
    jobs.pack(root, jobs.DATABASE_PACK)
    jobs._obtain_database(job, job == "shard")
    assert jobs.check_injuries(jobs.DB) == 1
    assert jobs.DB.read_bytes() == b"database"
    (jobs.DB.parent / sidecar.relative_to(root)).unlink()
    with pytest.raises(ValueError, match="capture.json.gz"):
        jobs.check_injuries(jobs.DB)
    restore.assert_not_called()
    jobs.DATABASE_PACK.unlink()
    with pytest.raises(ValueError, match="首轮缺少整库附件"):
        jobs._obtain_database("shard", True)
    restore.assert_not_called()
    jobs._obtain_database(job, False)
    restore.assert_called_once_with(jobs.ARCHIVE, jobs.DB.parent)


@pytest.mark.parametrize("error", ["missing", "hash", "path"])
def test_corrupt_bundle_stops_at_bad_name(error, tmp_path):
    name = "../bad" if error == "path" else "state/evidence.json"
    raw = io.BytesIO()
    with tarfile.open(mode="w", fileobj=raw) as tar:
        for key, body in [
            ("files.json", json.dumps({name: [2, "a" * 64]}).encode()),
            (name, b"{}"),
        ]:
            header = tarfile.TarInfo(key)
            header.size = len(body)
            tar.addfile(header, io.BytesIO(body))
            if error == "missing":
                break
    bundle = tmp_path / "bundle"
    bundle.write_bytes(zstandard.ZstdCompressor().compress(raw.getvalue()))
    with pytest.raises(ValueError, match=name):
        jobs.unpack(bundle, tmp_path / "db")
    assert not (tmp_path / "bad").exists()


def test_two_cold_restores_and_one_transfer_share_the_same_proof(
    archived_injury_database, tmp_path, monkeypatch
):
    """Use both production restore steps with a local T38 Release, including a capture."""
    import test_t142_history as history
    from test_injuries_archive import LocalRelease, ingest, publish
    from test_t263_halves import write_halves
    from test_t263_strictness import write_referees
    from zucai.cloud_feeds import export_feeds
    from zucai.db import get_engine, session_scope
    from zucai.stats_audit import AUDIT_FIELDS, AUDIT_FILE

    db = archived_injury_database
    engine = get_engine(db)
    with session_scope(engine) as session:
        match = session.get(history.Match, "fd:older")
        monkeypatch.setattr(history, "TEAMS", (match.home_team_id, match.away_team_id))
        history._stat(session, match, "shots_on_goal", "home", 3, 4, provider="fd")
    engine.dispose()
    ingest(db)
    release = LocalRelease(tmp_path / "release")
    publish(db, tmp_path / "assets", release)
    (db.parent / AUDIT_FILE).write_text(",".join(AUDIT_FIELDS) + "\n", encoding="utf-8")
    write_referees(db.parent)
    write_halves(db.parent)
    archive = tmp_path / "archive"
    export_feeds(db, archive, date(2024, 9, 9), "offline")

    databases = [tmp_path / folder / "zucai.db" for folder in ("first", "second", "copy")]
    for path in databases[:2]:
        jobs._restore(archive, path.parent, release)
    package = tmp_path / "database.tar.zst"
    jobs.pack(databases[1].parent, package)
    jobs.unpack(package, databases[2].parent)
    proofs = []
    for path in databases:
        assert jobs.check_injuries(path) == 1
        proof = path.parent / "reconstruction.json"
        jobs.write_reconstruction(path, archive, OPTIONS["data_commit"], proof)
        proofs.append(proof.read_bytes())
    assert proofs[0] == proofs[1] == proofs[2]
