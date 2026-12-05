"""Checkpoint the unchanged T157 selection and holdout protocol by ordered weekly fold."""

import argparse
import fcntl
import hashlib
import json
import logging
import multiprocessing
import os
import subprocess
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from math import fsum
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace

import numpy as np
import zstandard

from zucai.predict.goal_pricing import t157_replay as replay

LOCKED_HEAD = "295253e7e6c4787a28310b627ee16c7a95f62ade"
LOCKED_DB = "4923b3e9ccff833d6edd1b5a39f54afd4e86cacbbc96caa12f326f3fa925d25a"
LOCKED_SELECTION = "867e9503ac019029ebee67b8334bed313dab1747e054f06e62d124bace094f33"
LOG = logging.getLogger("t157.checkpoints")
_STANDALONE_HOLDOUT = replay.Replay.holdout
_DIGEST = replay._digest
_STATE = None


def _hash_bytes(content):
    return hashlib.sha256(content).hexdigest()


def _write_atomic(path, action):
    with NamedTemporaryFile(dir=path.parent, mode="wb", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            action(stream)
            stream.flush()
            os.fsync(stream.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def _write_json(path, content):
    _write_atomic(path, lambda stream: stream.write(replay._json(content)))


def _read(path):
    return json.loads(path.read_bytes())


def _cutoff_identity(index, cutoff, batch):
    matches = [row["match_id"] for row in batch]
    return dict(
        index=index,
        cutoff=cutoff.isoformat(),
        size=len(matches),
        ids=_hash_bytes(replay._json(matches)),
    )


def _counter(worker):
    return worker.used_after_cutoff + worker.baseline.used_after_cutoff


def _exposure(worker, before, earned):
    # The serial runner fits the baseline's monthly calibration once per month.
    # Resolve its clock counts once when reducing independently cached processes.
    delta = _counter(worker) - before
    months = worker.baseline.earned.keys() - earned
    monthly = {
        month.isoformat(): replay.future_rows_used(
            worker.corpus.view(month, with_schedule=False), month
        )
        if delta
        else 0
        for month in months
    }
    return {"direct": delta - sum(monthly.values()), "monthly": monthly}


def _exposure_count(exposure, seen_months):
    monthly = exposure["monthly"]
    total = exposure["direct"] + sum(
        value for key, value in monthly.items() if key not in seen_months
    )
    seen_months.update(monthly)
    return total


def _ordered_groups(folds, workers):
    indices = range(len(folds))
    # Contiguous weeks maximize exact within-shard feature cache reuse.
    return [
        indices[i * len(indices) // workers : (i + 1) * len(indices) // workers]
        for i in range(workers)
        if i * len(indices) // workers < (i + 1) * len(indices) // workers
    ]


def _execute(state, workers, group_handler):
    global _STATE
    _STATE = state
    groups = _ordered_groups(state["folds"], workers)
    try:
        with ProcessPoolExecutor(
            max_workers=len(groups), mp_context=multiprocessing.get_context("fork")
        ) as pool:
            list(pool.map(group_handler, groups))
    finally:
        _STATE = None


def _segment(index):
    state = _STATE
    cutoff, batch = state["folds"][index]
    identity = _cutoff_identity(index, cutoff, batch)
    binding = dict(binding=state["binding"], **identity)
    record = state["directory"] / f"{index:03}.json"
    return state, cutoff, batch, record, binding


def _checked_record(record, binding):
    content = _read(record)
    if any(content.get(key) != value for key, value in binding.items()):
        raise ValueError(f"Checkpoint provenance disagrees: {record}")
    return content


def _selection_group(indices):
    configs = replay.trials()
    for index in indices:
        state, cutoff, batch, record, binding = _segment(index)
        if record.exists():
            _checked_record(record, binding)
            continue
        replay_worker = state["worker"]
        before = _counter(replay_worker)
        earned = set(replay_worker.baseline.earned)
        fold, _, targets = replay_worker.prepare(cutoff, batch)
        fold.prepare_motivation(len(replay.STAGES) - 1)
        actuals = [replay.actual_buckets(row)["crs"] for row in batch]
        losses = []
        for trial in configs:
            probs = fold.score_probabilities(trial, targets)
            losses.append(
                fsum(replay._measure(p, "crs", a)[0] for p, a in zip(probs, actuals, strict=True))
            )
        exposure = _exposure(replay_worker, before, earned)
        _write_json(record, dict(**binding, losses=losses, exposure=exposure))
        LOG.info("选参周 %d/%d 已持久化，%d 场", index + 1, len(state["folds"]), len(batch))


def _selection(worker, folds, *, checkpoint, workers, binding):
    started = perf_counter()
    if not folds:
        raise ValueError("T157 选参窗没有可用的已知赛果")
    root = checkpoint / "selection"
    root.mkdir(exist_ok=True)
    resumed = len(list(root.glob("*.json")))
    state = dict(worker=worker, folds=folds, directory=root, binding=binding)
    _execute(state, workers, _selection_group)
    configs = replay.trials()
    totals = dict.fromkeys(configs, 0.0)
    count = 0
    seen_months = set()
    for i, (cutoff, batch) in enumerate(folds):
        keys = dict(binding=binding, **_cutoff_identity(i, cutoff, batch))
        record = _checked_record(root / f"{i:03}.json", keys)
        # Preserve the original summation order and division with each raw weekly subtotal.
        for trial, total in zip(configs, record["losses"], strict=True):
            totals[trial] += total
        count += len(batch)
        worker.used_after_cutoff += _exposure_count(record["exposure"], seen_months)
    worker._earned_checkpoint_months = seen_months
    elapsed = perf_counter() - started
    LOG.info("选参 %d 周、%d 场 %.2f 秒，读取 %d 个已有周进度", len(folds), count, elapsed, resumed)
    _write_json(checkpoint / "selection-time.json", {"seconds": elapsed, "existing_folds": resumed})
    return {trial: loss / count for trial, loss in totals.items()}


class _FrozenComparisons:
    def __init__(self, markets, blind):
        self._markets = markets
        self._blind = blind

    def markets(self, _fixtures):
        return self._markets

    def blind(self, cutoff):
        return self._blind[cutoff]


class _WeeklySample:
    def __init__(self, size, positions):
        self.size = size
        self.positions = positions

    def default_rng(self, seed):
        if seed != 157:
            raise ValueError("Unexpected locked holdout seed")
        return self

    def choice(self, population, *, size, replace):
        if population != self.size or size != min(replay.AUDIT_SIZE, population) or replace:
            raise ValueError("Unexpected locked holdout sampling shape")
        return self.positions


def _copy_compressed(source, destination):
    with source.open("rb") as raw:
        zstandard.ZstdCompressor(level=3).copy_stream(raw, destination)


def _holdout_group(indices):
    for index in indices:
        state, cutoff, batch, record, binding = _segment(index)
        compressed = record.with_suffix(".jsonl.zst")
        if record.exists():
            receipt = _checked_record(record, binding)
            if _DIGEST(compressed) != receipt["compressed_sha256"]:
                raise ValueError(f"Checkpoint prediction hash disagrees: {compressed}")
            continue
        worker = state["worker"]
        before = _counter(worker)
        earned = set(worker.baseline.earned)
        with TemporaryDirectory(prefix="t157-week.tmp.") as tmp:
            raw = Path(tmp) / "predictions.jsonl"
            old_np = replay.np
            replay.np = SimpleNamespace(random=_WeeklySample(len(batch), state["sample"][index]))
            try:
                audit = _STANDALONE_HOLDOUT(
                    worker,
                    [(cutoff, batch)],
                    state["configs"],
                    raw,
                    state["comparisons"],
                )
            finally:
                replay.np = old_np
            exposure = _exposure(worker, before, earned)
            _write_atomic(compressed, partial(_copy_compressed, raw))
            _write_json(
                record,
                dict(
                    **binding,
                    compressed_sha256=_DIGEST(compressed),
                    raw_sha256=_DIGEST(raw),
                    audit=audit,
                    exposure=exposure,
                ),
            )
        LOG.info("留出周 %d/%d 已持久化，%d 场", index + 1, len(state["folds"]), len(batch))


def _holdout(worker, folds, configs, output, comparisons, *, checkpoint, workers, binding):
    started = perf_counter()
    selection = _read(checkpoint / "selection-frozen.json")
    root = checkpoint / "holdout"
    root.mkdir(exist_ok=True)
    resumed = len(list(root.glob("*.json")))
    fixtures = [row for _, batch in folds for row in batch]
    n = len(fixtures)
    selected = set(
        np.random.default_rng(157).choice(n, size=min(replay.AUDIT_SIZE, n), replace=False)
    )
    offset = 0
    samples = []
    for _, batch in folds:
        samples.append([i for i in range(len(batch)) if i + offset in selected])
        offset += len(batch)
    binding = _hash_bytes(replay._json(dict(run=binding, selection=selection["sha256"])))
    frozen_comparisons = _FrozenComparisons(
        comparisons.markets(fixtures),
        {cutoff: comparisons.blind(cutoff) for cutoff, _ in folds},
    )
    state = dict(
        worker=worker,
        folds=folds,
        directory=root,
        binding=binding,
        configs=configs,
        sample=samples,
        comparisons=frozen_comparisons,
    )
    _execute(state, workers, _holdout_group)
    audit = dict(
        sample=[],
        truncation_mismatches=[],
        outcome_mismatches=[],
        used_after_cutoff=_counter(worker),
    )
    seen_months = getattr(worker, "_earned_checkpoint_months", set()).copy()
    with output.open("xb") as stream:
        for i, (cutoff, batch) in enumerate(folds):
            record = root / f"{i:03}.json"
            keys = dict(binding=binding, **_cutoff_identity(i, cutoff, batch))
            receipt = _checked_record(record, keys)
            compressed = record.with_suffix(".jsonl.zst")
            if _DIGEST(compressed) != receipt["compressed_sha256"]:
                raise ValueError(f"Checkpoint prediction hash disagrees: {compressed}")
            checksum = hashlib.sha256()
            with zstandard.open(compressed, "rb") as raw:
                while chunk := raw.read(1 << 20):
                    checksum.update(chunk)
                    stream.write(chunk)
            if checksum.hexdigest() != receipt["raw_sha256"]:
                raise ValueError(f"Decoded checkpoint hash disagrees: {compressed}")
            week = receipt["audit"]
            if week["sample"] != [batch[pos]["match_id"] for pos in samples[i]]:
                raise ValueError(f"Holdout audit sample changed: {cutoff}")
            for key in ("sample", "truncation_mismatches", "outcome_mismatches"):
                audit[key].extend(week[key])
            audit["used_after_cutoff"] += _exposure_count(receipt["exposure"], seen_months)
    audit.update(
        checked=len(audit["sample"]),
        identical=not audit["truncation_mismatches"],
        outcome_identical=not audit["outcome_mismatches"],
    )
    elapsed = perf_counter() - started
    LOG.info("留出 %d 周、%d 场 %.2f 秒，读取 %d 个已有周进度", len(folds), n, elapsed, resumed)
    _write_json(checkpoint / "holdout-time.json", {"seconds": elapsed, "existing_folds": resumed})
    return audit


def _bind_selection(path, *, checkpoint, expected):
    sha = _DIGEST(path)
    if Path(path).name == "selection.json":
        if expected is not None and sha != expected:
            raise ValueError(f"Frozen selection differs: expected {expected}, observed {sha}")
        proof = checkpoint / "selection-frozen.json"
        receipt = dict(sha256=sha, selection=_read(path))
        if proof.exists():
            if _read(proof) != receipt:
                raise ValueError("Frozen selection changed between runs")
        else:
            _write_json(proof, receipt)
        frozen_file = checkpoint / "selection.json"
        if frozen_file.exists():
            if _DIGEST(frozen_file) != sha:
                raise ValueError("Stored selection bytes disagree")
        else:
            _write_atomic(frozen_file, lambda stream: stream.write(path.read_bytes()))
    return sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=(1, 2, 3, 4), default=3)
    parser.add_argument("--holdout-workers", type=int, choices=(1, 2, 3, 4))
    parser.add_argument("--as-of", default="2026-12-01T00:00:00+08:00")
    parser.add_argument("--selection-start", default=replay.SELECTION_START)
    parser.add_argument("--selection-end", default=replay.HOLDOUT_START)
    parser.add_argument("--holdout-start", default=replay.HOLDOUT_START)
    parser.add_argument("--fixture", action="store_true")
    parser.add_argument("--expect-selection")
    options = vars(parser.parse_args())
    checkpoint = options.pop("checkpoint").resolve()
    workers = options.pop("workers")
    holdout_workers = options.pop("holdout_workers") or workers
    database, out = options.pop("db").resolve(strict=True), options.pop("out").resolve()
    expected = options.pop("expect_selection")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    source = Path(replay.__file__).resolve().parents[4]
    git = partial(subprocess.check_output, cwd=source, text=True)
    head = git(["git", "rev-parse", "HEAD"]).strip()
    inputs = replay._snapshot_inputs(database)
    if not options["fixture"]:
        expected = LOCKED_SELECTION
        if head != LOCKED_HEAD or git(["git", "status", "--porcelain", "--untracked-files=no"]):
            raise ValueError(
                "The real replay requires its lock SHA and a clean tracked source tree"
            )
        if inputs["database_sha256"] != LOCKED_DB:
            raise ValueError("The real replay requires the original immutable database SHA")
        if replay.utc(options["as_of"]) != replay.utc("2026-12-01T00:00:00+08:00"):
            raise ValueError("The real replay requires its recorded end time")
    checkpoint.mkdir(parents=True, exist_ok=True)
    with (checkpoint / "runner.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        identity = dict(
            code_sha=head,
            harness_sha256=_DIGEST(Path(__file__)),
            inputs=inputs,
            dates=options,
            expected_selection=expected,
        )
        provenance = checkpoint / "binding.json"
        if provenance.exists():
            if _read(provenance) != identity:
                raise ValueError("Checkpoint code, database, protocol, or selection differs")
        else:
            _write_json(provenance, identity)
        binding = _DIGEST(provenance)
        kwargs = dict(checkpoint=checkpoint, workers=workers, binding=binding)
        replay._digest = partial(_bind_selection, checkpoint=checkpoint, expected=expected)
        replay.Replay.losses = lambda self, folds: _selection(self, folds, **kwargs)
        holdout_kwargs = {**kwargs, "workers": holdout_workers}
        replay.Replay.holdout = lambda self, folds, configs, output, comparisons: _holdout(
            self, folds, configs, output, comparisons, **holdout_kwargs
        )
        replay.run(database, out, **options)


if __name__ == "__main__":
    main()
