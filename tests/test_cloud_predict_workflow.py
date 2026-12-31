"""Evaluate the checked-in Actions job condition, without network or extra YAML deps."""

import json
import re
from pathlib import Path

import pytest

WORKFLOW = Path(__file__).parents[1] / ".github/workflows/football-feeds.yml"


@pytest.mark.parametrize(
    ("event", "operation", "cron", "apis", "cancelled", "expected"),
    [
        ("schedule", "", "40 9 * * *", "success", False, True),
        ("schedule", "", "40 9 * * *", "failure", False, False),
        ("schedule", "", "40 2 * * *", "success", False, True),
        ("workflow_dispatch", "predict", "", "skipped", False, True),
        ("workflow_dispatch", "predict", "", "skipped", True, False),
        ("workflow_dispatch", "apis", "", "success", False, False),
        ("workflow_dispatch", "sync", "", "skipped", False, False),
        ("workflow_dispatch", "verify", "", "success", False, False),
        ("workflow_dispatch", "backfill", "", "success", False, False),
        ("workflow_dispatch", "probe", "", "success", False, False),
        ("workflow_dispatch", "identity", "", "success", False, False),
        ("workflow_dispatch", "reconcile", "", "success", False, False),
        ("workflow_dispatch", "relink-fdorg", "", "success", False, False),
        ("workflow_dispatch", "relink-jc", "", "success", False, False),
        ("push", "", "", "success", False, False),
    ],
)
def test_prediction_job_runs_after_every_schedule_or_explicit_dispatch(
    event, operation, cron, apis, cancelled, expected
):
    text = WORKFLOW.read_text()
    assert "  predict:\n" in text
    job = text.split("  predict:\n", 1)[1]
    expression = re.search(r"if: \$\{\{ (.*?) \}\}", job).group(1)
    for key, value in {
        "github.event_name": event,
        "inputs.operation": operation,
        "github.event.schedule": cron,
        "needs.apis.result": apis,
        "needs.schedule-gate.outputs.run_early": "",
        "needs.schedule-gate.result": "skipped",
    }.items():
        expression = expression.replace(key, repr(value))
    expression = expression.replace("!cancelled()", repr(not cancelled))
    expression = expression.replace("&&", " and ").replace("||", " or ")
    assert eval(expression, {"__builtins__": {}}, {}) is expected
    assert "needs: [schedule-gate, apis, sporttery, web-facts]" in job
    assert "runs-on: ubuntu-latest\n    timeout-minutes: 130" in job
    assert "retention-days: 90" in job
    assert "${{ github.workspace }}/app/data/model/params.json" in job
    assert 'pip install -e "./app[model]"' in job
    assert "needs.sporttery.result" in job
    assert "zucai.cloud_predict run" in job
    assert "publish-football-feeds.sh" in job
    assert "|| 'write-football-feed-data' }}" in text
    assert (
        "options: [apis, sync, verify, predict, backfill, scoreboard, probe, "
        "identity, reconcile, relink-fdorg, relink-jc, stored-pages, digest, stats-backfill, "
        "candidate-review, web-research, repair-originals, daily, trial]" in text
    )


