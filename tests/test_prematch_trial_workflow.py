"""The single-match trial must honor both network allowances before spending."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from test_stats_workflow import script

ROOT = Path(__file__).parents[1]
WORKFLOW = ROOT / ".github/workflows/prematch-data-first.yml"


def _step(text, name):
    block = text.split(f"      - name: {name}\n", 1)[1]
    return re.split(r"^      - ", block, maxsplit=1, flags=re.M)[0]


def _run(name, **env):
    return subprocess.run(
        ["bash", "-e", "-c", script(_step(WORKFLOW.read_text(), name))],
        env=os.environ | env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_trial_is_manual_readonly_and_pinned():
    text = WORKFLOW.read_text()
    events = text.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
    assert re.findall(r"^  ([\w-]+):", events, re.M) == ["workflow_dispatch"]
    assert re.search(
        r"^      max_api_football_requests:\n(?:        [^\n]+\n)+?"
        r"        type: choice\n        default: '0'\n"
        r"        options:\n          - '0'\n          - '1'",
        events,
        re.M,
    )
    assert re.search(r"^      REVIEWED_SHA: [0-9a-f]{40}$", text, re.M)
    assert "ref: ${{ env.REVIEWED_SHA }}" in text
    assert text.count("persist-credentials: false") == 2
    assert "path: entry" not in text
    assert "python reviewed/scripts/prematch_trial_prepare.py" in text
    assert "python reviewed/scripts/prematch_trial_gaps.py" in text
    assert 'test "$(git -C reviewed rev-parse HEAD)" = "$REVIEWED_SHA"' in text
    assert "\npermissions:\n  contents: read\n" in text

    live = _step(text, "单场自动联网并用球队模型预测")
    assert (
        "API_FOOTBALL_KEY: ${{ inputs.max_api_football_requests == '1' "
        "&& secrets.API_FOOTBALL_KEY || '' }}"
    ) in live
    assert text.count("secrets.API_FOOTBALL_KEY") == 1
    assert text.count("--apif-statistics-requests") == 1
    assert '--apif-statistics-requests "$MAX_API_FOOTBALL_REQUESTS"' in live
    evidence = _step(text, "核实原页、新增数据与赛前模型输入")
    assert "DB: ${{ steps.prepare.outputs.database }}" in evidence
    assert "python reviewed/scripts/prematch_trial_evidence.py" in evidence
    assert '--db "$DB"' in evidence
    assert '--apif-raw-dir "$RUNNER_TEMP/live.sqlite.apif"' in evidence
    assert '--evidence-dir "$RUNNER_TEMP/result/evidence"' in evidence
    assert "path: ${{ runner.temp }}/result/" in text


@pytest.mark.parametrize(
    ("allowance", "ref", "attempt", "accepted"),
    [
        ("0", "refs/heads/main", "1", True),
        ("1", "refs/heads/main", "1", True),
        ("", "refs/heads/main", "1", False),
        ("2", "refs/heads/main", "1", False),
        ("01", "refs/heads/main", "1", False),
        ("1", "refs/heads/feature", "1", False),
        ("1", "refs/heads/main", "2", False),
    ],
)
def test_manual_preflight_rejects_invalid_caps_retries_and_refs(allowance, ref, attempt, accepted):
    done = _run(
        "检查手动输入",
        MATCH_ID="jc:2043117",
        DEFAULT_BRANCH="main",
        GITHUB_REF=ref,
        GITHUB_RUN_ATTEMPT=attempt,
        MAX_WEB_COST="1",
        MAX_API_FOOTBALL_REQUESTS=allowance,
    )
    assert (done.returncode == 0) == accepted, (done.stdout, done.stderr)


@pytest.mark.parametrize(
    ("allowance", "key_configured", "called"),
    [("0", False, True), ("1", False, False), ("1", True, True)],
)
def test_live_command_forwards_cap_and_requires_key_only_when_enabled(
    tmp_path, allowance, key_configured, called
):
    stub = tmp_path / "python"
    stub.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$RECORDED_ARGS"\n', encoding="utf-8")
    stub.chmod(0o755)
    (tmp_path / "zucai").symlink_to(stub)
    recorded = tmp_path / "argv"
    done = _run(
        "单场自动联网并用球队模型预测",
        PATH=f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
        DEEPSEEK_API_KEY="mocked-deepseek",
        API_FOOTBALL_KEY="mocked-apif" if key_configured else "",
        ARCHIVE="archive",
        DB="trial.db",
        MATCH_ID="jc:2043117",
        MODEL="frozen.pkl",
        RUNNER_TEMP=str(tmp_path),
        MAX_WEB_COST="0.5",
        MAX_API_FOOTBALL_REQUESTS=allowance,
        RECORDED_ARGS=str(recorded),
        REVIEWED_SHA="a" * 40,
    )
    assert (done.returncode == 0) == called, (done.stdout, done.stderr)
    assert recorded.exists() == called
    if called:
        args = recorded.read_text().splitlines()
        assert args[0] == "reviewed/scripts/prematch_trial_run.py"
        assert args[args.index("--reviewed-sha") + 1] == "a" * 40
        assert args[args.index("--apif-statistics-requests") + 1] == allowance
        assert args[args.index("--max-web-cost") + 1] == "0.5"
        assert args[args.index("--match-id") + 1] == "jc:2043117"


def test_trial_runner_rejects_wrong_checkout_before_prediction():
    run = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/prematch_trial_run.py"),
            "--reviewed-sha",
            "0" * 40,
            "--help",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 2
    assert "实测代码与固定提交不一致" in run.stderr


def test_free_preflight_rejects_an_official_request(tmp_path):
    (tmp_path / "forecast.json").write_text(
        json.dumps(
            {
                "provider_requests": 0,
                "api_football_requests": 1,
                "mode": "historical_replay",
                "predictions": [{"match_id": "jc:2043117"}],
            }
        )
    )
    run = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/prematch_trial_gaps.py"),
            str(tmp_path),
            "jc:2043117",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 1
    assert "免费预检的场次或模式不符" in run.stderr
