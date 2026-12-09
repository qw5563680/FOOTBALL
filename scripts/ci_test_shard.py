"""Print one deterministic CI shard, one pytest-collected file per line."""

import argparse
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMINGS = Path(__file__).with_name("ci_test_timings.json")


def collected_files(root):
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-o", "addopts=", "tests"],
        cwd=root,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    if result.returncode:
        raise ValueError(f"pytest collection failed ({result.returncode}):\n{result.stdout}")
    files = {
        path
        for line in result.stdout.splitlines()
        if line.startswith("tests/") and (path := line.partition("::")[0]).endswith(".py")
    }
    if not files:
        raise ValueError("pytest collected no test files")
    return files


def validate_partition(files, shards):
    counts = Counter(path for shard in shards for path in shard)
    missing = sorted(set(files) - counts.keys())
    extra = sorted(counts.keys() - set(files))
    repeated = sorted(path for path, count in counts.items() if count > 1)
    if missing or extra or repeated:
        raise ValueError(
            f"invalid test partition: missing={missing}, extra={extra}, repeated={repeated}"
        )


def partition(root, files, total, milliseconds):
    """Assign the slowest file first to the lightest shard, breaking ties consistently."""
    if not 1 <= total <= len(files):
        raise ValueError("shard count must be between 1 and the number of test files")
    loads = [0] * total
    shards = [[] for _ in range(total)]
    weights = {}
    for path in files:
        # New files use the measured median of about 100 ms per KiB.
        weights[path] = milliseconds.get(path) or max(1, (root / path).stat().st_size * 100 // 1024)
    for path in sorted(weights, key=lambda name: (-weights[name], name)):
        index = min(range(total), key=loads.__getitem__)
        shards[index].append(path)
        loads[index] += weights[path]
    for shard in shards:
        shard.sort()
    validate_partition(files, shards)
    return shards


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--total", type=int, required=True)
    parser.add_argument("--index", type=int, required=True, help="1-based shard number")
    args = parser.parse_args()
    if not 1 <= args.index <= args.total:
        parser.error("--index must be between 1 and --total")
    try:
        timings = json.loads(TIMINGS.read_bytes())["milliseconds"]
        shards = partition(ROOT, collected_files(ROOT), args.total, timings)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print("\n".join(shards[args.index - 1]))


if __name__ == "__main__":
    main()