@pytest.mark.parametrize(
    ("operation", "ref_name"),
    [
        *[
            (operation, "codex/T18-fd-backfill")
            for operation in ("backfill", "apis", "verify", "sync", "predict")
        ],
        ("backfill", "football-ingest-run-t18"),
        ("backfill", "football-ingest-verify-t18"),
        ("relink-fdorg", "codex/T24-fd-fdorg-counterpart"),
        ("relink-fdorg", "football-ingest-run-t24"),
        ("relink-fdorg", "football-ingest-verify-t24"),
        ("stored-pages", "main"),
        ("relink-jc", "codex/T40-late-jc-relink"),
        ("relink-jc", "football-ingest-run-t40"),
        ("relink-jc", "football-ingest-verify-t40"),
        ("reconcile", "codex/T23-identity-alignment"),
        ("reconcile", "football-ingest-run-t23"),
        ("reconcile", "football-ingest-verify-t23"),
        ("identity", "codex/T23-identity-alignment"),
        ("identity", "football-ingest-run-t23"),
        ("identity", "football-ingest-verify-t23"),
        ("probe", "codex/T22-apif-paid-plan"),
        ("probe", "football-ingest-run-t22"),
        ("probe", "football-ingest-verify-t22"),
        ("scoreboard", "codex/T19-scoreboard"),
        ("scoreboard", "football-ingest-run-t19"),
        ("scoreboard", "football-ingest-verify-t19"),
    ],
)
def test_backfill_is_dispatch_only_apis_job_with_existing_publish_and_artifact(operation, ref_name):
    text = WORKFLOW.read_text()
    assert (
        "options: [apis, sync, verify, predict, backfill, scoreboard, probe, "
        "identity, reconcile, relink-fdorg, relink-jc, stored-pages, digest, stats-backfill, "
        "candidate-review, web-research, repair-originals, daily, trial]" in text
    )
    jobs = dict(
        re.findall(r"^  (apis|sporttery|predict):\n(.*?)(?=^  \w+:\n|\Z)", text, re.M | re.S)
    )
    context = {
        "github.event_name": "workflow_dispatch",
        "inputs.operation": operation,
        "fromJSON(inputs.options || '{}').probe_kind": "",
        "github.event.schedule": "",
        "github.ref_name": ref_name,
        "vars.FOOTBALL_FEEDS_RUNNER": "football-local",
        "needs.apis.result": "success",
        "needs.schedule-gate.outputs.run_early": "",
        "needs.schedule-gate.result": "skipped",
    }

    def evaluate(expression):
        for key, value in context.items():
            expression = expression.replace(key, repr(value))
        expression = (
            expression.replace("!cancelled()", "True").replace("&&", " and ").replace("||", " or ")
        )
        return eval(
            expression, {"__builtins__": {}, "startsWith": lambda a, b: a.startswith(b)}, {}
        )

    expected = {
        "apis": operation
        in {
            "apis",
            "verify",
            "backfill",
            "probe",
            "identity",
            "reconcile",
            "relink-fdorg",
            "relink-jc",
            "stored-pages",
        },
        "sporttery": operation == "sync",
        "predict": operation == "predict",
    }
    for name, job in jobs.items():
        expression = re.search(r"if: \$\{\{ (.*?) \}\}", job).group(1)
        assert evaluate(expression) is expected[name]
    mode = re.search(r"FEED_MODE: \$\{\{ (.*?) \}\}", text).group(1)
    if operation != "scoreboard":  # This job never consumes the collection-mode variable.
        assert evaluate(mode) == (
            operation
            if operation
            in {
                "verify",
                "sync",
                "backfill",
                "probe",
                "identity",
                "reconcile",
                "relink-fdorg",
                "relink-jc",
                "stored-pages",
            }
            else "apis"
        )
    assert "zucai.cloud_feeds backfill" in jobs["apis"]
    assert "timeout-minutes: 180" in jobs["apis"]
    assert "retention-days: 90" in jobs["apis"]
    assert "env.FEED_MODE == 'apis' || env.FEED_MODE == 'backfill'" in jobs["apis"]
    assert text.count("- cron:") == 3


def test_probe_publishes_quota_audit_without_other_operations():
    text = WORKFLOW.read_text()
    steps = text.split("      - name:")
    probe = next(step for step in steps if "Probe API-Football permissions" in step)
    assert "env.FEED_MODE == 'probe'" in probe
    assert (
        '"$PROBE_SOURCE"' in probe and '"$PROBE_LEAGUES"' in probe and '"$PROBE_SEASONS"' in probe
    )
    assert "FOOTBALL_DATA_ORG_TOKEN" not in probe
    assert "API_FOOTBALL_KEY: ${{ secrets.API_FOOTBALL_KEY }}" in probe
    for title in ("Publish verified data", "Keep collection originals"):
        step = next(step for step in steps if title in step)
        assert "env.FEED_MODE == 'probe'" in step
    collect = next(step for step in steps if "Restore and collect APIs" in step)
    assert "env.FEED_MODE != 'probe'" in collect
    job = text.split("  scoreboard:\n", 1)[1].split("  sporttery:\n", 1)[0]
    expression = re.search(r"if: \$\{\{ (.*?) \}\}", job).group(1)
    expression = expression.replace("github.event_name", repr("workflow_dispatch")).replace(
        "inputs.operation", repr("probe")
    )
    expression = expression.replace("needs.schedule-gate.result", repr("skipped"))
    expression = expression.replace("github.event.schedule", repr("")).replace(
        "needs.schedule-gate.outputs.run_early", repr("")
    )
    expression = (
        expression.replace("!cancelled()", "True").replace("&&", " and ").replace("||", " or ")
    )
    assert eval(expression, {"__builtins__": {}}, {}) is False


