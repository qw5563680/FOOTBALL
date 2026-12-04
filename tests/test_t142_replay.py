"""Exercise the actual coordinate search, cutoff rebuild and held-out output offline."""

import json
import shutil
import sqlite3
from contextlib import closing
from hashlib import sha256

import pytest

from test_train_output_t16 import training_db as training_db
from zucai.predict.goal_pricing import replay

WINDOWS = dict(
    selection_start="2026-09-24T00:00Z",
    selection_end="2026-10-04T00:00Z",
    holdout_start="2026-10-05T00:00Z",
    as_of="2026-10-16T00:00Z",
    fixture=True,
)


def test_default_windows_follow_beijing_days_and_folds_use_utc():
    assert replay.utc(replay.SELECTION_START).isoformat() == "2025-07-31T16:00:00+00:00"
    boundary = replay.utc(replay.HOLDOUT_START)
    assert boundary.isoformat() == "2026-06-30T16:00:00+00:00"
    assert replay.fold_cutoff(boundary, "weekly").isoformat() == "2026-06-28T23:59:59.999999+00:00"


def test_replay_freezes_selection_before_holdout_and_reproduces_archive_bytes(
    training_db, tmp_path, monkeypatch
):
    original_holdout = replay.Replay.holdout
    selections = []

    def check_selection(self, folds, params, comparators, comparisons):
        paths = list(tmp_path.glob("goal-pricing-*/complete/selection.json"))
        assert len(paths) == 1
        frozen = paths[0].read_bytes()
        spec = json.loads(frozen)
        assert len(spec["trials"]) == 27
        assert spec["n"] > 0
        assert all(
            match["kickoff_utc"] >= replay.utc(spec["end_utc"])
            for _, batch in folds
            for match in batch
        )
        selections.append(sha256(frozen).hexdigest())
        return original_holdout(self, folds, params, comparators, comparisons)

    monkeypatch.setattr(replay.Replay, "holdout", check_selection)
    source_hash = sha256(training_db.read_bytes()).hexdigest()
    first = tmp_path / "first"
    second = tmp_path / "second"
    summary = replay.run(training_db, first, **WINDOWS)
    assert replay.run(training_db, second, **WINDOWS) == summary
    assert {file.name: file.read_bytes() for file in first.iterdir()} == {
        file.name: file.read_bytes() for file in second.iterdir()
    }
    manifest = json.loads((first / "manifest.json").read_bytes())
    assert manifest["status"] == "合成样本验收"
    for line in (first / "predictions.jsonl").read_bytes().splitlines():
        row = json.loads(line)
        assert row["status"] == "实验未验证"
        assert row["model_name"] == manifest["model_name"]
        assert row["model_version"] == manifest["model_version"]
        assert row["bet_allowed"] is False
    assert selections == [manifest["selection_sha256"]] * 2
    assert summary["n"] > 0 and summary["gates"]["leakage"]["checked"] == summary["n"]
    assert summary["gates"]["leakage"]["identical"] is True
    assert summary["gates"]["leakage"]["used_after_cutoff"] == 0
    assert not summary["passed"]  # Only the actual formal corpus can fulfill the gate.
    assert sha256(training_db.read_bytes()).hexdigest() == source_hash
    assert "合成样本验收" in (first / "report.md").read_text()
    for line in (first / "SHA256SUMS").read_text().splitlines():
        digest, filename = line.split("  ")
        assert digest == sha256((first / filename).read_bytes()).hexdigest()

    stripped = tmp_path / "without-prices.db"
    shutil.copyfile(training_db, stripped)
    with closing(sqlite3.connect(stripped)) as connection, connection:
        connection.execute("DROP TABLE odds")
        connection.execute("DROP TABLE closing_odds")
    without = tmp_path / "without-odds"
    replay.run(stripped, without, **WINDOWS)
    for name in ("selection.json", "predictions.jsonl", "summary.json"):
        assert (first / name).read_bytes() == (without / name).read_bytes()


def test_official_replay_waits_for_t126(tmp_path, monkeypatch):
    monkeypatch.delattr(replay.availability, "restore_fd_counterpart_availability", raising=False)
    with pytest.raises(ValueError, match="T126"):
        replay.run(tmp_path / "seed.db", tmp_path / "held-out", as_of=WINDOWS["as_of"])
    assert not (tmp_path / "held-out").exists()
