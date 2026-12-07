import json
import os
import subprocess
import sys
from pathlib import Path
from shlex import quote
from textwrap import dedent

import pytest

from sfc_publication_support import git, prepare_remote
from zucai.formal_model import DIXON_COLES, GOAL_PRICING, frozen_formal_model, load_formal_model

ROOT = Path(__file__).resolve().parents[1]
RUN = "149-1"
PUBLISHED_REF = "refs/heads/data/football-feeds"


def test_committed_pointer_is_valid_and_selection_is_frozen(tmp_path):
    committed = load_formal_model(path=ROOT / "data/model/formal_model.json")
    assert committed.configuration_error is None
    assert frozen_formal_model(committed.fields()) == committed
    path = tmp_path / "formal_model.json"
    document = {
        "formal": GOAL_PRICING,
        "version": "t142-v1",
        "changed_on": "2026-12-04",
        "reason": "离线验证",
    }
    path.write_text(json.dumps(document))
    selected = load_formal_model(path=path)
    path.write_text(json.dumps(document | {"formal": DIXON_COLES, "version": None}))
    assert load_formal_model(path=path).name == DIXON_COLES
    assert frozen_formal_model(selected.fields()).name == GOAL_PRICING
    assert frozen_formal_model(selected.fields()).version == "t142-v1"
    assert frozen_formal_model({}).name == DIXON_COLES
    with pytest.raises(ValueError, match="冻结记录缺少"):
        frozen_formal_model({"formal_model": GOAL_PRICING})


@pytest.mark.parametrize(
    "content",
    [
        None,
        "{",
        "[]",
        '{"formal":"goal-pricing","version":"t149-future","changed_on":"2026-12-04","reason":"试"}',
        '{"formal":"dixon-coles","version":"t142-v1","changed_on":"2026-12-04","reason":"试"}',
        '{"formal":"goal-pricing","version":"t142-v1","changed_on":"2026-02-30","reason":"试"}',
        '{"formal":"goal-pricing","formal":"dixon-coles","version":null,'
        '"changed_on":"2026-12-04","reason":"试"}',
        '{"formal":"dixon-coles","version":null,"changed_on":"2026-12-04","reason":" "}',
    ],
)
def test_missing_or_invalid_pointer_uses_dixon_coles_with_reason(tmp_path, content):
    path = tmp_path / "formal_model.json"
    if content is not None:
        path.write_text(content)
    model = load_formal_model(path=path)
    assert model.name == DIXON_COLES and model.version is None
    assert model.configuration_error == (
        "formal_model_pointer_missing" if content is None else "formal_model_pointer_invalid"
    )