def test_shared_inputs_have_safe_defaults_for_backfill_and_probe():
    text = WORKFLOW.read_text()
    assert text.count("      source:\n") == text.count("      leagues:\n") == 1
    source = text.split("      source:\n", 1)[1].split("      leagues:\n", 1)[0]
    assert "options: [fd, fdorg, apif]" in source and "default: fd" in source
    leagues = text.split("      leagues:\n", 1)[1].split("      seasons:\n", 1)[0]
    assert "default: ''" in leagues


def test_reconcile_steps_use_only_github_credentials_and_publish_on_success():
    text = WORKFLOW.read_text()
    steps = text.split("      - name:")
    publish = next(step for step in steps if "Publish verified data" in step)
    expression = re.search(r"if: \$\{\{ (.*?) \}\}", publish).group(1)
    assert "env.FEED_MODE == 'reconcile'" in expression
    # No status override means GitHub applies its implicit success() condition.
    assert not re.search(r"\b(?:always|cancelled|failure)\(", expression)
    for title, command in (
        ("Reconcile verified APIF", "reconcile"),
        ("Scoped reconcile approved bindings", "scoped-reconcile"),
        ("Apply approved canonical identity creations", "canonical-apply"),
    ):
        step = next(step for step in steps if title in step)
        assert "env.FEED_MODE == 'reconcile'" in step
        assert f"zucai.cloud_feeds {command} --archive" in step
        assert "GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}" in step
        assert re.findall(r"\bsecrets\.\w+", step) == ["secrets.GITHUB_TOKEN"]
        assert "API_FOOTBALL_KEY" not in step and "FOOTBALL_DATA_ORG_TOKEN" not in step
        assert "continue-on-error" not in step
        assert steps.index(step) < steps.index(publish)
    collect = next(step for step in steps if "Restore and collect APIs" in step)
    assert "env.FEED_MODE != 'reconcile'" in collect
    keep = next(step for step in steps if "Keep collection originals" in step)
    assert "env.FEED_MODE == 'reconcile'" in keep
    assert "|| 'write-football-feed-data' }}" in text


