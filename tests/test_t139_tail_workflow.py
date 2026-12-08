"""T139 isolates backfill from the daily DAG and admits only completed daily chains."""

import os
import re
import subprocess
from pathlib import Path

import pytest

from test_stats_workflow import condition, evaluate, jobs, script, step
from zucai.stats_tail import daily_source, queue_waiting
from zucai.watchdog import DAILY_MARKER, GATE_RUN_TITLE

WORKFLOWS = Path(__file__).parents[1] / ".github/workflows"


def test_tail_trigger_and_shared_write_queue_are_separate_from_main():
    daily = (WORKFLOWS / "football-feeds.yml").read_text()
    tail = (WORKFLOWS / "football-stats-tail.yml").read_text()
    triggers = tail.split("\non:\n", 1)[1].split("\n\npermissions:", 1)[0]
    legacy = triggers.split("  workflow_dispatch:", 1)[0].rstrip()
    assert legacy == (
        "  workflow_run:\n"
        "    workflows: [Football cloud feeds]\n"
        "    branches: [main]\n"
        "    types: [completed]"
    )
    manual = triggers.split("  workflow_dispatch:\n", 1)[1]
    assert set(re.findall(r"^      (\w+):", manual, re.M)) == {
        "source_run_id",
        "source_run_attempt",
    }
    for name in ("source_run_id", "source_run_attempt"):
        field = manual.split(f"      {name}:\n", 1)[1].split("      source_", 1)[0]
        assert "required: true" in field and "type: string" in field
    admission, collector = tail.split("\n  collect:\n", 1)
    assert "github.event.workflow_run.head_repository.full_name == github.repository" in admission
    assert "python3 -m zucai.stats_tail admit" in admission
    assert "API_FOOTBALL_KEY" not in admission
    assert "needs: admission" in collector
    assert "needs.admission.outputs.allowed == 'true'" in collector
    assert "concurrency:\n      group: write-football-feed-data\n      queue: max" in collector
    assert "|| 'write-football-feed-data' }}\n  cancel-in-progress: false" in daily
    assert "cancel-in-progress: true" not in collector
    assert "timeout-minutes: 270" in collector
    assert "ref: data/football-feeds" in collector
    assert "python -m zucai.cloud_stats tail --archive ../cloud-data" in collector
    assert "Publish verified technical records and cursor" not in collector
    assert "if: ${{ always() }}" in step(
        "Keep technical originals and Release assets even on failure", collector
    )
    assert "steps.stats_tail.outcome != 'success'" in collector


def test_tail_queue_ignores_read_only_gates_and_checks_the_next_page():
    class Queue:
        root = "/repos/example/football/actions"

        def request(self, path, *, query):
            if "football-feeds.yml" in path and query["status"] == "queued":
                if query["page"] == 1:
                    return {
                        "total_count": 101,
                        "workflow_runs": [
                            {"id": i, "display_title": GATE_RUN_TITLE} for i in range(100)
                        ],
                    }
                return {"workflow_runs": [{"id": 120, "display_title": "Football cloud feeds"}]}
            return {"workflow_runs": []}

    assert queue_waiting(Queue(), 999)
    assert not queue_waiting(Queue(), 120)


def test_daily_collection_is_recent_only_and_does_not_depend_on_tail():
    daily_jobs = jobs()
    recent = step("Collect technical data from linked fixtures", daily_jobs["apis"])
    assert "python -m zucai.cloud_stats daily" in recent
    assert "--max-requests 300 --phase recent" in recent
    assert "zucai.cloud_stats backfill" in daily_jobs["stats-backfill"]
    assert set(daily_jobs) >= {"apis", "sporttery", "predict", "scoreboard", "digest"}
    assert all(
        "stats_tail" not in job and "stats-tail" not in job
        for name, job in daily_jobs.items()
        if name != "dispatch-stats-tail"
    )
    assert "needs: [digest]" in daily_jobs["dispatch-stats-tail"]
    assert "needs: [schedule-gate, apis, scoreboard, sporttery]" in daily_jobs["digest"]
    assert "Update monthly report Issue with today's exact Markdown" in daily_jobs["digest"]


class _Actions:
    root = "/repos/test/football/actions"

    def __init__(self, jobs):
        self.jobs = jobs
        self.lookups = []

    def listing(self, path, field):
        self.lookups.append((path, field))
        return self.jobs


@pytest.mark.parametrize(
    "event,manual_marker,digest_conclusion,admitted",
    [
        ("schedule", False, "success", True),
        ("schedule", False, "failure", True),
        ("schedule", False, "skipped", False),
        ("workflow_dispatch", True, "success", True),
        ("workflow_dispatch", True, "skipped", False),
        ("workflow_dispatch", False, "success", False),
        ("push", False, "success", False),
    ],
)
def test_tail_admission_uses_the_exact_completed_attempt(
    event, manual_marker, digest_conclusion, admitted
):
    payload = {
        "workflow_run": {
            "id": 456,
            "run_attempt": 3,
            "head_branch": "main",
            "status": "completed",
            "conclusion": "success",
            "event": event,
        }
    }
    # A gated manual no-op can execute this marker in the gate alone.
    steps = [{"name": DAILY_MARKER, "conclusion": "success"}] if manual_marker else []
    client = _Actions(
        [
            {"name": "schedule-gate", "conclusion": "success", "steps": steps},
            {"name": "digest", "conclusion": digest_conclusion, "steps": []},
        ]
    )
    assert daily_source(client, payload) is admitted
    assert client.lookups == (
        [("/repos/test/football/actions/runs/456/attempts/3/jobs", "jobs")]
        if event != "push"
        else []
    )


