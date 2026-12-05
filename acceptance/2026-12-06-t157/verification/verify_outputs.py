"""Verify all T157 result hashes, four-market paired summaries, sample and Brier."""

import argparse
import hashlib
import json
import math
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

import numpy as np

from zucai.predict.base import utc
from zucai.predict.experiments.evaluate import fold_cutoff
from zucai.predict.goal_pricing.evaluation import BUCKETS, actual_buckets

VARIANTS = ("t157-a", "t157-b")
REFERENCES = ("t148-v1", "blind", "market")
MODELS = VARIANTS + REFERENCES


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked_files(directory):
    checksums = {}
    for line in (directory / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        sha, name = line.split("  ", 1)
        assert Path(name).name == name and name not in checksums, line
        assert digest(directory / name) == sha, name
        checksums[name] = sha
    assert set(checksums) == {p.name for p in directory.iterdir()} - {"SHA256SUMS"}
    return checksums


def checked_selection(directory, selection, summary, manifest):
    sha = digest(directory / "selection.json")
    assert (directory / "selection.sha256").read_text(
        encoding="utf-8"
    ) == f"{sha}  selection.json\n"
    assert manifest["selection_sha256"] == sha
    trials = selection["trials"]
    assert len(trials) == 48
    assert utc(selection["selection_end_utc"]) <= utc(manifest["holdout_start_utc"])
    losses = {}
    for variant in VARIANTS:
        group = [row for row in trials if row["config"]["variant"] == variant]
        assert len(group) == len({json.dumps(row["config"], sort_keys=True) for row in group}) == 24
        best = min(row["log_loss"] for row in group)
        # The emitted order is predeclared from simplest to broadest feature set.
        selected = next(row for row in group if row["log_loss"] - best < 0.0005)
        assert selection["selected"][variant] == selected["config"]
        losses[variant] = selected["log_loss"]
    a, b = VARIANTS
    expected = a if losses[a] - losses[b] < 0.0005 else b
    assert selection["primary"] == summary["main"] == expected
    return losses


def rows(directory, selection, manifest, summary):
    seen = set()
    audit = summary["checks"]["leakage"]
    sample = set(
        np.random.default_rng(157).choice(
            manifest["holdout_rows"], size=min(200, manifest["holdout_rows"]), replace=False
        )
    )
    sampled = []
    start, end = map(utc, (manifest["holdout_start_utc"], manifest["as_of_utc"]))
    with (directory / "predictions.jsonl").open(encoding="utf-8") as stream:
        for index, line in enumerate(stream):
            row = json.loads(line)
            key = row["match_id"]
            assert key not in seen, key
            seen.add(key)
            if index in sample:
                sampled.append(key)
            kickoff, cutoff = map(utc, (row["kickoff_utc"], row["cutoff_utc"]))
            assert start <= kickoff < end and cutoff == fold_cutoff(kickoff, "weekly"), key
            assert row["bet_allowed"] is False and row["status"] == "实验未验证", key
            assert set(row["predictions"]) == {*VARIANTS, "t148-v1"}
            for variant, stages in row["stages"].items():
                assert set(stages) == set("0123")
                operative = selection["selected"][variant]["motivation"]
                assert stages[str(operative)] == row["predictions"][variant]["probabilities"]
            probabilities = {
                **{name: item["probabilities"] for name, item in row["predictions"].items()},
                **row["comparisons"],
            }
            for pools in probabilities.values():
                for pool, p in (pools or {}).items():
                    if p is None:
                        continue
                    assert set(p) == set(BUCKETS[pool]), (key, pool)
                    assert all(math.isfinite(value) and 0 <= value <= 1 for value in p.values()), (
                        key
                    )
                    assert math.isclose(math.fsum(p.values()), 1, abs_tol=1e-8), key
            day = kickoff.date()
            week = day - timedelta(days=day.weekday())
            yield week, actual_buckets(row), row["actual"], probabilities
    assert len(seen) == manifest["holdout_rows"]
    assert sampled == audit["sample"] and len(sampled) == audit["checked"]


def mean(values):
    return math.fsum(values) / len(values) if values else None


def intervals(blocks):
    if len(blocks) < 2:
        return None
    sizes = np.asarray([len(blocks[week]) for week in sorted(blocks)])
    sums = np.asarray([math.fsum(blocks[week]) for week in sorted(blocks)])
    selected = np.random.default_rng(3301).integers(len(sizes), size=(2000, len(sizes)))
    values = sums[selected].sum(axis=1) / sizes[selected].sum(axis=1)
    return np.quantile(values, (0.025, 0.975)).tolist()


def close(observed, claimed):
    if observed is None:
        assert claimed is None
    else:
        assert claimed is not None and math.isclose(observed, claimed, rel_tol=1e-10, abs_tol=1e-12)


def compare(observations, summary, pool):
    losses = defaultdict(dict)
    missing_actual = defaultdict(int)
    eligible = 0
    for index, (week, actual, raw, probabilities) in enumerate(observations):
        if pool not in actual:
            missing = "missing_90_minute_result"
            if pool == "hafu" and "had" in actual:
                missing = (
                    "missing_half_time_result"
                    if None in (raw["ht_home_goals"], raw["ht_away_goals"])
                    else "invalid_half_time_result"
                )
            missing_actual[missing] += 1
            continue
        eligible += 1
        outcome = actual[pool]
        for model, scores in probabilities.items():
            p = scores.get(pool) if scores else None
            if p is None:
                continue
            pick = max(BUCKETS[pool], key=p.__getitem__)
            brier = math.fsum((p[label] - int(label == outcome)) ** 2 for label in BUCKETS[pool])
            losses[model][index] = (week, -math.log(max(1e-15, p[outcome])), pick == outcome, brier)
    metrics = {}
    for name in MODELS:
        samples = losses[name].values()
        metrics[name] = {
            "n": len(samples),
            "missing_probability": eligible - len(samples),
            "log_loss": mean([row[1] for row in samples]),
            "top1_hit_rate": mean([row[2] for row in samples]),
        }
        if pool == "had":
            metrics[name]["brier_three_class_sum"] = mean([row[3] for row in samples])
    pairs = {}
    for candidate in VARIANTS:
        pairs[candidate] = {}
        reported = summary["variants"][candidate]["markets"][pool]["paired"]
        for reference in REFERENCES:
            left, right = losses[candidate], losses[reference]
            keys = sorted(left.keys() & right.keys())
            by_week = defaultdict(list)
            for key in keys:
                by_week[left[key][0]].append(left[key][1] - right[key][1])
            interval = intervals(by_week)
            delta = mean([left[key][1] - right[key][1] for key in keys])
            reported_pair = reported[reference]
            assert len(keys) == reported_pair["n"] and len(by_week) == reported_pair["blocks"]
            close(delta, reported_pair["difference"])
            if interval is None:
                assert reported_pair["interval"] is None
            else:
                for actual, wanted in zip(interval, reported_pair["interval"], strict=True):
                    close(actual, wanted)
            result = {
                "paired_n": len(keys),
                "candidate_missing_only": len(right.keys() - left.keys()),
                "reference_missing_only": len(left.keys() - right.keys()),
                "both_missing_probability": eligible - len(left.keys() | right.keys()),
                "log_loss_delta": delta,
                "interval": interval,
            }
            if pool == "had":
                result["paired_brier_three_class_sum_delta"] = mean(
                    [left[k][3] - right[k][3] for k in keys]
                )
            pairs[candidate][reference] = result
    return {
        "eligible": eligible,
        "missing_actual": missing_actual,
        "metrics": metrics,
        "pairs": pairs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    archive = args.archive
    checksums = checked_files(archive)
    selection = json.loads((archive / "selection.json").read_bytes())
    manifest = json.loads((archive / "manifest.json").read_bytes())
    summary = json.loads((archive / "summary.json").read_bytes())
    selected_loss = checked_selection(archive, selection, summary, manifest)
    observations = list(rows(archive, selection, manifest, summary))
    result = {
        "fixture": manifest["fixture"],
        "source_files": checksums,
        "row_count": len(observations),
        "selection_crs_losses": selected_loss,
        "per_market": {pool: compare(observations, summary, pool) for pool in BUCKETS},
    }
    with args.out.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