@pytest.mark.parametrize(
    "operation,source,leagues,first,last,kind",
    [
        ("backfill", "", "", "", "", ""),
        ("backfill", "fdorg", "CL", "2023", "2026", ""),
        ("backfill", "apif", "3,848", "2025", "2026", ""),
        ("probe", "fd", "", "", "", ""),
        ("probe", "apif", "98,292", "", "", ""),
        ("probe", "fd", "", "", "", "leagues"),
        ("identity", "fd", "", "", "", ""),
    ],
)
def test_dispatch_scripts_resolve_per_operation_defaults(
    tmp_path, operation, source, leagues, first, last, kind
):
    import os
    import subprocess
    import textwrap

    text = WORKFLOW.read_text()
    title = {
        "backfill": "Restore and backfill verified history once",
        "probe": "Probe API-Football permissions",
        "identity": "Verify identity-only leagues",
    }[operation]
    step = next(s for s in text.split("      - name:") if title in s)
    script = textwrap.dedent(step.split("        run: |\n", 1)[1])
    # Run the actual checked-in Bash, replacing only Python with an argv recorder.
    recorder = tmp_path / "python"
    recorder.write_text('#!/bin/bash\nprintf "%s\\n" "$@" > "$CAPTURE_ARGS"\n')
    recorder.chmod(0o755)
    capture = tmp_path / "argv.txt"
    env = dict(
        PATH=str(tmp_path) + os.pathsep + os.defpath,
        WORK_DIR=str(tmp_path / "work"),
        CAPTURE_ARGS=str(capture),
        GITHUB_RUN_ID="offline",
        GITHUB_RUN_ATTEMPT="1",
        BACKFILL_SOURCE=source,
        BACKFILL_LEAGUES=leagues,
        BACKFILL_FROM=first,
        BACKFILL_TO=last,
        PROBE_LEAGUES=leagues,
        PROBE_SEASONS="",
        PROBE_SOURCE=source,
        PROBE_KIND=kind,
        IDENTITY_LEAGUES=leagues,
        IDENTITY_SEASONS="",
    )
    subprocess.run(["/bin/bash", "-eu", "-c", script], env=env, check=True, capture_output=True)
    argv = capture.read_text().splitlines()
    assert argv[:3] == ["-m", "zucai.cloud_feeds", operation]
    assert argv[argv.index("--source") + 1] == (
        "apif" if operation in {"probe", "identity"} else source or "fd"
    )
    if operation == "identity" or kind == "leagues":
        assert argv[argv.index("--leagues") + 1] == "39,140,135,78,61,88,94"
        if operation == "identity":
            assert argv[argv.index("--seasons") + 1] == "2025,2026"
        else:
            assert "--seasons" not in argv
            assert argv[argv.index("--probe-kind") + 1] == "leagues"
    elif operation == "probe":
        assert argv[argv.index("--leagues") + 1] == (leagues or "3,848")
        assert argv[argv.index("--seasons") + 1] == "2021-2026"
    else:
        assert ("--leagues" in argv) == bool(leagues)
        assert ("--from" in argv) == bool(first)
        assert ("--to" in argv) == bool(last)
        if first:
            assert argv[argv.index("--from") + 1] == first
            assert argv[argv.index("--to") + 1] == last


@pytest.mark.parametrize(
    "case", json.loads((WORKFLOW.parents[2] / "data/fixtures/schedule_slots.json").read_text())
)
def test_actual_start_slot_and_prediction_for_both_crons(tmp_path, case):
    import os
    import subprocess
    import textwrap
    from datetime import datetime, timedelta

    from zucai.cloud_apis import fd_due

    text = WORKFLOW.read_text()
    step = next(s for s in text.split("      - name:") if "Restore and collect APIs" in s)
    expression = re.search(r"FEED_SLOT: \$\{\{ (.*?) \}\}", step).group(1)
    for key, value in {
        "github.event_name": "schedule",
        "github.event.schedule": case["cron"],
        "inputs.operation": "",
        "fromJSON(inputs.options || '{}').slot": "",
    }.items():
        expression = expression.replace(key, repr(value))
    feed_slot = eval(
        expression.replace("&&", " and ").replace("||", " or "), {"__builtins__": {}}, {}
    )
    assert feed_slot == "auto"
    assert "slot: ${{ steps.collect.outputs.slot }}" in text
    assert "id: collect" in step
    now = datetime.fromisoformat(case["now"])
    # Execute the checked-in shell; replace clock and collector with offline recorders.
    for name, script in {
        "date": '#!/bin/bash\nprintf "%s\\n" "$FAKE_HOUR"\n',
        "python": '#!/bin/bash\nprintf "%s\\n" "$@" > "$CAPTURE_ARGS"\n',
    }.items():
        path = tmp_path / name
        path.write_text(script)
        path.chmod(0o755)
    output, capture = tmp_path / "output", tmp_path / "argv"
    env = dict(
        PATH=str(tmp_path) + os.pathsep + os.defpath,
        FAKE_HOUR=f"{now.hour:02}",
        GITHUB_OUTPUT=str(output),
        CAPTURE_ARGS=str(capture),
        WORK_DIR=str(tmp_path / "work"),
        FEED_MODE="apis",
        LOOKBACK="3",
        FEED_SLOT=feed_slot,
        GITHUB_RUN_ID="offline",
        GITHUB_RUN_ATTEMPT="1",
    )
    subprocess.run(
        ["/bin/bash", "-eu", "-c", textwrap.dedent(step.split("        run: |\n", 1)[1])],
        env=env,
        check=True,
        capture_output=True,
    )
    assert output.read_text().strip() == f"slot={case['slot']}"
    argv = capture.read_text().splitlines()
    assert argv[argv.index("--slot") + 1] == "auto"
    assert fd_due(now, case["slot"]) is case["fd"]
    assert fd_due(now + timedelta(days=1), case["slot"]) is True
    receipt = tmp_path / "fd_collection.json"
    receipt.write_text(
        json.dumps({"version": 1, "last_successful_run_started_utc": now.isoformat()})
    )
    assert fd_due(now + timedelta(days=1), case["slot"], receipt) is False
    test_prediction_job_runs_after_every_schedule_or_explicit_dispatch(
        "schedule", "", case["cron"], "success", False, True
    )


