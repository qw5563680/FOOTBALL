"""Check routing of T109 without running Actions or using a provider."""

import json
import os
import subprocess
from pathlib import Path

import pytest

from test_stats_workflow import condition, evaluate, jobs, script, step

MODE = "fromJSON(inputs.options || '{}').mode"


@pytest.mark.parametrize("mode", ["", "facts"])
def test_manual_web_modes_are_mutually_exclusive(mode):
    job = jobs()["web-research"]
    context = {
        "inputs.operation": "web-research",
        MODE: mode,
        "steps.install_research.outcome": "success",
        "steps.research.outcome": "skipped",
        "steps.publish_research.outcome": "skipped",
    }
    assert evaluate(condition(job), **context)
    t70 = step("Run independent prematch research", job)
    facts = step("Collect prematch absence and lineup facts", job)
    assert evaluate(condition(t70), **context) is (mode != "facts")
    assert evaluate(condition(facts), **context) is (mode == "facts")


def test_daily_facts_routes_only_after_confirmed_prediction_and_publishes_only_changes():
    job = jobs()["web-research"]
    context = {
        "github.event_name": "schedule",
        "inputs.operation": "",
        MODE: "",
        "steps.install_research.outcome": "success",
        "steps.research.outcome": "skipped",
        "steps.publish_research.outcome": "skipped",
        "needs.predict.result": "success",
    }
    assert not evaluate(condition(job), **context)
    context["needs.predict.outputs.publication_confirmed"] = "success"
    assert evaluate(condition(job), **context)
    facts = step("Collect prematch absence and lineup facts", job)
    assert evaluate(condition(facts), **context)
    publish = step("Publish frozen facts evidence", job)
    context = {"steps.facts.outcome": "success", "steps.facts.outputs.facts_written": "false"}
    assert not evaluate(condition(publish), **context)
    context["steps.facts.outputs.facts_written"] = "true"
    assert evaluate(condition(publish), **context)
    context["steps.facts.outcome"] = "failure"
    assert not evaluate(condition(publish), **context)
    assert job.index("Publish frozen research evidence") < job.index(
        "Collect prematch absence and lineup facts"
    )
    artifact = step("Keep independent research evidence even on publish conflict", job)
    assert "cloud-data/web_research/facts/*/*/" in artifact
    assert "cloud-data/scoreboard/web_facts/" in artifact


@pytest.mark.parametrize(
    ("operation", "research_outcome", "publish_outcome", "archive"),
    [
        ("daily", "skipped", "skipped", "cloud-data"),
        ("daily", "success", "success", "cloud-data"),
        ("daily", "success", "failure", "cloud-facts"),
        ("daily", "failure", "skipped", "cloud-facts"),
        ("web-research", "skipped", "skipped", "cloud-data"),
    ],
)
def test_facts_step_invokes_collector_with_scoped_manual_options(
    tmp_path, operation, research_outcome, publish_outcome, archive
):
    facts = step("Collect prematch absence and lineup facts", jobs()["web-research"])
    launcher = tmp_path / "python"
    launcher.write_text('#!/bin/bash\nprintf "%s\\n" "$@"\n')
    launcher.chmod(0o755)
    git = tmp_path / "git"
    git.write_text('#!/bin/bash\nprintf "%s\\n" "$*" >> git.log\n')
    git.chmod(0o755)
    completed = subprocess.run(
        ["bash", "-euc", script(facts).split("      -", 1)[0]],
        cwd=tmp_path,
        env={
            **os.environ,
            "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"],
            "GITHUB_RUN_ID": "32",
            "GITHUB_RUN_ATTEMPT": "2",
            "ZUCAI_OPERATION": operation,
            "T70_RESEARCH_OUTCOME": research_outcome,
            "T70_PUBLISH_OUTCOME": publish_outcome,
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
        archive,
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
    assert (tmp_path / "output.txt").read_text() == f"archive={archive}\n"
    if archive == "cloud-facts":
        assert (tmp_path / "git.log").read_text() == (
            "-C cloud-data worktree add --detach ../cloud-facts "
            "refs/remotes/origin/data/football-feeds\n"
        )
    else:
        assert not (tmp_path / "git.log").exists()
    config = json.loads((Path(__file__).parents[1] / "data" / "web_facts.json").read_bytes())
    assert config["enabled"] is True and config["enabled_at_utc"] == "2026-12-04T06:00:00Z"
