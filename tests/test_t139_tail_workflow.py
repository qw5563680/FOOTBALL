"""T139 isolates backfill from the daily DAG and admits only completed daily chains."""

from pathlib import Path

import pytest

from test_stats_workflow import jobs, step
from zucai.stats_tail import daily_source, queue_waiting
from zucai.watchdog import DAILY_MARKER, GATE_RUN_TITLE

WORKFLOWS = Path(__file__).parents[1] / ".github/workflows"


def test_tail_trigger_and_shared_write_queue_are_separate_from_main():
    daily = (WORKFLOWS / "football-feeds.yml").read_text()
    tail = (WORKFLOWS / "football-stats-tail.yml").read_text()
    triggers = tail.split("\non:\n", 1)[1].split("\n\npermissions:", 1)[0]
    assert triggers == (
        "  workflow_run:\n"
        "    workflows: [Football cloud feeds]\n"
        "    branches: [main]\n"
        "    types: [completed]"
    )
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
    assert not any("stats_tail" in job or "stats-tail" in job for job in daily_jobs.values())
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
