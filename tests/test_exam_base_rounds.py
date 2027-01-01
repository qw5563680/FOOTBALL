"""The base rounds prepare a week once and fit its candidates side by side."""

import sys
import time
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_injuries_storage import injury_database as injury_database
from test_t212_cache_order import BASELINE, TRIALS, _folds, _worker
from test_t212_cache_order import archive as archive
from test_t245_full_replay import inputs as inputs
from zucai.predict.goal_pricing import t164_context, t164_replay, t245_restore
from zucai.predict.goal_pricing.model import LevelParameters

ROUNDS = (
    [
        replace(LevelParameters(), half_life_days=days)
        for days in (90, 180, 270, 365, 540, 730, 1095, 1460)
    ],
    [replace(LevelParameters(), mix=mix) for mix in (0, 0.25, 0.5)],
)


def _scores(replay, weeks, rounds=ROUNDS):
    return [replay.score_base(weeks, candidates) for candidates in rounds]


def test_a_later_round_prepares_no_week_again(archive, monkeypatch):
    expected = []
    for candidates in ROUNDS:
        fresh = _worker(archive)
        expected += _scores(fresh, _folds(fresh), [candidates])

    prepared, prepare = [], t164_replay.prepare
    monkeypatch.setattr(
        t164_replay,
        "prepare",
        lambda rows, cutoff, **options: prepared.append(cutoff) or prepare(rows, cutoff, **options),
    )
    replay = _worker(archive)
    weeks = _folds(replay)
    assert _scores(replay, weeks) == expected
    assert prepared == [cutoff for cutoff, _ in weeks]
    # Other matches on the same cut-off are other targets. An older cut-off has other rows.
    cutoff, batch = weeks[0]
    others = [(cutoff, batch[:1]), (cutoff - timedelta(days=7), batch)]
    for week in others:
        replay.score_base([week], ROUNDS[0])
    assert prepared[len(weeks) :] == [at for at, _ in others]


@pytest.mark.parametrize("processes", [2, 8])
def test_children_score_like_the_parent(archive, processes, monkeypatch):
    alone, spread = _worker(archive), _worker(archive)
    spread.fit_processes = processes
    started, pool = [], t164_replay.ProcessPoolExecutor
    monkeypatch.setattr(
        t164_replay,
        "ProcessPoolExecutor",
        lambda max_workers, **options: started.append(max_workers) or pool(max_workers, **options),
    )
    weeks = _folds(alone)
    assert _scores(spread, weeks) == _scores(alone, weeks)
    # Eight candidates, then the two that the first round has not scored yet.
    assert started == [min(processes, 4)] * len(weeks) + [2] * len(weeks)


def test_a_failed_fit_in_a_child_stops_the_round(archive, monkeypatch):
    replay = _worker(archive)
    replay.fit_processes = 2

    def broken(inputs, cutoff, parameters):
        raise ValueError(f"no fit for {parameters.half_life_days}")

    monkeypatch.setattr(t164_replay, "fit_pair", broken)
    with pytest.raises(ValueError, match="no fit for 90"):
        replay.score_base(_folds(replay), ROUNDS[0])


def test_the_candidate_rounds_start_without_the_base_arrays(archive):
    replay = _worker(archive)
    weeks = _folds(replay)
    replay.score_base(weeks, [BASELINE])
    assert len(replay.base_inputs) == len(weeks)
    replay.score_candidates(weeks, BASELINE, TRIALS)
    assert not replay.base_inputs


def test_a_week_worker_also_releases_its_own_arrays(archive, monkeypatch):
    replay = _worker(archive)
    monkeypatch.setattr(t164_replay, "_PROCESS_REPLAY", replay)
    week = _folds(replay)[0]
    t164_replay._fold_job("_base_week", ([BASELINE],), week)
    assert replay.base_inputs
    t164_replay._fold_job("_candidate_week", (BASELINE, TRIALS[:1]), week)
    assert not replay.base_inputs


def test_a_later_candidate_round_fits_no_base_again(archive, monkeypatch):
    alone = _worker(archive)
    weeks = _folds(alone)
    other = replace(LevelParameters(), mix=0.25)
    jobs = [(BASELINE, TRIALS[:1]), (BASELINE, TRIALS[1:]), (other, TRIALS[:1])]
    expected = []
    for parameters, trials in jobs:
        alone.base_fits.clear()
        alone.candidate_losses.clear()
        expected.append(alone.score_candidates(weeks, parameters, trials))

    fitted, fit_pair = [], t164_context.fit_pair
    monkeypatch.setattr(
        t164_context,
        "fit_pair",
        lambda rows, cutoff, parameters, **options: (
            fitted.append((cutoff, parameters)) or fit_pair(rows, cutoff, parameters, **options)
        ),
    )
    replay = _worker(archive)
    assert [replay.score_candidates(weeks, *job) for job in jobs] == expected
    assert fitted == [(cutoff, used) for used in (BASELINE, other) for cutoff, _ in weeks]


@pytest.mark.parametrize("options,processes", [({}, 4), (dict(workers=2), 1)])
def test_a_replay_spreads_its_weeks_or_its_fits(inputs, monkeypatch, options, processes):
    def stop(replay):
        raise TimeoutError(replay.fit_processes)

    monkeypatch.setattr(t164_replay.Replay, "prepare_technical", stop)
    with pytest.raises(TimeoutError, match=f"^{processes}$"):
        inputs("unused", **options)


@pytest.mark.parametrize("cancel", [False, True])
def test_a_stopped_leg_leaves_no_child_behind(tmp_path, monkeypatch, cancel):
    note = tmp_path / "child"
    program = (
        "import os, subprocess, sys, time\n"
        "assert os.getsid(0) == os.getpid()\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"print(child.pid, file=open({str(note)!r}, 'w'), flush=True)\n"
        "time.sleep(60)\n"
    )

    def clock():
        if not note.exists() or not note.read_text():
            return 0
        if cancel:
            raise KeyboardInterrupt
        return 1

    monkeypatch.setattr(t245_restore, "time", SimpleNamespace(time=clock))
    command = [sys.executable, "-c", program]
    if cancel:
        with pytest.raises(KeyboardInterrupt):
            t245_restore._monitor(command, 1, {})
    else:
        assert not t245_restore._monitor(command, 1, {})
    child = Path(f"/proc/{note.read_text().strip()}/stat")
    for _ in range(200):
        try:
            if child.read_text().rsplit(")", 1)[1].split()[0] == "Z":
                return
        except FileNotFoundError:
            return
        time.sleep(0.05)
    raise AssertionError("The child of a stopped leg is still running")