def test_production_publication_is_complete_before_optional_experiments():
    text = WORKFLOW.read_text()
    job = text.split("  predict:\n", 1)[1].split("  scoreboard:\n", 1)[0]
    steps = [
        "Train configured leagues",
        "Freeze SFC14 diagnostics",
        "Publish frozen models and forecasts",
        "Confirm forecast and SFC publication",
        "Publish confirmed forecast and SFC publication evidence",
        "Record production publication duration",
        "Run and publish independent experiments",
    ]
    position = [job.index("- name: " + title) for title in steps]
    assert position == sorted(position)
    assert "--production-state production-state" in job
    optional = job[position[-1] :].split("      - name:", 1)[0]
    assert "steps.publish_confirmed_forecasts.outcome == 'success'" in optional
    assert "continue-on-error: true" in optional
    assert "EXPERIMENT_BUDGET_MINUTES: '30'" in optional
    assert "PREDICT_OPTIONAL_DEADLINE" in job and "+ 128 * 60" in job
    assert "publish-football-experiments.sh" in optional
    scoreboard = text.split("  scoreboard:\n", 1)[1].split("  digest:\n", 1)[0]
    digest = text.split("  digest:\n", 1)[1].split("  sporttery:\n", 1)[0]
    assert "needs: [schedule-gate, predict, web-research]" in scoreboard
    assert "!cancelled()" in scoreboard
    assert "needs: [schedule-gate, apis, scoreboard, sporttery]" in digest
    assert "!cancelled()" in digest
    assert "needs.predict.result" not in scoreboard and "needs.scoreboard.result" not in digest


