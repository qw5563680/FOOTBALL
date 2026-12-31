"""A tail with another write waiting behind it must leave before unpacking anything."""

import json

import pytest

from zucai import cloud_stats


def _start(monkeypatch, tmp_path, waiting):
    steps = []
    for name, value in (
        ("GITHUB_ACTIONS", "true"),
        ("GITHUB_EVENT_NAME", "workflow_run"),
        ("GITHUB_RUN_ID", "235"),
        ("ZUCAI_STATS_TAIL_STARTED", "0"),  # Already past the stop time. Check the queue anyway.
        ("GITHUB_REF", "refs/heads/main"),
        ("GITHUB_OUTPUT", str(tmp_path / "output")),
        ("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md")),
    ):
        monkeypatch.setenv(name, value)

    def queue_waiting(client, run_id):
        steps.append(("queue", run_id))
        return waiting(len(steps))

    def restore(archive, database):
        steps.append("restore")
        raise ValueError("local fixture: the test ends here")

    monkeypatch.setattr(cloud_stats, "actions_client", object)
    monkeypatch.setattr(cloud_stats, "queue_waiting", queue_waiting)
    monkeypatch.setattr(cloud_stats, "restore_feeds", restore)
    monkeypatch.setattr(cloud_stats, "ReleaseStore", lambda: pytest.fail("附件库不该打开"))
    argv = ["tail", "--archive", "missing", "--db", str(tmp_path / "new.db"), "--run-id", "235-1"]
    return cloud_stats.main(argv), steps


def test_a_waiting_write_ends_the_tail_before_it_unpacks_anything(monkeypatch, tmp_path):
    code, steps = _start(monkeypatch, tmp_path, lambda _: True)
    assert (code, steps) == (0, [("queue", 235)])
    assert (tmp_path / "output").read_text(encoding="utf-8") == (
        f"status=complete\nreason_codes={json.dumps([])}\n"
    )
    summary = (tmp_path / "summary.md").read_text(encoding="utf-8")
    assert "API 请求 0" in summary and "结束状态：有其他数据写入在排队" in summary


def test_an_empty_or_unreadable_queue_changes_nothing(monkeypatch, tmp_path):
    def unreadable(_):
        raise OSError("local fixture: no answer")

    for waiting in (lambda _: False, unreadable):
        assert _start(monkeypatch, tmp_path, waiting) == (1, [("queue", 235), "restore"])
