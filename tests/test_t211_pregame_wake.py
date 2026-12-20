"""Exercise the Actions entry points offline with an isolated clock and command."""

import hashlib
import json
import subprocess
import textwrap
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

FLOW = Path(".github/workflows/football-pregame-lineups.yml").read_text()
NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)


def archive(root, hours=1, *, withdrawn=False, issue=False):
    feed = {"files": {}, "columns": {"matches": ["match_id", "kickoff_utc"]}}

    def save(name, data):
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data.encode())
        feed["files"][name] = hashlib.sha256(p.read_bytes()).hexdigest()

    rows = (
        "business_date,match_id,captured_utc,matchStatus,sellStatus,retained\n"
        "2026-12-19,jc:1,2026-12-19T11:00:00Z,Selling,1,1\n"
        "2026-12-20,jc:1,2026-12-20T09:00:00Z,Selling,2,0\n"
    )
    if withdrawn:
        rows += "2026-12-20,jc:1,2026-12-20T10:00:00Z,Closed,0,0\n"
    save("state/audit/jc_catalog/2026-12.csv", rows)
    if issue:
        save(
            "state/sfc/26180.json",
            json.dumps(
                {"issue": {"observed_utc": NOW.isoformat()}, "matches": [{"match_id": "fd:3"}]}
            ),
        )
    games = [("jc:1", hours), ("jc:2", 0.1), ("fd:3", 0.5)]
    save(
        "state/matches.jsonl",
        "".join(
            json.dumps([key, (NOW + timedelta(hours=h)).isoformat()]) + "\n" for key, h in games
        ),
    )
    (root / "feed_manifest.json").write_text(json.dumps(feed))
    return root


@pytest.mark.parametrize(
    "hours,withdrawn,issue,expected",
    [
        (1, False, False, 1),
        (8, False, False, 8),
        (8.01, False, False, None),
        (1, True, False, None),
        (0, False, False, None),
        (-1, False, False, None),
        (1, False, True, 0.5),
        (1, True, True, 0.5),
    ],
)
def test_horizon(tmp_path, hours, withdrawn, issue, expected):
    from zucai.pregame_watch import next_kickoff

    root = archive(tmp_path, hours, withdrawn=withdrawn, issue=issue)
    found = next_kickoff(root, NOW, 8)
    assert found == (NOW + timedelta(hours=expected) if expected else None)


def test_corrupt_data_is_not_a_quiet_period(tmp_path):
    from zucai.pregame_watch import main

    args = ["--archive", str(tmp_path), "--hours", "8"]
    assert main(args) != 0
    archive(tmp_path)
    (tmp_path / "state/matches.jsonl").write_text("")
    assert main(args) != 0


def test_watcher_alone_is_serialized():
    top, jobs = FLOW.split("\njobs:\n")
    gate, watcher = jobs.split("\n  collect:\n")
    assert "concurrency:" not in top + gate
    assert "group: football-pregame-lineups" in watcher and "cancel-in-progress: false" in watcher
    assert "timeout-minutes: 350" in watcher and "needs: gate" in watcher
    assert "actions: write" in watcher and "contents: write" in watcher
    assert "3,13,23,33,43,53 * * * *" in top
    assert "write-football-feed-data" not in FLOW
    assert "/state/teams.jsonl" in watcher
    assert "refs/heads/main" in gate
    assert "inputs.relay" in FLOW and "workflow_dispatch:" in top
    assert "shell: python watch.py {0}" in watcher
    assert "success() && !cancelled() && steps.watch.outputs.relay == 'true'" in watcher
    assert "inputs[relay]=true" in watcher and "ref=main" in watcher


def gate_step():
    block = FLOW.split("shell: python\n", 1)[1].split("run: |\n", 1)[1].split("\n  collect:", 1)[0]
    return textwrap.dedent(block)


@pytest.mark.parametrize(
    "status,allowed",
    [
        (None, True),
        ("completed", True),
        ("queued", False),
        ("pending", False),
        ("waiting", False),
        ("requested", False),
        ("in_progress", False),
        ("unknown", False),
    ],
)
def test_gate_reads_all_pages_and_excludes_self(tmp_path, monkeypatch, status, allowed):
    pages = [{"workflow_runs": [{"id": 12, "status": "in_progress"}]}]
    if status:
        pages.append({"workflow_runs": [{"id": 1, "status": status}]})

    def query(args, **kwargs):
        assert "--paginate" in args and "--slurp" in args
        return json.dumps(pages)

    monkeypatch.setattr(subprocess, "check_output", query)
    assert run_gate(tmp_path, monkeypatch, False) == allowed