def _tail_admission():
    tail = (WORKFLOWS / "football-stats-tail.yml").read_text()
    return tail, tail.split("\n  admission:\n", 1)[1].split("\n  collect:\n", 1)[0]


@pytest.mark.parametrize(
    ("event", "branch", "ref_type", "repository", "source_event", "enabled"),
    [
        ("workflow_dispatch", "main", "branch", "offline/football", "schedule", True),
        ("workflow_dispatch", "feature", "branch", "offline/football", "schedule", False),
        ("workflow_dispatch", "main", "tag", "offline/football", "schedule", False),
        ("workflow_run", "main", "branch", "offline/football", "schedule", True),
        ("workflow_run", "main", "branch", "offline/football", "workflow_dispatch", True),
        ("workflow_run", "main", "branch", "other/repository", "schedule", False),
        ("workflow_run", "main", "branch", "offline/football", "push", False),
        ("push", "main", "branch", "offline/football", "schedule", False),
    ],
)
def test_tail_admission_dispatch_main_only_preserves_legacy_event_screen(
    event, branch, ref_type, repository, source_event, enabled
):
    _, admission = _tail_admission()
    assert (
        bool(
            evaluate(
                condition(admission),
                **{
                    "github.event_name": event,
                    "github.ref_name": branch,
                    "github.ref_type": ref_type,
                    "github.repository": "offline/football",
                    "github.event.workflow_run.head_repository.full_name": repository,
                    "github.event.workflow_run.event": source_event,
                },
            )
        )
        is enabled
    )


def test_tail_manual_identity_and_attempt_lock_are_separate_from_the_writer_lock():
    tail, admission = _tail_admission()
    title = re.search(r"^run-name: \$\{\{ (.*?) \}\}$", tail, re.M)[1]
    group = re.search(r"^      group: \$\{\{ (.*?) \}\}$", admission, re.M)[1]
    first = {"inputs.source_run_id": "12345", "inputs.source_run_attempt": "3"}
    again = {"inputs.source_run_id": "12345", "inputs.source_run_attempt": "4"}
    assert evaluate(title, **first) == "Football technical data tail / source 12345 / attempt 3"
    assert evaluate(title, **{"github.event_name": "workflow_run"}) == ""
    assert evaluate(group, **first) == "football-stats-tail-admission-12345-3"
    assert evaluate(group, **again) == "football-stats-tail-admission-12345-4"
    assert evaluate(group, **{"github.event_name": "workflow_run", "github.run_id": 99}) == (
        "football-stats-tail-admission-legacy-99"
    )
    assert "queue: max" in admission and "cancel-in-progress: true" not in admission
    timeout = int(re.search(r"timeout-minutes: (\d+)", admission)[1])
    assert 10 < timeout < 270
    assert "permissions:\n  actions: read\n  contents: read" in tail
    assert "API_FOOTBALL_KEY" not in admission and "secrets." not in admission


@pytest.mark.parametrize("event", ["workflow_run", "workflow_dispatch"])
@pytest.mark.parametrize("allowed", ["true", "false", ""])
def test_tail_acceptance_marker_is_written_only_after_manual_admission(event, allowed):
    _, admission = _tail_admission()
    marker = step("Record accepted tail admission", admission)
    assert bool(
        evaluate(
            condition(marker),
            **{
                "github.event_name": event,
                "steps.admission.outputs.allowed": allowed,
            },
        )
    ) is (event == "workflow_dispatch" and allowed == "true")
    assert admission.index("python3 -m zucai.stats_tail admit") < admission.index(marker)


@pytest.mark.parametrize("event", ["workflow_run", "workflow_dispatch"])
@pytest.mark.parametrize("allowed", ["true", "false", ""])
@pytest.mark.parametrize("accepted_attempt", ["", "2", "3"])
def test_tail_collect_does_not_reuse_manual_admission_from_an_older_attempt(
    event, allowed, accepted_attempt
):
    tail, _ = _tail_admission()
    collector = tail.split("\n  collect:\n", 1)[1]
    enabled = bool(
        evaluate(
            condition(collector),
            **{
                "github.event_name": event,
                "github.run_attempt": 3,
                "needs.admission.outputs.allowed": allowed,
                "needs.admission.outputs.tail_attempt": accepted_attempt,
            },
        )
    )
    assert enabled is (allowed == "true" and (event == "workflow_run" or accepted_attempt == "3"))


def test_manual_acceptance_exports_the_actual_tail_attempt_for_collect(tmp_path):
    _, admission = _tail_admission()
    marker = step("Record accepted tail admission", admission)
    assert "id: accepted_admission" in marker
    assert "tail_attempt: ${{ steps.accepted_admission.outputs.tail_attempt }}" in admission
    output, summary = tmp_path / "output", tmp_path / "summary"
    subprocess.run(
        ["/bin/bash", "-euo", "pipefail", "-c", script(marker)],
        env=os.environ
        | {
            "GITHUB_RUN_ATTEMPT": "3",
            "GITHUB_OUTPUT": str(output),
            "GITHUB_STEP_SUMMARY": str(summary),
        },
        check=True,
        capture_output=True,
    )
    assert output.read_text() == "tail_attempt=3\n"
    assert summary.read_text() == "补采已放行。\n"
