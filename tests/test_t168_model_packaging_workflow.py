"""Offline model relocation checks through the real workflow shell and fake Release API."""

import json
import os
import subprocess
import sys

import pytest
import responses

from test_publish_script import git
from test_stats_release import RELEASES, _monthly_inventory
from test_stats_workflow import WORKFLOW, condition, evaluate, jobs, script, step
from zucai.stats_release import ReleaseStore, validate_tag


@pytest.mark.parametrize(
    ("event", "operation", "prediction", "publication", "cancelled", "expected"),
    [
        ("schedule", "", "success", "success", False, True),
        ("workflow_dispatch", "daily", "success", "success", False, True),
        ("workflow_dispatch", "predict", "success", "success", False, False),
        ("workflow_dispatch", "digest", "success", "success", False, False),
        ("push", "daily", "success", "success", False, False),
        ("schedule", "", "failure", "success", False, False),
        ("schedule", "", "skipped", "", False, False),
        ("schedule", "", "success", "failure", False, False),
        ("schedule", "", "success", "success", True, False),
    ],
)
def test_model_packaging_only_after_daily_digest_and_published_predictions(
    event, operation, prediction, publication, cancelled, expected
):
    job = jobs()["digest"]
    package = step("Package frozen model copies", job)
    assert (
        evaluate(
            condition(package).replace("!cancelled()", repr(not cancelled)),
            **{
                "github.event_name": event,
                "inputs.operation": operation,
                "needs.scoreboard.outputs.forecast_publication": (
                    "success" if prediction == publication == "success" else ""
                ),
            },
        )
        is expected
    )
    assert job.index(step("Publish successful notification receipts", job)) < job.index(package)
    assert job.index(package) < job.index(step("Summarize GitHub API calls", job))
    assert "needs: [schedule-gate, apis, scoreboard, sporttery]" in job
    assert (
        "forecast_publication: ${{ needs.predict.outputs.model_packaging }}" in jobs()["scoreboard"]
    )
    predictor = jobs()["predict"]
    assert "model_packaging: ${{ steps.model_packaging_ready.outputs.publication }}" in predictor
    readiness = step("Mark published forecasts ready", predictor)
    assert "success() && steps.publish_confirmed_forecasts.outcome == 'success'" in readiness
    assert predictor.index(step("Keep frozen evidence", predictor)) < predictor.index(readiness)
    assert "continue-on-error: true" in package and "timeout-minutes: 15" in package
    assert "--max-seconds" in package and "timeout --signal=TERM --kill-after=2s" in package
    assert "ZUCAI_GITHUB_USAGE_FILE" in step("Set GitHub API budget", job)
    assert "write-football-feed-data" in WORKFLOW.read_text().split("jobs:\n", 1)[0]
    tail = WORKFLOW.with_name("football-stats-tail.yml").read_text()
    assert "workflows: [Football cloud feeds]" in tail and "group: write-football-feed-data" in tail


def _fake_collector(path):
    path.write_text(
        """#!/usr/bin/env bash
set -euo pipefail
if [[ "$1" != -m || "$2" != zucai.model_package_command ]]; then exec "$TEST_PYTHON" "$@"; fi
[[ "$3" == collect && "$4" == --archive && "$6" == --run-id ]]
[[ "$7" == 77-1 && "$8" == --max-seconds ]]
(( $9 > 0 && $9 < 900 ))
[[ "$GITHUB_STEP_SUMMARY" != "$TEST_REAL_SUMMARY" && "$ZUCAI_GITHUB_USAGE_FILE" == "$TEST_USAGE" ]]
archive=$5
[[ "$archive" != "$GITHUB_WORKSPACE/cloud-data" ]]
[[ ! -e "$archive/daily/failed-report.md" ]]
if [[ "$TEST_MODE" == timeout ]]; then exit 124; fi
if [[ "$TEST_MODE" != noop ]]; then
  printf '%s\\n' '{"verified":true}' > "$archive/models/packages.json"
  rm -- "$archive/models/40-1/model.pkl"
fi
if [[ "$TEST_MODE" == outside ]]; then
  printf '%s\\n' 'must not publish' > "$archive/state/outside.json"
fi
printf '%s\\n' "模型副本：离线样例 $TEST_MODE。" > "$GITHUB_STEP_SUMMARY"
if [[ "$TEST_MODE" == collect ]]; then exit 9; fi
"""
    )
    path.chmod(0o755)