def run_gate(root, monkeypatch, relay):
    for k, v in {
        "RELAY": str(relay).lower(),
        "GITHUB_OUTPUT": str(root / "out"),
        "GITHUB_REPOSITORY": "example/repo",
        "GITHUB_RUN_ID": "12",
    }.items():
        monkeypatch.setenv(k, v)
    exec(gate_step(), {})
    return (root / "out").read_text().strip() == "start=true"


def test_gate_relay_never_queries_and_error_allows_entry(tmp_path, monkeypatch):
    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, ["gh"])

    monkeypatch.setattr(subprocess, "check_output", lambda *_a, **_k: pytest.fail("relay queried"))
    assert run_gate(tmp_path, monkeypatch, True)
    (tmp_path / "out").unlink()
    monkeypatch.setattr(subprocess, "check_output", fail)
    assert run_gate(tmp_path, monkeypatch, False)


def load_watch():
    source = FLOW.split("cat > watch.py <<'PY'\n", 1)[1].split("\n          PY\n", 1)[0]
    watcher = {"__name__": "offline"}
    exec(textwrap.dedent(source), watcher)
    return watcher


def test_watch_boundaries(monkeypatch, tmp_path):
    watcher = load_watch()
    assert watcher["DURATION"] == 330 * 60
    assert watcher["INTERVAL"] == 5 * 60
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))

    def error(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "offline")

    monkeypatch.setattr(subprocess, "check_output", error)
    assert watcher["upcoming"]()
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: "")
    assert not watcher["upcoming"]()
    assert "之后 8 小时没有要守的比赛，等定时再叫" in (tmp_path / "summary").read_text()
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: "2026-12-20T14:30:00Z\n")
    assert watcher["upcoming"]()


@pytest.mark.parametrize(
    "relay,games,results,starts,code,dispatch",
    [
        (False, [False], [], [], 0, False),
        (False, [True, False], [True] * 4, [31, 300, 600, 900], 0, False),
        (True, [True], [False, False, True, False], [31, 300, 600, 900], 0, True),
        (True, [], [False] * 3, [31, 300, 600], 1, False),
    ],
)
def test_wall_clock_and_handoff(
    monkeypatch, tmp_path, relay, games, results, starts, code, dispatch
):
    from types import SimpleNamespace

    module = load_watch()
    output = tmp_path / "output"
    summary = tmp_path / "summary"
    monkeypatch.setenv("RELAY", str(relay).lower())
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    clock = 31
    seen = []

    def advance(seconds):
        nonlocal clock
        clock += seconds

    def fake(script, number, *_):
        assert script == "offline" and number == len(seen) + 1
        seen.append(clock)
        advance(11)
        return results[number - 1]

    future = iter(games)
    module.update(
        time=SimpleNamespace(time=lambda: clock, monotonic=lambda: clock, sleep=advance),
        DURATION=905,
        upcoming=lambda: next(future),
        collect=fake,
        refresh=lambda: None,
    )
    assert module["watch"]("offline") == code
    assert seen == starts and not list(future)
    assert (output.exists() and output.read_text().strip() == "relay=true") == dispatch
    if code:
        assert "连续 3 轮失败" in summary.read_text()


def test_refresh_replaces_only_a_successful_sparse_checkout(tmp_path, monkeypatch, capsys):
    def git(folder, *args):
        return subprocess.check_output(
            [
                "git",
                "-C",
                str(folder),
                "-c",
                "user.name=offline",
                "-c",
                "user.email=offline@example.invalid",
                "-c",
                "commit.gpgsign=false",
                "-c",
                "core.hooksPath=/dev/null",
                *args,
            ],
            text=True,
        ).strip()

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_TOKEN", "offline")
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    origin = tmp_path / "origin"
    origin.mkdir()
    git(origin, "init", "-b", "data/football-feeds")
    git(origin, "config", "uploadpack.allowFilter", "true")
    (origin / "other").write_text("not checked out")
    manifest = origin / "feed_manifest.json"
    manifest.write_text("first")
    git(origin, "add", ".")
    git(origin, "commit", "-m", "first")
    git(
        tmp_path,
        "clone",
        "--depth=1",
        "--no-checkout",
        "--filter=blob:none",
        origin.as_uri(),
        "cloud-data",
    )
    data = tmp_path / "cloud-data"
    git(data, "sparse-checkout", "set", "--no-cone", "/feed_manifest.json")
    git(data, "checkout", "--detach")
    refresh = load_watch()["refresh"]
    refresh()
    assert "赛程已更新" not in capsys.readouterr().out
    manifest.write_text("second")
    git(origin, "commit", "-am", "second")
    refresh()
    assert "赛程已更新" in capsys.readouterr().out
    assert (data / "feed_manifest.json").read_text() == "second"
    assert not (data / "other").exists()
    origin.rename(tmp_path / "offline")
    refresh()
    assert "沿用已有清单" in capsys.readouterr().out
    assert (data / "feed_manifest.json").read_text() == "second"
