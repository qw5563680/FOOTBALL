"""Check the temporary timezone probe without dispatching Actions or making requests."""

import io
import json
import re
from pathlib import Path
from urllib import request

import pytest

from test_stats_workflow import script

WORKFLOW = Path(__file__).parents[1] / ".github/workflows/schedule-timezone-probe.yml"


def test_trial_has_one_explicit_utc_schedule_and_no_write_access():
    workflow = WORKFLOW.read_text(encoding="utf-8")
    triggers = workflow.split("on:\n", 1)[1].split("\n\n", 1)[0]
    assert triggers.splitlines() == [
        "  schedule:",
        "    - cron: '23 */3 * * *'",
        '      timezone: "Etc/UTC"',
        "    - cron: '53 */3 * * *'",
        "  workflow_dispatch:",
    ]
    assert re.findall(r"^\s*permissions:(.*)$", workflow, re.M) == [" {}"]
    assert not re.search(r"^\s*(concurrency|uses):", workflow, re.M)
    assert "secrets" not in workflow.casefold()
    assert not re.search(r"\b(?:github\.token|GITHUB_TOKEN|GH_TOKEN|Authorization)\b", workflow)
    assert re.findall(r"^  (\w+):\s*$", workflow.split("jobs:\n", 1)[1], re.M) == ["record"]


@pytest.mark.parametrize(
    ("schedule", "created", "expected"),
    [
        ("23 */3 * * *", "2026-12-07T03:23:00Z", "`2026-12-07T03:23:00Z`"),
        ("53 */3 * * *", "2026-12-07T08:57:23Z", "`2026-12-07T06:53:00Z`"),
        ("23 */3 * * *", "2026-12-07T00:22:59Z", "`2026-12-06T21:23:00Z`"),
        ("", "2026-12-07T03:46:05Z", "—（手动触发）"),
    ],
)
def test_summary_uses_run_metadata_and_nearest_nominal_tick(
    monkeypatch, tmp_path, schedule, created, expected
):
    summary = tmp_path / "summary"
    env = {
        "GITHUB_API_URL": "https://api.github.test",
        "GITHUB_REPOSITORY": "owner/schedule-probe",
        "GITHUB_RUN_ID": "123",
        "EVENT_SCHEDULE": schedule,
        "GITHUB_STEP_SUMMARY": str(summary),
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    urls = []

    def metadata(url, *, timeout):
        urls.append(url)
        assert timeout == 5
        return io.BytesIO(
            json.dumps({"created_at": created, "run_started_at": "2026-12-08T12:00:00Z"}).encode()
        )

    monkeypatch.setattr(request, "urlopen", metadata)
    opening, *python, closing = script(WORKFLOW.read_text(encoding="utf-8")).splitlines()
    assert opening == "python3 - <<'PY'" and closing == "PY"
    exec(compile("\n".join(python), str(WORKFLOW), "exec"), {})
    assert urls == ["https://api.github.test/repos/owner/schedule-probe/actions/runs/123"]
    assert summary.read_text(encoding="utf-8").splitlines() == [
        f"- `github.event.schedule` `{schedule or '手动触发'}`",
        f"- 运行建立时刻（UTC） `{created}`",
        f"- 本应触发时刻（UTC，最近名义档） {expected}",
    ]
