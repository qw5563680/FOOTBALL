"""Verify both daily handoff paths using offline GitHub responses and a fake clock."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from zucai import stats_tail
from zucai.cloud_stats import require_actions
from zucai.watchdog import DAILY_MARKER

REPO = "example/FOOTBALL"
NOW = datetime(2026, 12, 7, 22, 4, 12, tzinfo=UTC)
SOURCE_ID, WORKFLOW_ID, TAIL_ID = 123, 456, 987
SOURCE_TITLE = "Football technical data tail / source 123 / attempt 1"


def _source(**changes):
    return {
        "id": SOURCE_ID,
        "run_attempt": 1,
        "workflow_id": WORKFLOW_ID,
        "head_branch": "main",
        "repository": {"full_name": REPO},
        "head_repository": {"full_name": REPO},
        "event": "workflow_dispatch",
        "status": "completed",
        "conclusion": "success",
        "actor": {"login": "github-actions[bot]"},
        "triggering_actor": {"login": "owner"},
        "created_at": "2026-12-07T20:58:00Z",
    } | changes


def _inputs(attempt=1):
    return {"inputs": {"source_run_id": str(SOURCE_ID), "source_run_attempt": str(attempt)}}


class _Clock:
    def __init__(self, start=NOW):
        self.start = start
        self.seconds = 0
        self.sleeps = []

    def now(self):
        return self.start + timedelta(seconds=self.seconds)

    def monotonic(self):
        return self.seconds

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.seconds += seconds


class _Actions:
    root = f"/repos/{REPO}/actions"
    workflow = f"{root}/workflows/football-feeds.yml"

    def __init__(self, source=None, *, statuses=None, digest="success", manual=True):
        self.source = _source() if source is None else source
        self.statuses = list(statuses or [self.source["status"]])
        self.digest = digest
        self.manual = manual
        self.tail_runs = []
        self.tail_jobs = {}
        self.waiting = []
        self.lookups = []

    def request(self, path, *, query=None):
        self.lookups.append((path, query))
        if path == self.workflow:
            return {"id": WORKFLOW_ID}
        if path.startswith(f"{self.root}/runs/{SOURCE_ID}/attempts/"):
            status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
            return self.source | {"status": status}
        assert path in {
            f"{self.root}/workflows/{workflow}/runs" for workflow in stats_tail.WORKFLOWS
        }
        runs = self.waiting if query["status"] == "queued" else []
        return {"workflow_runs": runs, "total_count": len(runs)}

    def listing(self, path, field, **query):
        self.lookups.append((path, query))
        if path == f"{self.root}/runs/{SOURCE_ID}/attempts/{self.source['run_attempt']}/jobs":
            assert field == "jobs"
            steps = [{"name": DAILY_MARKER, "conclusion": "success"}] if self.manual else []
            return [
                {"name": "predict", "conclusion": "success", "steps": steps},
                {"name": "digest", "conclusion": self.digest, "steps": []},
            ]
        if path == f"{self.root}/workflows/football-stats-tail.yml/runs":
            assert field == "workflow_runs"
            assert query == {
                "branch": "main",
                "event": "workflow_dispatch",
                "created": ">=2026-12-07T20:58:00+00:00",
            }
            return self.tail_runs
        assert path.endswith("/jobs") and field == "jobs" and query == {"filter": "all"}
        return self.tail_jobs[int(path.split("/")[-2])]


def _admit(client, *, event_name="workflow_dispatch", event=None, clock=None):
    clock = clock or _Clock()
    return stats_tail.admit(
        client,
        event_name,
        event if event is not None else _inputs(),
        REPO,
        TAIL_ID,
        clock=clock.now,
        monotonic=clock.monotonic,
        sleep=clock.sleep,
    )


@pytest.mark.parametrize("digest", ["success", "failure"])
def test_completed_bot_attempt_uses_daily_checks(digest):
    client = _Actions(digest=digest)
    client.waiting = [{"id": TAIL_ID}]
    assert _admit(client) == (True, "已核实整条每日链完成，允许补采", 1)
    assert client.lookups[:3] == [
        (client.workflow, None),
        (f"{client.root}/runs/123/attempts/1", None),
        (f"{client.root}/runs/123/attempts/1/jobs", {}),
    ]


def test_polling_waits_for_the_requested_attempt_and_stops_after_ten_minutes():
    clock = _Clock()
    client = _Actions(statuses=["queued", "in_progress", "completed"])
    assert _admit(client, clock=clock) == (True, "已核实整条每日链完成，允许补采", 3)
    assert clock.sleeps == [15, 15]
    clock = _Clock()
    client = _Actions(statuses=["in_progress"])
    assert _admit(client, clock=clock) == (False, "等待满 10 分钟，来源运行仍未结束", 41)
    assert clock.seconds == 600 and clock.sleeps == [15] * 40
    assert len(client.lookups) == 42  # workflow metadata plus 41 attempt polls


def test_source_that_completes_at_last_poll_can_still_be_admitted():
    clock = _Clock()
    client = _Actions(statuses=["in_progress"] * 40 + ["completed"])
    assert _admit(client, clock=clock) == (True, "已核实整条每日链完成，允许补采", 41)
    assert clock.seconds == 600


@pytest.mark.parametrize(
    "changes,digest,manual",
    [
        ({"conclusion": "cancelled"}, "success", True),
        ({"conclusion": "skipped"}, "success", True),
        ({}, "skipped", True),
        ({}, "cancelled", True),
        ({}, "success", False),
    ],
)
def test_ineligible_daily_source_is_rejected(changes, digest, manual):
    client = _Actions(_source(**changes), digest=digest, manual=manual)
    assert _admit(client) == (False, "来源不是已跑过日报的整条每日链", 1)


def test_clock_is_checked_after_source_completion_and_other_writers_block():
    client = _Actions(statuses=["in_progress", "completed"])
    clock = _Clock(datetime(2026, 12, 8, 1, 59, 45, tzinfo=UTC))
    assert _admit(client, clock=clock) == (False, "距下一班不超过 40 分钟", 2)
    client = _Actions(statuses=["in_progress", "completed"])
    clock = _Clock(datetime(2026, 12, 8, 1, 59, 44, tzinfo=UTC))
    assert _admit(client, clock=clock) == (True, "已核实整条每日链完成，允许补采", 2)
    client = _Actions()
    client.waiting = [{"id": 321}]
    assert _admit(client) == (False, "有其他数据写入在排队", 1)


@pytest.mark.parametrize(
    "changes",
    [
        {"id": 124},
        {"run_attempt": 2},
        {"workflow_id": 110},
        {"head_branch": "other"},
        {"head_repository": {"full_name": "fork/FOOTBALL"}},
        {"repository": {"full_name": "fork/FOOTBALL"}},
        {"actor": {"login": "owner"}, "triggering_actor": {"login": "github-actions[bot]"}},
        {"event": "schedule"},
    ],
)
def test_manual_route_requires_verified_original_bot_run(changes):
    client = _Actions(_source(**changes))
    allowed, reason, polls = _admit(client)
    assert not allowed and "自带钥匙启动的每日工作流" in reason and polls == 1
    assert len(client.lookups) == 2


@pytest.mark.parametrize("event", ["schedule", "workflow_dispatch"])
def test_workflow_run_keeps_owner_route_and_rejects_bot_even_if_owner_retried(event):
    bot = _source(event=event)
    owner = bot | {"actor": {"login": "owner"}, "triggering_actor": {"login": stats_tail.BOT}}
    client = _Actions(owner, manual=event == "workflow_dispatch")
    assert _admit(client, event_name="workflow_run", event={"workflow_run": owner})[0]
    client = _Actions(bot)
    assert _admit(client, event_name="workflow_run", event={"workflow_run": bot}) == (
        False,
        "自带钥匙启动的每日链由手动入口接续",
        0,
    )
    assert not client.lookups


def test_already_admitted_attempt_even_on_tail_rerun_is_skipped_but_next_source_can_run():
    client = _Actions()
    client.tail_runs = [{"id": TAIL_ID, "display_title": SOURCE_TITLE}]
    mark = {"name": "Record accepted tail admission", "conclusion": "skipped"}
    client.tail_jobs[TAIL_ID] = [{"name": "admission", "steps": [mark]}]
    assert _admit(client)[0]
    # The collector can fail or be cancelled after admission. The older marker still applies.
    mark["conclusion"] = "success"
    client.tail_jobs[TAIL_ID].append({"name": "collect", "conclusion": "failure", "steps": []})
    assert _admit(client) == (False, "这一次来源尝试已放行过补采", 1)
    client.source["run_attempt"] = 2
    assert _admit(client, event=_inputs(2))[0]


def test_unknown_previous_admission_without_visible_marker_blocks_new_collection():
    client = _Actions()
    client.tail_runs = [{"id": 700, "display_title": SOURCE_TITLE}]
    client.tail_jobs[700] = [{"name": "admission", "conclusion": "success", "steps": []}]
    assert _admit(client) == (False, "无法核实每日链或排队状态，未安排补采", 1)


@pytest.mark.parametrize("value", ["0", "01", "1/attempts/2", 1])
def test_invalid_or_noncanonical_input_is_rejected_before_api_calls(value):
    client = _Actions()
    payload = _inputs()
    payload["inputs"]["source_run_id"] = value
    assert _admit(client, event=payload) == (False, "来源运行号或尝试次数无效", 0)
    assert not client.lookups


def test_admission_cli_reports_poll_count_and_preserves_safe_output(tmp_path, monkeypatch):
    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz) if tz is not None else NOW.replace(tzinfo=None)

    monkeypatch.setattr(stats_tail, "datetime", FixedDatetime)
    event, output, summary = [tmp_path / name for name in ("event.json", "output", "summary")]
    event.write_text(json.dumps(_inputs()))
    for key, value in {
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_EVENT_PATH": event,
        "GITHUB_OUTPUT": output,
        "GITHUB_STEP_SUMMARY": summary,
        "GITHUB_REPOSITORY": REPO,
        "GITHUB_RUN_ID": TAIL_ID,
    }.items():
        monkeypatch.setenv(key, str(value))
    monkeypatch.setattr("sys.argv", ["stats_tail", "admit"])
    monkeypatch.setattr(stats_tail, "actions_client", lambda: _Actions())
    stats_tail.main()
    assert output.read_text() == "allowed=true\n"
    assert "来源运行状态共查询 1 次" in summary.read_text()


@pytest.mark.parametrize(
    "event,allowed",
    [
        ("workflow_run", {"tail"}),
        ("workflow_dispatch", {"tail", "daily", "backfill"}),
        ("schedule", {"daily"}),
        ("push", set()),
        (None, set()),
    ],
)
def test_collect_events_change_only_for_tail(monkeypatch, event, allowed):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    if event is not None:
        monkeypatch.setenv("GITHUB_EVENT_NAME", event)
    else:
        monkeypatch.delenv("GITHUB_EVENT_NAME", raising=False)
    for mode in ("tail", "daily", "backfill"):
        if mode in allowed:
            require_actions(mode)
        else:
            with pytest.raises(ValueError, match="仅允许 Actions"):
                require_actions(mode)
    monkeypatch.delenv("GITHUB_ACTIONS")
    with pytest.raises(ValueError, match="仅允许 Actions"):
        require_actions("tail")
