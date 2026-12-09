"""Check that CI dispatches each pytest-collected test file exactly once."""

import json
import runpy
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/ci_test_shard.py"
SHARD = runpy.run_path(str(SCRIPT))


def test_six_shards_partition_the_real_pytest_collection():
    files = SHARD["collected_files"](ROOT)
    timings = json.loads(SHARD["TIMINGS"].read_bytes())["milliseconds"]
    plan = SHARD["partition"](ROOT, sorted(files), 6, timings)
    assert all(plan)
    assert Counter(path for shard in plan for path in shard) == Counter(files)
    assert plan == SHARD["partition"](ROOT, sorted(files, reverse=True), 6, timings)


@pytest.mark.parametrize(
    ("second_shard", "reason"),
    [
        ([], "missing=\\['tests/test_second.py'"),
        (["tests/test_first.py", "tests/test_second.py"], "repeated=\\['tests/test_first.py'"),
        (
            ["tests/test_second.py", "tests/test_does_not_exist.py"],
            "extra=\\['tests/test_does_not_exist.py'",
        ),
    ],
)
def test_partition_guard_detects_missing_duplicate_and_extra_files(second_shard, reason):
    first = "tests/test_first.py"
    with pytest.raises(ValueError, match=reason):
        SHARD["validate_partition"]({first, "tests/test_second.py"}, [[first], second_shard])


def test_a_new_pytest_file_is_assigned_without_a_timing_record(tmp_path):
    test_dir = tmp_path / "tests" / "new"
    test_dir.mkdir(parents=True)
    test_file = test_dir / "unseen_test.py"
    test_file.write_text("def test_example():\n    pass\n", encoding="utf-8")
    files = SHARD["collected_files"](tmp_path)
    assert files == {"tests/new/unseen_test.py"}
    assert SHARD["partition"](tmp_path, files, 1, {}) == [["tests/new/unseen_test.py"]]