def test_explicit_override_is_versioned_and_only_available_offline(tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    nonexistent_config = tmp_path / "formal_model.json"
    selected = load_formal_model(override="goal-pricing:t148-v1", path=nonexistent_config)
    assert selected.name == GOAL_PRICING and selected.version == "t148-v1"
    assert selected.configuration_error is None
    assert load_formal_model(override="dixon-coles", path=nonexistent_config).name == DIXON_COLES
    with pytest.raises(ValueError, match="名称或版本无效"):
        load_formal_model(override="goal-pricing", path=nonexistent_config)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    with pytest.raises(ValueError, match="只能从仓库读取"):
        load_formal_model(override="dixon-coles", path=nonexistent_config)


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("success", "complete"),
        ("error", "failed"),
        ("timeout", "timeout"),
        ("previous", "complete"),
    ],
)
def test_shell_publishes_old_model_after_official_receipt_and_before_experiments(
    tmp_path, mode, expected
):
    archive = tmp_path / "archive"
    archive.mkdir()
    batch = "forecasts/2026-12-04/149-1"
    (archive / batch).mkdir(parents=True)
    (archive / batch / "forecast.json").write_text("confirmed goal pricing forecast\n")
    (archive / batch / "forecast.receipt").write_text("confirmed official receipt\n")
    manifest = {
        "runs": {
            RUN: {"formal_model": GOAL_PRICING, "formal_model_version": "t142-v1"},
        },
    }
    if mode == "previous":
        manifest["runs"][RUN].update(
            formal_model_version="t164-pre", previous_model_version="t148-v1"
        )
    (archive / "forecast_manifest.json").write_text(json.dumps(manifest))
    for name in ("state", "matches"):
        (archive / name).mkdir()
        (archive / name / "frozen").write_text("original\n")
    (archive / "feed_manifest.json").write_text("{}")
    remote = prepare_remote(archive, "2026-12-04T09:40:00Z")
    initial = git(archive, "rev-parse", "HEAD")

    # Keep the real Git pushes, paired with the frozen official files, while stubbing only
    # the commands that calculate/validate model attachments.
    fake_python = tmp_path / "python"
    fake_python.write_text(
        dedent(f"""\
        #!/bin/bash
        set -euo pipefail
        if [[ "$1" != -m || "$2" == zucai.formal_model ]]; then
          exec {quote(sys.executable)} "$@"
        fi
        batch={batch}
        if [[ "$2" == zucai.forecast_publication ]]; then
          archive=$4
          if [[ "${{7:-}}" == --dixon-coles-run ]]; then
            name=dixon_coles
            [[ "$8" == {RUN} ]]
          elif [[ "${{7:-}}" == --previous-goal-run ]]; then
            name=goal_pricing_previous
            [[ "$8" == {RUN} ]]
          else
            name=experimental
          fi
          git -C "$archive" show "$6:$batch/$name.json" > "$archive/$batch/$name.receipt"
          printf '%s\\n' "$name receipt" >> "$EVENTS"
          exit
        fi
        archive=$5
        [[ "$archive" != "$ORIGINAL_ARCHIVE" ]]
        [[ -f "$archive/$batch/forecast.receipt" ]]
        case "$3" in
          previous-goal-pricing)
            [[ "$MODE" == previous ]]
            printf 'previous-goal-pricing %s %s %s\\n' \
              "$PYTHONHASHSEED" "$OPENBLAS_NUM_THREADS" "$OMP_NUM_THREADS" >> "$EVENTS"
            printf 'complete\\n' > "$archive/$batch/goal_pricing_previous.json" ;;
          dixon-coles)
            [[ ! -e "$archive/$batch/dixon_coles.json" ]]
            if [[ "${{10:-}}" == --reason ]]; then
              printf '%s\\n' "${{11}}" > "$archive/$batch/dixon_coles.json"
              printf '%s\\n' "dixon-coles ${{11}}" >> "$EVENTS"
            else
              if [[ "$MODE" == previous ]]; then
                previous_receipt="origin/data/football-feeds:$batch/goal_pricing_previous.receipt"
                [[ "$(git -C "$archive" show "$previous_receipt")" == complete ]]
              else
                [[ "$(git -C "$archive" rev-parse origin/data/football-feeds)" == "$FORMAL_HEAD" ]]
              fi
              printf '%s\\n' 'dixon-coles attempt' >> "$EVENTS"
              printf '%s\\n' 'partial' > "$archive/$batch/dixon_coles.json"
              case "$MODE" in
                error) exit 21 ;;
                timeout) sleep 5 ;;
              esac
              printf '%s\\n' 'complete' > "$archive/$batch/dixon_coles.json"
            fi ;;
          experiments)
            receipt_path="origin/data/football-feeds:$batch/dixon_coles.receipt"
            [[ "$(git -C "$archive" show "$receipt_path")" == "$EXPECTED" ]]
            printf '%s\\n' 'experiments' >> "$EVENTS"
            printf '%s\\n' "$EXPECTED" > "$archive/$batch/experimental.json" ;;
          *) printf '%s\\n' "unexpected operation: $3" >> "$EVENTS"; exit 95 ;;
        esac
        """)
    )
    fake_python.chmod(0o755)
    fake_timeout = tmp_path / "timeout"
    fake_timeout.write_text(
        dedent("""\
        #!/bin/bash
        if [[ "$MODE" == timeout && " $* " == *" dixon-coles "* &&
              " $* " != *" --reason "* ]]; then
          exec /usr/bin/timeout --signal=TERM --kill-after=1s 1s "${@:4}"
        fi
        exec /usr/bin/timeout "$@"
        """)
    )
    fake_timeout.chmod(0o755)
    state = tmp_path / "production-state"
    state.mkdir()
    summary, events = tmp_path / "summary", tmp_path / "events"
    subprocess.run(
        [
            "bash",
            str(ROOT / "scripts/publish-football-experiments.sh"),
            str(archive),
            str(state),
            "60",
        ],
        env=os.environ
        | {
            "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"],
            "PYTHONPATH": str(ROOT / "src"),
            "MODE": mode,
            "ORIGINAL_ARCHIVE": str(archive),
            "FORMAL_HEAD": initial,
            "EXPECTED": expected,
            "EVENTS": str(events),
            "GITHUB_RUN_ID": "149",
            "GITHUB_RUN_ATTEMPT": "1",
            "GITHUB_SHA": "a" * 40,
            "PYTHONHASHSEED": "23",
            "OPENBLAS_NUM_THREADS": "2",
            "OMP_NUM_THREADS": "3",
            "GITHUB_STEP_SUMMARY": str(summary),
            "PREDICT_OPTIONAL_DEADLINE": "",
        },
        check=True,
        capture_output=True,
        timeout=30,
    )
    previous_events = (
        ["previous-goal-pricing 0 1 1", "goal_pricing_previous receipt"]
        if mode == "previous"
        else []
    )
    assert events.read_text().splitlines() == [
        *previous_events,
        "dixon-coles attempt",
        *([] if expected == "complete" else [f"dixon-coles {expected}"]),
        "dixon_coles receipt",
        "experiments",
        "experimental receipt",
    ]
    assert git(archive, "rev-parse", "HEAD") == initial
    assert git(archive, "status", "--porcelain") == ""
    assert git(archive, "worktree", "list", "--porcelain").count("worktree ") == 1
    assert (
        git(remote, "show", f"{PUBLISHED_REF}:{batch}/forecast.json")
        == "confirmed goal pricing forecast"
    )
    assert (
        git(remote, "show", f"{PUBLISHED_REF}:{batch}/forecast.receipt")
        == "confirmed official receipt"
    )
    if mode == "previous":
        assert (
            git(remote, "show", f"{PUBLISHED_REF}:{batch}/goal_pricing_previous.receipt")
            == "complete"
        )
    assert git(remote, "show", f"{PUBLISHED_REF}:{batch}/dixon_coles.receipt") == expected
    assert git(remote, "show", f"{PUBLISHED_REF}:{batch}/experimental.receipt") == expected
    shown = summary.read_text()
    assert shown.index("旧模型后台阶段用时") < shown.index("实验阶段开始")
