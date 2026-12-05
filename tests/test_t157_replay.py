"""Run the T157 selection and holdout against one immutable offline fixture corpus."""

import json
import sys
from hashlib import sha256

import pytest

from test_train_output_t16 import training_db as training_db
from zucai.predict.goal_pricing import replay
from zucai.predict.goal_pricing import t157_replay as experiment
from zucai.predict.goal_pricing.history import HistoryCorpus

WINDOWS = dict(
    selection_start="2026-09-24T00:00Z",
    selection_end="2026-10-04T00:00Z",
    holdout_start="2026-10-05T00:00Z",
    as_of="2026-10-16T00:00Z",
    fixture=True,
)


def test_candidates_choose_simple_ties_and_fix_the_main_on_selection():
    trials = experiment.trials()
    assert len(trials) == len(set(trials)) == 48
    losses = dict.fromkeys(trials, 1.1)
    simple_a, simple_b = trials[0], trials[24]
    complex_a, complex_b = trials[23], trials[-1]
    losses.update({simple_a: 1.0004, simple_b: 1.0, complex_a: 1.0, complex_b: 0.9999})
    configs, primary = experiment.selection(losses)
    assert configs == {"t157-a": simple_a, "t157-b": simple_b}
    assert primary == "t157-a"
    losses[complex_b] = 0.9988
    configs, primary = experiment.selection(losses)
    assert configs["t157-b"] == complex_b
    assert primary == "t157-b"


def test_formal_windows_take_beijing_monday_in_full():
    start, choice_end, holdout, as_of, last_day = experiment._clock_limits(
        replay.SELECTION_START,
        replay.HOLDOUT_START,
        replay.HOLDOUT_START,
        "2026-12-01T00:00:00+08:00",
        fixture=False,
    )
    assert start.isoformat() == "2025-07-31T16:00:00+00:00"
    assert choice_end == holdout
    assert as_of.isoformat() == "2026-11-30T16:00:00+00:00"
    assert last_day.isoformat() == "2026-11-30"
    with pytest.raises(ValueError, match="北京周一"):
        experiment._clock_limits(
            replay.SELECTION_START,
            replay.HOLDOUT_START,
            replay.HOLDOUT_START,
            "2026-11-30T00:00:00+08:00",
            fixture=False,
        )


def test_holdout_gates_compare_market_only_as_reference():
    t148 = experiment.ABSENCE_VERSION
    markets = {
        pool: {
            "paired": {
                t148: {"interval": [-1, 0.003 if pool in ("ttg", "hafu") else -0.001], "n": 500},
                "blind": {"interval": [-1, -0.001], "n": 500},
                "market": {"interval": [9, 10], "n": 500},
            }
        }
        for pool in experiment.BUCKETS
    }
    audit = dict(
        checked=200,
        identical=True,
        outcome_identical=True,
        conditional_schedule_safe=True,
        used_after_cutoff=0,
    )
    assert experiment._gates(markets, audit, fixture=False)["passed"]
    markets["had"]["paired"][t148]["interval"][1] = 0
    failed = experiment._gates(markets, audit, fixture=False)
    assert not failed["passed"] and not failed["checks"][f"{t148}/had"]["passed"]
    assert not any("market" in key for key in failed["checks"])
    audit["outcome_identical"] = False
    assert not experiment._gates(markets, audit, fixture=False)["checks"]["leakage"]["passed"]


def test_cli_freezes_parameters_before_holdout_and_is_byte_reproducible(
    training_db, tmp_path, monkeypatch
):
    original = HistoryCorpus.matches
    frozen_hashes = []

    def verify_first_read(self, start, end, **kwargs):
        if experiment.utc(start) == experiment.utc(WINDOWS["holdout_start"]):
            (file,) = list(tmp_path.glob("goal-pricing-t157-*/complete/selection.json"))
            selection = file.read_bytes()
            digest = sha256(selection).hexdigest()
            assert file.with_suffix(".sha256").read_text() == f"{digest}  selection.json\n"
            document = json.loads(selection)
            assert len(document["trials"]) == 48
            assert experiment.utc(document["selection_end_utc"]) < experiment.utc(start)
            frozen_hashes.append(digest)
        return original(self, start, end, **kwargs)

    monkeypatch.setattr(HistoryCorpus, "matches", verify_first_read)
    source = sha256(training_db.read_bytes()).hexdigest()
    first, second = tmp_path / "first", tmp_path / "second"
    args = [
        str(v)
        for pair in WINDOWS.items()
        if pair[0] != "fixture"
        for v in (f"--{pair[0].replace('_', '-')}", pair[1])
    ]
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "replay",
            "--candidate",
            "t157",
            "--db",
            str(training_db),
            "--out",
            str(first),
            "--fixture",
            *args,
        ],
    )
    replay.main()
    summary = experiment.run(training_db, second, **WINDOWS)
    assert {p.name: p.read_bytes() for p in first.iterdir()} == {
        p.name: p.read_bytes() for p in second.iterdir()
    }
    assert sha256(training_db.read_bytes()).hexdigest() == source
    manifest = json.loads((first / "manifest.json").read_bytes())
    assert frozen_hashes == [manifest["selection_sha256"]] * 2
    assert manifest["status"] == "合成样本验收"
    assert summary["n"] > 0 and not summary["passed"]
    audit = summary["checks"]["leakage"]
    assert audit["checked"] == summary["n"]
    assert audit["identical"] and audit["outcome_identical"] and audit["conditional_schedule_safe"]
    assert audit["used_after_cutoff"] == 0
    first_row = json.loads((first / "predictions.jsonl").read_bytes().splitlines()[0])
    assert set(first_row["predictions"]) == {"t157-a", "t157-b", "t148-v1"}
    assert all(len(scores) == 4 for scores in first_row["stages"].values())
    assert len(summary["variants"]["t157-a"]["motivation"]) == 4
    for line in (first / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ")
        assert digest == sha256((first / name).read_bytes()).hexdigest()
