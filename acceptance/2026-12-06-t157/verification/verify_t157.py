"""Independently cross-check a frozen T157 result directory, without reading provider data."""

import argparse
import gzip
import hashlib
import json
import math
from collections import defaultdict
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

T157 = ("t157-a", "t157-b")
BASE = "t148-v1"
REFS = (BASE, "blind", "market")
W = [(h, a) for h in range(1, 6) for a in range(min(h, 3))]
SCORES = tuple(f"{h}:{a}" for h, a in W + [(a, h) for h, a in W] + [(g, g) for g in range(4)])
OTHER = {"h": "胜其他", "d": "平其他", "a": "负其他"}
OUTCOMES = {
    "had": tuple("hda"),
    "crs": SCORES + tuple(OTHER.values()),
    "ttg": (*(str(n) for n in range(7)), "7+"),
    "hafu": tuple(a + b for a in "hda" for b in "hda"),
}
BOOT = dict(unit="utc_week", replicates=2_000, seed=3301)
SELECTION_SHA = "867e9503ac019029ebee67b8334bed313dab1747e054f06e62d124bace094f33"
DATABASE_SHA = "4923b3e9ccff833d6edd1b5a39f54afd4e86cacbbc96caa12f326f3fa925d25a"
EARLIEST = "2025-08-01T00:00:00+08:00"
BOUNDARY = "2026-07-01T00:00:00+08:00"
END = "2026-12-01T00:00:00+08:00"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_json(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def check(actual, expected, path):
    if isinstance(expected, float):
        require(
            isinstance(actual, (int, float))
            and not isinstance(actual, bool)
            and math.isclose(actual, expected, rel_tol=1e-10, abs_tol=1e-11),
            f"{path}: {actual!r} != {expected!r}",
        )
    elif isinstance(expected, dict):
        require(
            isinstance(actual, dict) and actual.keys() == expected.keys(), f"{path}: wrong keys"
        )
        for key in expected:
            check(actual[key], expected[key], f"{path}/{key}")
    elif isinstance(expected, list):
        require(isinstance(actual, list) and len(actual) == len(expected), f"{path}: wrong size")
        for i, (left, right) in enumerate(zip(actual, expected, strict=True)):
            check(left, right, f"{path}/{i}")
    else:
        require(
            type(actual) is type(expected) and actual == expected,
            f"{path}: {actual!r} != {expected!r}",
        )


def utc(text):
    value = datetime.fromisoformat(text)
    require(value.tzinfo is not None, f"Schedule timestamp lacks an offset: {text}")
    return value.astimezone(UTC)


def win(home, away):
    return "h" if home > away else "a" if home < away else "d"


def score_bin(h, a):
    label = f"{h}:{a}"
    return label if label in SCORES else OTHER[win(h, a)]


def outcomes(row):
    actual = row["actual"]
    h, a = actual["home_goals"], actual["away_goals"]
    require(all(type(n) is int and n >= 0 for n in (h, a)), f"Invalid score: {row['match_id']}")
    result = win(h, a)
    answer = {"had": result, "crs": score_bin(h, a), "ttg": str(h + a) if h + a < 7 else "7+"}
    ph, pa = actual["ht_home_goals"], actual["ht_away_goals"]
    if all(
        type(n) in (int, float) and math.isfinite(n) and int(n) == n and n >= 0 for n in (ph, pa)
    ):
        if ph <= h and pa <= a:
            answer["hafu"] = win(ph, pa) + result
    return answer


def score(probs, pool, actual):
    labels = OUTCOMES[pool]
    require(
        set(probs) == set(labels)
        and all(
            type(p) in (float, int) and math.isfinite(p) and 0 <= p <= 1 for p in probs.values()
        )
        and math.isclose(math.fsum(probs.values()), 1.0, rel_tol=0, abs_tol=1e-8),
        f"Invalid probabilities for {pool}",
    )
    return -math.log(max(1e-15, probs[actual])), max(labels, key=probs.__getitem__) == actual


def verify_selection(document):
    cutoff = document["tolerance"]
    check(cutoff, 0.0005, "selection tolerance")
    check(document["scored_market"], "crs", "selection objective")
    trials = {}
    for trial in document["trials"]:
        cfg = trial["config"]
        key = cfg["variant"], cfg["shrinkage"], cfg["opponent_adjusted"], cfg["motivation"]
        loss = trial["log_loss"]
        require(
            key not in trials and math.isfinite(loss) and loss > 0, "Duplicate or invalid trial"
        )
        trials[key] = (loss, cfg)
    expected = {
        (v, n, adj, level)
        for v in T157
        for n in (3, 6, 10)
        for adj in (False, True)
        for level in range(4)
    }
    require(set(trials) == expected, "Candidate grid must include 48 predeclared configurations")
    result, losses = {}, {}
    for candidate in T157:
        low = min(value[0] for key, value in trials.items() if key[0] == candidate)
        best = min(
            (
                key
                for key, value in trials.items()
                if key[0] == candidate and value[0] - low < cutoff
            ),
            key=lambda key: (key[3], key[2], -key[1], trials[key][0]),
        )
        losses[candidate], result[candidate] = trials[best]
    main = T157[0] if losses[T157[0]] - losses[T157[1]] < cutoff else T157[1]
    check(document["selected"], result, "selected configurations")
    check(document["primary"], main, "primary selection")
    return main, losses


@contextmanager
def prediction_stream(directory):
    plain = directory / "predictions.jsonl"
    gzipped = directory / "predictions.jsonl.gz"
    compressed = directory / "predictions.jsonl.zst"
    if plain.is_file():
        with plain.open("rb") as fp:
            yield fp
    elif gzipped.is_file():
        with gzip.open(gzipped, "rb") as fp:
            yield fp
    else:
        import io

        import zstandard

        with compressed.open("rb") as fp, zstandard.ZstdDecompressor().stream_reader(fp) as reader:
            with io.BufferedReader(reader) as buffered:
                yield buffered


def check_matrix(prediction, path):
    matrix = np.asarray(prediction["score_matrix"], dtype=float)
    require(
        matrix.ndim == 2
        and matrix.shape[0] == matrix.shape[1] > 0
        and np.isfinite(matrix).all()
        and (matrix >= 0).all()
        and math.isclose(float(matrix.sum()), 1, rel_tol=0, abs_tol=1e-8),
        f"{path}: bad grid",
    )
    probabilities = {pool: dict.fromkeys(labels, 0.0) for pool, labels in OUTCOMES.items()}
    share = (prediction["half_share"] or {}).get("share")
    split = (
        (
            [math.comb(n, k) * share**k * (1 - share) ** (n - k) for k in range(n + 1)]
            for n in range(len(matrix))
        )
        if share is not None
        else None
    )
    means_h = float(matrix.sum(axis=1) @ np.arange(len(matrix)))
    means_a = float(matrix.sum(axis=0) @ np.arange(len(matrix)))
    check(prediction["expected_home_goals"], means_h, f"{path}/home mean")
    check(prediction["expected_away_goals"], means_a, f"{path}/away mean")
    if split is not None:
        split = list(split)
    else:
        probabilities["hafu"] = None
    for (h, a), p in np.ndenumerate(matrix):
        p, full = float(p), win(h, a)
        probabilities["had"][full] += p
        probabilities["crs"][score_bin(h, a)] += p
        probabilities["ttg"][str(h + a) if h + a < 7 else "7+"] += p
        if split is not None:
            for hp, weight_h in enumerate(split[h]):
                for ap, weight_a in enumerate(split[a]):
                    probabilities["hafu"][win(hp, ap) + full] += p * weight_h * weight_a
    check(prediction["probabilities"], probabilities, f"{path}/probability from grid")


def read_predictions(directory, manifest, selection, sample_indices):
    ordered, seen, metadata = [], set(), []
    sha = hashlib.sha256()
    lower, upper = utc(manifest["holdout_start_utc"]), utc(manifest["as_of_utc"])
    checked_grid = []
    with prediction_stream(directory) as stream:
        for index, line in enumerate(stream):
            sha.update(line)
            row = json.loads(line)
            key = row["match_id"]
            require(key not in seen, f"Repeated match {key}")
            seen.add(key)
            kickoff, cutoff = utc(row["kickoff_utc"]), utc(row["cutoff_utc"])
            require(
                lower <= kickoff < upper and cutoff < kickoff, f"Cutoff or kickoff invalid: {key}"
            )
            monday = (kickoff - timedelta(days=kickoff.weekday())).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            season = datetime(kickoff.year - (kickoff.month < 7), 7, 1, tzinfo=UTC)
            check(cutoff, max(monday, season) - timedelta(microseconds=1), f"{key}/T142 cutoff")
            check(row["model_versions"], [*T157, BASE], f"{key}/model versions")
            check(row["bet_allowed"], False, f"{key}/bet allowed")
            require(
                row["form_scope"] in ("league", "nonleague") and type(row["level_change"]) is bool,
                f"{key}/invalid grouping",
            )
            require(set(row["predictions"]) == {*T157, BASE}, f"{key}/invalid paired predictions")
            check(set(row["comparisons"]), {"blind", "market"}, f"{key}/comparisons")
            probabilities = dict(row["comparisons"])
            for model in (*T157, BASE):
                pred = row["predictions"][model]
                probabilities[model] = pred["probabilities"]
                if model in T157:
                    chosen = selection[model]["motivation"]
                    check(
                        pred["probabilities"],
                        row["stages"][model][str(chosen)],
                        f"{key}/{model}/frozen selected stage",
                    )
                    fit = pred["t157_fit"]
                    check(
                        fit["baseline_offset_coefficient"],
                        int(model == T157[1]),
                        f"{key}/{model}/baseline",
                    )
                    if "window_ratio_coefficients" in fit:
                        slopes = fit["window_ratio_coefficients"]
                        require(
                            len(slopes) == 8 and all(v >= 0 for v in slopes),
                            f"{key}/{model}/negative coefficient",
                        )
                        check(
                            fit["window_ratio_coefficient_sum"],
                            math.fsum(slopes),
                            f"{key}/{model}/window sum",
                        )
                        if model == T157[0] and row["form_scope"] == "league":
                            require(
                                0 <= fit["reference_full_coefficient"] <= math.fsum(slopes) + 1e-12,
                                f"{key}/{model}/reference constraint",
                            )
                if index in sample_indices:
                    check_matrix(pred, f"{key}/{model}")
            if index in sample_indices:
                checked_grid.append(key)
            for model, stages in row["stages"].items():
                require(model in T157 and set(stages) == set("0123"), f"{key}/invalid stages")
                probabilities.update({f"{model}/{stage}": value for stage, value in stages.items()})
            marks = {
                pool: {
                    name: score(p[pool], pool, actual)
                    for name, p in probabilities.items()
                    if p is not None and p.get(pool) is not None
                }
                for pool, actual in outcomes(row).items()
            }
            ordered.append(key)
            metadata.append(
                (monday.date(), row["league"], row["form_scope"], row["level_change"], marks)
            )
    return ordered, metadata, sha.hexdigest(), checked_grid


def mean_metrics(scores):
    n = len(scores)
    return {
        "n": n,
        "log_loss": math.fsum(value for value, _ in scores) / n if n else None,
        "top_accuracy": sum(hit for _, hit in scores) / n if n else None,
    }


def compare_obs(observations, left, right, intervals):
    blocks, p_left, p_right = defaultdict(list), [], []
    for week, models in observations:
        if left not in models or right not in models:
            continue
        blocks[week].append(models[left][0] - models[right][0])
        p_left.append(models[left])
        p_right.append(models[right])
    keys = sorted(blocks)
    sizes = np.array([len(blocks[k]) for k in keys])
    total = np.array([math.fsum(blocks[k]) for k in keys])
    interval = None
    if intervals and len(keys) >= 2:
        drawn = np.random.default_rng(3301).integers(len(keys), size=(2_000, len(keys)))
        sampled = total[drawn].sum(axis=1) / sizes[drawn].sum(axis=1)
        interval = np.quantile(sampled, (0.025, 0.975)).tolist()
    n = len(p_left)
    return dict(
        n=n,
        blocks=len(keys),
        difference=float(total.sum() / n) if n else None,
        interval=interval,
        left=mean_metrics(p_left),
        right=mean_metrics(p_right),
    )


def calc_markets(scored, selected, refs, intervals):
    output = {}
    for pool in OUTCOMES:
        obs = [(week, marks[pool]) for week, _, _, _, marks in scored if pool in marks]
        output[pool] = dict(
            eligible=len(obs),
            models={
                name: mean_metrics([v[name] for _, v in obs if name in v])
                for name in (selected, *refs)
            },
            paired={ref: compare_obs(obs, selected, ref, intervals) for ref in refs},
            missing_comparison={
                ref: sum(selected in v and ref not in v for _, v in obs) for ref in refs
            },
        )
    return output


def checksum_manifest(directory):
    expected = {}
    for line in (directory / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        sha, name = line.split("  ", 1)
        require(
            len(sha) == 64
            and all(c in "0123456789abcdef" for c in sha)
            and Path(name).name == name
            and name not in expected,
            "Unsafe checksum manifest",
        )
        expected[name] = sha
    require(
        set(expected)
        == {
            "manifest.json",
            "summary.json",
            "report.md",
            "selection.json",
            "selection.sha256",
            "predictions.jsonl",
        },
        "Incomplete T157 manifest",
    )
    for name, sha in expected.items():
        if name != "predictions.jsonl":
            check(digest(directory / name), sha, f"{name}/sha256")
    return expected


def validate(directory, *, fixture, database):
    expected = checksum_manifest(directory)
    manifest, summary, selection = (
        read_json(directory / name) for name in ("manifest.json", "summary.json", "selection.json")
    )
    check(manifest["fixture"], fixture, "fixture flag")
    check(manifest["bet_allowed"], False, "manifest BET gate")
    check(manifest["model_versions"], [*T157, BASE], "manifest versions")
    check(manifest["reference_model"], BASE, "reference model")
    check(summary["bootstrap"], BOOT, "bootstrap protocol")
    check(manifest["selection_sha256"], expected["selection.json"], "selection digest")
    check(
        (directory / "selection.sha256").read_text().split(),
        [expected["selection.json"], "selection.json"],
        "selection hash file",
    )
    n = manifest["holdout_rows"]
    if database is not None:
        check(digest(database), manifest["database_sha256"], "SQLite/sha256")
    if not fixture:
        check(utc(selection["selection_start_utc"]), utc(EARLIEST), "selection first day")
        check(utc(selection["selection_end_utc"]), utc(BOUNDARY), "selection exclusive end")
        check(utc(manifest["holdout_start_utc"]), utc(BOUNDARY), "holdout start")
        check(utc(manifest["as_of_utc"]), utc(END), "holdout exclusive end")
        check(manifest["database_sha256"], DATABASE_SHA, "fixed database digest")
        check(expected["selection.json"], SELECTION_SHA, "first selection freeze")
        check(selection["matches"], 13_565, "selection count")
        check(selection["folds"], 49, "selection folds")
        check(n, 6_396, "holdout count")
        check(manifest["last_beijing_day"], "2026-11-30", "last Beijing day")
    main, losses = verify_selection(selection)
    check(summary["main"], main, "summary primary")
    sample = set(np.random.default_rng(157).choice(n, size=min(200, n), replace=False))
    grid_sample = set(np.random.default_rng(360).choice(n, size=min(20, n), replace=False))
    keys, scored, raw_hash, grid_checks = read_predictions(
        directory, manifest, selection["selected"], grid_sample
    )
    check(raw_hash, expected["predictions.jsonl"], "predictions content hash")
    check(len(scored), n, "holdout physical rows")
    check(summary["n"], n, "holdout summary rows")
    leagues, scopes = defaultdict(list), defaultdict(list, league=[], nonleague=[], level_change=[])
    for item in scored:
        leagues[item[1]].append(item)
        scopes[item[2]].append(item)
        if item[3]:
            scopes["level_change"].append(item)
    check(
        summary["coverage"],
        {"scope": {name: len(rows) for name, rows in scopes.items()}, "leagues": len(leagues)},
        "summary coverage",
    )
    check(
        summary["eligible"],
        {p: sum(p in row[-1] for row in scored) for p in OUTCOMES},
        "eligible counts",
    )
    for name in T157:
        m = summary["variants"][name]
        check(m["markets"], calc_markets(scored, name, REFS, True), f"{name}/overall")
        for group, mapping in (("by_scope", scopes), ("by_league", leagues)):
            check(
                m[group],
                {
                    key: dict(n=len(rows), markets=calc_markets(rows, name, REFS, False))
                    for key, rows in mapping.items()
                },
                f"{name}/{group}",
            )
        check(
            m["motivation"],
            [
                calc_markets(
                    scored, f"{name}/{stage}", (f"{name}/{stage - 1}",) if stage else (BASE,), False
                )
                for stage in range(4)
            ],
            f"{name}/motivation",
        )
    secondary = next(name for name in T157 if name != main)
    check(
        summary["candidate_comparison"],
        calc_markets(scored, secondary, (main,), True),
        "candidate comparison",
    )
    checks = summary["checks"]
    gates = {}
    for ref in (BASE, "blind"):
        for pool in OUTCOMES:
            pair = summary["variants"][main]["markets"][pool]["paired"][ref]
            threshold = 0.003 if pool in ("ttg", "hafu") and ref == BASE else 0
            ci = pair["interval"]
            upper = ci[1] if ci else None
            passed = upper is not None and (upper <= threshold if threshold else upper < 0)
            gates[f"{ref}/{pool}"] = dict(
                passed=passed,
                threshold=threshold,
                strict=not threshold,
                n=pair["n"],
                interval_upper=upper,
            )
            check(checks[f"{ref}/{pool}"], gates[f"{ref}/{pool}"], f"gate {ref}/{pool}")
    audit = checks["leakage"]
    check(
        audit["sample"],
        [key for i, key in enumerate(keys) if i in sample],
        "200-match audit sample",
    )
    check(audit["checked"], len(sample), "audit count")
    for flag, values in (
        ("identical", "truncation_mismatches"),
        ("outcome_identical", "outcome_mismatches"),
    ):
        require(
            set(audit[values]).issubset(audit["sample"])
            and len(audit[values]) == len(set(audit[values])),
            f"Invalid match IDs in audit {values}",
        )
        check(audit[flag], not audit[values], f"audit {flag}")
    no_lookahead = (
        len(sample) >= 200
        and audit["identical"]
        and audit["outcome_identical"]
        and audit["conditional_schedule_safe"]
        and audit["used_after_cutoff"] == 0
    )
    check(audit["passed"], no_lookahead, "strict no-lookahead gate")
    final = not fixture and no_lookahead and all(g["passed"] for g in gates.values())
    check(summary["passed"], final, "final decision")
    return dict(
        evidence_validation="passed",
        matches=n,
        selection_loss=losses,
        main=main,
        selection_sha256=expected["selection.json"],
        predictions_sha256=raw_hash,
        grid_recomputations=grid_checks,
        audit=audit,
        gates=gates,
        thresholds_passed=final,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result_dir", type=Path)
    parser.add_argument("--database", type=Path, help="Optional immutable input file to hash")
    parser.add_argument(
        "--fixture", action="store_true", help="Verify an explicitly synthetic result"
    )
    args = parser.parse_args()
    print(
        json.dumps(
            validate(args.result_dir, fixture=args.fixture, database=args.database),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
