"""Exercise the facts job and its prerequisites without Actions or a provider."""

import json
import os
import re
import subprocess

import pytest

from test_early_schedule_workflow import run_job_conditions
from test_stats_workflow import OPERATIONS, WORKFLOW, condition, evaluate, jobs, script, step

MODE = "fromJSON(inputs.options || '{}').mode"
FACTS = "Collect prematch absence and lineup facts"


@pytest.mark.parametrize(("mode", "expected"), [("", "web-research"), ("facts", "web-facts")])
def test_manual_web_modes_are_mutually_exclusive(mode, expected):
    context = {
        "github.event_name": "workflow_dispatch",
        "inputs.operation": "web-research",
        MODE: mode,
    }
    results = run_job_conditions(cron="", **context)
    assert {name for name, result in results.items() if result == "success"} == {expected}
    assert FACTS in jobs()["web-facts"]
    assert "zucai.web_research" not in jobs()["web-facts"]
    assert FACTS not in jobs()["web-research"]


def test_daily_chain_wires_facts_between_sporttery_and_predict():
    workflow = jobs()
    facts = workflow["web-facts"]
    predict = workflow["predict"]
    assert "needs: [schedule-gate, apis, sporttery]" in facts
    assert "needs: [schedule-gate, apis, sporttery, web-facts]" in predict
    assert condition(facts).startswith("!cancelled()")
    assert condition(predict).startswith("!cancelled()")
    assert "needs.predict" not in condition(facts)
    assert "needs.sporttery.result" not in condition(facts)
    assert "needs.apis.result != 'failure'" in condition(facts)
    assert "needs.web-facts" not in condition(predict)
    assert "continue-on-error: ${{ inputs.operation != 'web-research' }}" in facts
    assert "needs: [schedule-gate, predict, web-research]" in workflow["scoreboard"]
    assert "needs: [schedule-gate, apis, scoreboard, sporttery]" in workflow["digest"]


@pytest.mark.parametrize("outcome", ["success", "failure", "timed_out", "skipped"])
@pytest.mark.parametrize("dispatch", [False, True])
def test_facts_result_does_not_change_the_daily_predict_route(dispatch, outcome):
    context = (
        {"github.event_name": "workflow_dispatch", "inputs.operation": "daily"} if dispatch else {}
    )
    results = run_job_conditions(
        cron="40 9 * * *", outcomes={"sporttery": "failure", "web-facts": outcome}, **context
    )
    assert results["sporttery"] == "failure"
    assert results["web-facts"] == outcome
    assert results["predict"] == results["scoreboard"] == results["digest"] == "success"


@pytest.mark.parametrize("operation", (*OPERATIONS, "candidate-review", "repair-originals"))
def test_other_manual_operations_skip_facts(operation):
    assert not evaluate(condition(jobs()["web-facts"]), **{"inputs.operation": operation})


@pytest.mark.parametrize(
    "context",
    [
        {"needs.apis.result": "failure"},
        {"github.ref_name": "feature"},
        {"github.ref_type": "tag"},
        {"github.event.schedule": "40 7 * * *"},
        {
            "github.event_name": "workflow_dispatch",
            "inputs.operation": "daily",
            "inputs.gate": True,
        },
    ],
)
def test_daily_facts_follows_main_and_existing_prediction_gate(context):
    ctx = {"github.event_name": "schedule", "inputs.operation": "", **context}
    assert not evaluate(condition(jobs()["web-facts"]), **ctx)


@pytest.mark.parametrize("context", [{"github.ref_name": "feature"}, {"github.ref_type": "tag"}])
def test_manual_facts_requires_the_main_branch(context):
    ctx = {"inputs.operation": "web-research", MODE: "facts", **context}
    assert not evaluate(condition(jobs()["web-facts"]), **ctx)


def test_facts_job_preserves_time_limits_publish_guard_and_evidence():
    job = jobs()["web-facts"]
    facts = step(FACTS, job)
    publish = step("Publish frozen facts evidence", job)
    artifact = step("Keep facts evidence even on publish conflict", job)
    assert int(re.search(r"^    timeout-minutes: (\d+)$", job, re.M)[1]) <= 14
    assert "timeout-minutes: 9" in facts
    assert "ref: data/football-feeds" in job and "fetch-depth: 0" in job
    assert "working-directory: cloud-data" in publish
    assert "bash ../app/scripts/publish-football-feeds.sh" in publish
    assert "!cancelled()" in condition(artifact)
    assert "name: web-research-${{ github.run_id }}-${{ github.run_attempt }}" in artifact
    assert "retention-days: 90" in artifact and "if-no-files-found: ignore" in artifact
    evidence = "${{ github.run_id }}-${{ github.run_attempt }}"
    for path in (
        f"cloud-dat[aA]/web_research/facts/*/*/{evidence}.json",
        f"cloud-data/web_research/facts/*/*/{evidence}.raw.json",
        f"cloud-data/scoreboard/web_facts/{evidence}.json",
    ):
        assert path in artifact


@pytest.mark.parametrize(
    ("outcome", "written"), [("success", "true"), ("success", "false"), ("failure", "true")]
)
@pytest.mark.parametrize("cancelled", [False, True])
def test_facts_publishes_only_successful_changes(outcome, written, cancelled):
    publish = step("Publish frozen facts evidence", jobs()["web-facts"])
    assert bool(
        evaluate(
            condition(publish).replace("!cancelled()", repr(not cancelled)),
            **{"steps.facts.outcome": outcome, "steps.facts.outputs.facts_written": written},
        )
    ) is (not cancelled and outcome == "success" and written == "true")


@pytest.mark.parametrize("operation", ["daily", "web-research"])
def test_facts_step_preserves_collector_arguments_and_uses_fresh_archive(tmp_path, operation):
    body = script(step(FACTS, jobs()["web-facts"]))
    assert "worktree" not in body
    launcher = tmp_path / "python"
    launcher.write_text('#!/bin/bash\nprintf "%s\\n" "$@"\n')
    launcher.chmod(0o755)
    completed = subprocess.run(
        ["bash", "-euc", body],
        cwd=tmp_path,
        env={
            **os.environ,
            "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"],
            "GITHUB_RUN_ID": "32",
            "GITHUB_RUN_ATTEMPT": "2",
            "ZUCAI_OPERATION": operation,
            "GITHUB_OUTPUT": str(tmp_path / "output.txt"),
            "FACTS_MAX_MATCHES": "8",
            "FACTS_MAX_COST": "0.25",
        },
        capture_output=True,
        text=True,
        check=True,
    )
    assert completed.stdout.splitlines() == [
        "-m",
        "zucai.web_facts",
        "--archive",
        "cloud-data",
        "--config",
        "app/data/web_facts.json",
        "--run-id",
        "32-2",
        *(
            ["--manual", "--max-matches", "8", "--max-cost", "0.25"]
            if operation == "web-research"
            else []
        ),
    ]


def test_daily_facts_activation_stays_at_the_configured_time():
    config = json.loads((WORKFLOW.parents[2] / "data/web_facts.json").read_bytes())
    assert config["enabled"] is True and config["enabled_at_utc"] == "2026-12-04T05:00:00Z"