@pytest.mark.parametrize(
    ("behavior", "expected"),
    [
        ("success", "generated"),
        ("error", "experiment_failed"),
        ("memory", "experiment_memory"),
        ("killed", "experiment_failed"),
        ("timeout", "experiment_timeout"),
        ("near_job_deadline", "experiment_timeout"),
        ("cancel", "experiment_cancelled"),
        ("push_error", "experiment_publication_failed"),
        ("receipt_push_error", None),
    ],
)
def test_optional_shell_keeps_production_and_confirms_only_published_evidence(
    tmp_path, behavior, expected
):
    import os
    import subprocess
    import sys
    import time
    from shlex import quote
    from textwrap import dedent

    publisher = WORKFLOW.parents[2] / "scripts/publish-football-experiments.sh"
    archive, remote = tmp_path / "archive", tmp_path / "remote.git"

    def git(path, *args):
        return subprocess.check_output(["git", "-C", str(path), *args], text=True).strip()

    git(tmp_path, "init", "--bare", str(remote))
    git(tmp_path, "init", str(archive))
    git(archive, "config", "user.email", "offline@example.invalid")
    git(archive, "config", "user.name", "Offline fixture")
    for name in ("state", "matches", "forecasts/day/run"):
        (archive / name).mkdir(parents=True)
        (archive / name / "frozen").write_text("production bytes\n")
    (archive / "feed_manifest.json").write_text("{}\n")
    git(archive, "add", ".")
    git(archive, "commit", "-m", "Freeze official forecasts and confirmations")
    git(archive, "remote", "add", "origin", str(remote))
    git(archive, "push", "origin", "HEAD:refs/heads/data/football-feeds")
    original, ref = git(archive, "rev-parse", "HEAD"), "refs/heads/data/football-feeds"
    path = "forecasts/day/run/optional"
    receipt = path + ".receipt"
    # Reject either the calculated attachment or its receipt. The successful push
    # of an attachment is irreversible for this run even when its receipt is rejected.
    hook = remote / "hooks/pre-receive"
    hook.write_text(
        dedent(f"""\
        #!/bin/bash
        read -r old new ref
        if [[ "$MODE" == push_error ]] &&
           [[ "$(git show "$new:{path}" 2>/dev/null)" == generated ]]; then exit 1; fi
        if [[ "$MODE" == receipt_push_error ]] &&
           git cat-file -e "$new:{receipt}" 2>/dev/null; then exit 1; fi
        """)
    )
    hook.chmod(0o755)
    fake_python = tmp_path / "python"
    fake_python.write_text(
        dedent(f"""\
        #!/bin/bash
        set -eu
        if [[ "$1" == -I && ( "$4" == */archive_originals.py || "$4" == */archive_sizes.py ) ]]
        then
            exec {quote(sys.executable)} "$@"
        fi
        if [[ "$2" == zucai.formal_model ]]; then
            # This fixture has no prior model; match the real --previous CLI contract.
            if [[ "${{7:-}}" != --previous ]]; then printf 'dixon-coles\\n'; fi
            exit 0
        fi
        if [[ "$2" == zucai.forecast_publication ]]; then
            candidate=$4
            git -C "$candidate" cat-file -e "$6:{path}"
            cp "$candidate/{path}" "$candidate/{receipt}"
            exit 0
        fi
        candidate=$5
        [[ "$candidate" != "$ORIGINAL_ARCHIVE" ]]
        [[ "$9" == "$PRODUCTION_STATE" ]]
        test "$(git -C "$candidate" rev-parse origin/data/football-feeds)" = "$PRODUCTION_HEAD"
        test ! -e "$candidate/{path}"
        if [[ "$3" == experiment-unavailable ]]; then
            printf '%s\\n' "${{11}}" > "$candidate/{path}"
            exit 0
        fi
        printf 'generated\\n' > "$candidate/{path}"
        case "$MODE" in
          error) exit 12 ;;
          memory) exit 86 ;;
          killed) exit 137 ;;
          timeout) sleep 10 ;;
          cancel) kill -TERM "$$" ;;
        esac
        """)
    )
    fake_python.chmod(0o755)
    state = tmp_path / "production-state"
    state.mkdir()
    summary = tmp_path / "summary.md"
    env = dict(
        os.environ,
        PATH=str(tmp_path) + os.pathsep + os.environ["PATH"],
        MODE=behavior,
        ORIGINAL_ARCHIVE=str(archive),
        PRODUCTION_HEAD=original,
        PRODUCTION_STATE=str(state),
        GITHUB_STEP_SUMMARY=str(summary),
        GITHUB_RUN_ID="100",
        GITHUB_RUN_ATTEMPT="1",
    )
    if behavior == "near_job_deadline":
        env["PREDICT_OPTIONAL_DEADLINE"] = str(int(time.time()) + 25)
    result = subprocess.run(
        [
            "bash",
            str(publisher),
            str(archive),
            str(state),
            "1" if behavior == "timeout" else "60",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=12,
    )
    assert result.returncode == 0, result.stderr + "\n" + result.stdout
    assert git(archive, "rev-parse", "HEAD") == original
    assert git(archive, "status", "--porcelain") == ""
    assert git(remote, "show", ref + ":forecasts/day/run/frozen") == "production bytes"
    assert git(remote, "show", ref + ":" + path) == (expected or "generated")
    if expected is not None:
        assert git(remote, "show", ref + ":" + receipt) == expected
    else:
        assert (
            subprocess.run(
                ["git", "-C", str(remote), "cat-file", "-e", ref + ":" + receipt],
                capture_output=True,
                check=False,
            ).returncode
            != 0
        )
    summary_text = summary.read_text()
    assert "实验阶段开始" in summary_text and "实验阶段用时" in summary_text
    if behavior == "receipt_push_error":
        assert "实验归档已推送，发布回执未确认（experiment_publication_failed）" in summary_text
    elif behavior != "success":
        assert f"实验未生成（{expected}）" in summary_text
    assert git(archive, "worktree", "list", "--porcelain").count("worktree ") == 1