@pytest.mark.parametrize(
    "mode", ["success", "noop", "collect", "publish", "outside", "timeout", "expired_job"]
)
def test_digest_model_step_publishes_index_and_removal_together(tmp_path, mode):
    project = WORKFLOW.parents[2]
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "app").symlink_to(project, target_is_directory=True)
    remote, source = tmp_path / "remote.git", root / "cloud-data"
    git(tmp_path, "init", "--bare", str(remote))
    git(tmp_path, "clone", str(remote), str(source))
    git(source, "checkout", "-b", "data/football-feeds")
    git(source, "config", "user.name", "Offline fixture")
    git(source, "config", "user.email", "offline@example.invalid")
    original = {
        "state/teams.jsonl": b"published teams\n",
        "matches/published.csv": b"published matches\n",
        "daily/latest.md": b"published digest\n",
        "feed_manifest.json": b"{}\n",
        "forecast_manifest.json": b"{}\n",
        "models/40-1/model.pkl": b"verified source model",
    }
    for key, raw in original.items():
        path = source / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    git(source, "add", ".")
    git(source, "commit", "-m", "published receipt and models")
    git(source, "push", "-u", "origin", "HEAD")
    base = git(source, "rev-parse", "HEAD")
    (source / "daily/failed-report.md").write_text("unpublished unrelated digest change\n")
    if mode == "publish":
        hook = remote / "hooks/pre-receive"
        hook.write_text("#!/bin/sh\necho offline refusal >&2\nexit 1\n")
        hook.chmod(0o755)

    tool_bin = tmp_path / "bin"
    tool_bin.mkdir()
    _fake_collector(tool_bin / "python")
    run_temp = tmp_path / "temp"
    run_temp.mkdir()
    summary, output, usage = (run_temp / name for name in ("summary.md", "output", "quota.jsonl"))
    environment = dict(
        os.environ,
        PATH=str(tool_bin) + os.pathsep + os.environ["PATH"],
        GITHUB_WORKSPACE=str(root),
        RUNNER_TEMP=str(run_temp),
        GITHUB_RUN_ID="77",
        GITHUB_RUN_ATTEMPT="1",
        GITHUB_STEP_SUMMARY=str(summary),
        GITHUB_OUTPUT=str(output),
        ZUCAI_GITHUB_USAGE_FILE=str(usage),
        TEST_USAGE=str(usage),
        TEST_MODE=mode,
        TEST_PYTHON=sys.executable,
        TEST_REAL_SUMMARY=str(summary),
        ZUCAI_GITHUB_DEADLINE="0" if mode == "expired_job" else "",
    )
    job = jobs()["digest"]
    result = subprocess.run(
        ["bash", "-c", script(step("Package frozen model copies", job))],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=20,
    )
    ref = "data/football-feeds"
    published = git(remote, "rev-parse", ref)
    if mode in {"success", "noop", "expired_job"}:
        assert result.returncode == 0, result.stderr
        if mode == "expired_job":
            assert "日报任务剩余时间不足，本班未开始归档" in summary.read_text()
        else:
            assert summary.read_text() == f"模型副本：离线样例 {mode}。\n"
    else:
        assert result.returncode != 0
        assert published == base
        if mode == "collect":
            assert summary.read_text() == "模型副本：离线样例 collect。\n"
            assert output.read_text() == "reported=true\n"
        else:
            assert not summary.exists()
            recovery = subprocess.run(
                ["bash", "-c", script(step("Record optional model packaging failure", job))],
                cwd=root,
                env=environment,
                capture_output=True,
                text=True,
                timeout=5,
                check=True,
            )
            assert recovery.stdout.count("本班归档未完成") == 1
            assert summary.read_text().count("本班归档未完成") == 1
    if mode == "success":
        assert git(remote, "rev-parse", f"{ref}^") == base
        changes = git(remote, "diff", "--name-status", base, published).splitlines()
        assert changes == ["D\tmodels/40-1/model.pkl", "A\tmodels/packages.json"]
        assert json.loads(git(remote, "show", f"{ref}:models/packages.json"))["verified"]
    else:
        assert published == base
    assert git(source, "rev-parse", "HEAD") == base
    assert len(git(source, "worktree", "list").splitlines()) == 1
    for key, raw in original.items():
        assert (source / key).read_bytes() == raw


@pytest.mark.parametrize(
    "tag",
    [
        "models-202612-0",
        "models-202612-1",
        "models-202613",
        "models-202612-02",
        "models-202612-100",
    ],
)
def test_model_release_tag_rejects_invalid_month_or_rollover(tag):
    with pytest.raises(ValueError, match="Release tag"):
        validate_tag(tag)


@responses.activate
def test_model_release_uses_normal_rollover_and_remaining_count():
    _monthly_inventory("models-202612", 11, 701)
    _monthly_inventory("models-202612-2", 12, 14)
    store = ReleaseStore("owner/repo", "synthetic-token")
    selection = store.select_monthly_release("models-202612")
    assert selection.tag == "models-202612-2"
    assert selection.usage() == {"tag": "models-202612-2", "used": 14}
    assert store.asset_usage(selection.tag) == selection.usage()
    validate_tag("models-202612-99")


@responses.activate
def test_model_lookup_paginates_releases_and_assets_without_touching_other_libraries(
    tmp_path, monkeypatch
):
    log = tmp_path / "github-usage.jsonl"
    monkeypatch.setenv("ZUCAI_GITHUB_USAGE_FILE", str(log))

    def page(url, number, payload):
        responses.get(
            url,
            match=[responses.matchers.query_param_matcher({"per_page": 100, "page": number})],
            json=payload,
        )

    repeated = {"name": "models-77-1.zip", "id": 1001}
    page(
        RELEASES,
        1,
        [
            {"tag_name": "models-202611", "id": 11},
            *[{"tag_name": "stats-raw-202612", "id": 30 + n} for n in range(99)],
        ],
    )
    page(
        RELEASES,
        2,
        [
            {"tag_name": "experiments-202612", "id": 9},
            {"tag_name": "models-202612-2", "id": 12},
        ],
    )
    page(
        f"{RELEASES}/11/assets",
        1,
        [{"name": f"models-{number}-1.zip", "id": number} for number in range(100, 200)],
    )
    page(f"{RELEASES}/11/assets", 2, [repeated])
    page(f"{RELEASES}/12/assets", 1, [dict(repeated, id=1002)])
    store = ReleaseStore("owner/repo", "synthetic-token")
    assert store.model_package_locations([]) == {}
    assert store.model_package_locations((repeated["name"], "models-81-1.zip")) == {
        repeated["name"]: ("models-202611", "models-202612-2"),
    }
    assert store.has_asset("models-202612-2", repeated["name"])
    assert not store.has_asset("models-202612-2", "models-81-1.zip")
    assert store.asset_usage("models-202611") == {"tag": "models-202611", "used": 101}
    assert len(responses.calls) == len(log.read_text().splitlines()) == 5
    assert {call.request.method for call in responses.calls} == {"GET"}
