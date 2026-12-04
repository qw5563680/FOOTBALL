"""Evaluate the checked-in Action routing without dispatching any runs."""

import re

import pytest

from test_stats_workflow import WORKFLOW, condition, evaluate, jobs, script, step


@pytest.mark.parametrize("ref", ["main", "football-ingest-run-test", "football-ingest-verify-test"])
def test_manual_research_only_starts_its_own_job_on_main(ref):
    assert {
        name
        for name, job in jobs().items()
        if evaluate(condition(job), **{"inputs.operation": "web-research", "github.ref_name": ref})
    } == ({"web-research"} if ref == "main" else set())
    assert "web-research" in WORKFLOW.read_text().split("      source:", 1)[0]


@pytest.mark.parametrize("event,operation", [("schedule", ""), ("workflow_dispatch", "daily")])
def test_daily_job_requires_confirmed_forecast_and_gates_t70_by_its_variable(event, operation):
    expression = condition(jobs()["web-research"])
    context = {
        "github.event_name": event,
        "inputs.operation": operation,
        "vars.FOOTBALL_WEB_RESEARCH_ENABLED": "true",
    }
    assert not evaluate(expression, **context)
    context["needs.predict.result"] = "success"
    assert not evaluate(expression, **context)
    context["needs.predict.outputs.publication_confirmed"] = "success"
    assert evaluate(expression, **context)
    context["vars.FOOTBALL_WEB_RESEARCH_ENABLED"] = ""
    assert not evaluate(expression, **context)
    assert (
        "publication_confirmed: ${{ steps.publish_confirmed_forecasts.outcome }}"
        in jobs()["predict"]
    )


def test_research_has_scoped_key_and_fixed_one_match_manual_invocation():
    job = jobs()["web-research"]
    runner = step("Run independent prematch research", job)
    assert "needs: [predict]" in job
    assert "timeout-minutes: 9" in runner
    assert "DEEPSEEK_API_KEY: ${{ secrets.DEEPSEEK_API_KEY }}" in runner
    assert "secrets.DEEPSEEK_API_KEY" not in job.split("    steps:")[0]
    assert "args+=(--max-matches 1)" in script(runner)
    assert '--forecast-run-id "$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"' in script(runner)
    assert "needs: [schedule-gate, predict, web-research]" in jobs()["scoreboard"]
    assert "needs.web-research.result" not in condition(jobs()["scoreboard"])
    assert "!cancelled()" in condition(jobs()["scoreboard"])


@pytest.mark.parametrize(
    ("operation", "artifact"), [("web-research", "web-research"), ("daily", "web-research-t70")]
)
def test_research_keeps_manual_artifact_and_avoids_daily_facts_collision(operation, artifact):
    upload = step(
        "Keep independent research evidence even on publish conflict", jobs()["web-research"]
    )
    expression = re.search(r"name: \$\{\{ (.*?) \}\}", upload)[1]
    assert evaluate(expression, **{"inputs.operation": operation}) == artifact
    assert "cloud-dat[aA]/web_research/runs/" in upload
    assert "cloud-data/forecasts/" in upload


def test_manual_research_refuses_a_tag_named_main():
    assert not evaluate(
        condition(jobs()["web-research"]),
        **{"inputs.operation": "web-research", "github.ref_name": "main", "github.ref_type": "tag"},
    )
