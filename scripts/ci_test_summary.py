"""Report pytest shards and require complete, successful CI evidence (stdlib only)."""

from __future__ import annotations

import argparse
import json
import math
import os
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath

COUNTS = ("tests", "passed", "failures", "errors", "skipped")


def _count(value: object) -> bool:
    return type(value) is int and value >= 0


def _elapsed(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _files_valid(files: object) -> bool:
    return (
        isinstance(files, list)
        and bool(files)
        and all(
            isinstance(item, str)
            and item.startswith("tests/")
            and item.endswith(".py")
            and ".." not in PurePosixPath(item).parts
            and "\r" not in item
            and "\n" not in item
            for item in files
        )
        and len(files) == len(set(files))
    )


def shard_report(
    *, index: int, total: int, files: Path, junit: Path, exit_code: int, elapsed: float
) -> dict:
    """Always build a report, including for collection failure or absent JUnit XML."""
    report = {
        "schema_version": 1,
        "index": index,
        "total": total,
        "files": [],
        "file_count": 0,
        **dict.fromkeys(COUNTS, 0),
        "elapsed_seconds": elapsed,
        "pytest_exit_code": exit_code,
        "issues": [],
    }
    issues = report["issues"]
    if not 1 <= index <= total:
        issues.append("invalid shard index/total")
    if not _elapsed(elapsed):
        issues.append("invalid elapsed time")
    try:
        report["files"] = files.read_text(encoding="utf-8").splitlines()
    except OSError:
        issues.append("selected test file list is missing or unreadable")
    report["file_count"] = len(report["files"])
    if not _files_valid(report["files"]):
        issues.append("selected test files are empty, invalid or duplicated")
    try:
        root = ET.parse(junit).getroot()
        suites = list(root.iter("testsuite"))
        if not suites or any(list(suite.iter("testsuite"))[1:] for suite in suites):
            raise ValueError("unsupported test suite structure")
        for suite in suites:
            counts = {key: int(suite.attrib[key]) for key in ("tests", "failures", "errors")}
            counts["skipped"] = int(suite.get("skipped", "0"))
            counts["passed"] = counts["tests"] - sum(
                counts[key] for key in ("failures", "errors", "skipped")
            )
            if any(not _count(value) for value in counts.values()):
                raise ValueError("invalid test counts")
            if len(list(suite.iter("testcase"))) != counts["tests"]:
                raise ValueError("test case count does not match suite totals")
            for key in COUNTS:
                report[key] += counts[key]
    except (OSError, ET.ParseError, KeyError, ValueError):
        issues.append("JUnit XML is missing, unreadable or inconsistent")
    if not report["tests"]:
        issues.append("no test results were recorded")
    if exit_code != 0:
        issues.append(f"pytest exited with status {exit_code}")
    if report["failures"] or report["errors"]:
        issues.append("JUnit reports failed tests or errors")
    report["status"] = "failure" if issues else "success"
    return report


def _report_valid(report: object, total: int) -> bool:
    return (
        isinstance(report, dict)
        and report.get("schema_version") == 1
        and type(report.get("index")) is int
        and 1 <= report["index"] <= total
        and report.get("total") == total
        and _files_valid(report.get("files"))
        and _count(report.get("file_count"))
        and report["file_count"] == len(report["files"])
        and all(_count(report.get(key)) for key in COUNTS)
        and report["tests"] > 0
        and report["tests"] == sum(report[key] for key in COUNTS[1:])
        and _elapsed(report.get("elapsed_seconds"))
        and type(report.get("pytest_exit_code")) is int
        and isinstance(report.get("issues"), list)
        and all(isinstance(item, str) for item in report["issues"])
        and report.get("status") in ("success", "failure")
    )


def aggregate_report(*, reports: Path, total: int, lint_result: str, matrix_result: str) -> dict:
    """Reject missing shards and non-success job results, even with green artifacts."""
    result = {
        "schema_version": 1,
        "total": total,
        "lint_result": lint_result,
        "matrix_result": matrix_result,
        "shards": [],
        "file_count": 0,
        **dict.fromkeys(COUNTS, 0),
        "elapsed_seconds": 0.0,
        "issues": [],
    }
    issues = result["issues"]
    if lint_result != "success":
        issues.append(f"Ruff job result: {lint_result}")
    if matrix_result != "success":
        issues.append(f"test matrix result: {matrix_result}")
    seen_indices = set()
    seen_files = set()
    for path in sorted(reports.rglob("summary.json")):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            issues.append("an unreadable shard report was found")
            continue
        if not _report_valid(report, total):
            issues.append("an invalid shard report was found")
            continue
        index = report["index"]
        if index in seen_indices:
            issues.append(f"duplicate report for shard {index}")
            continue
        seen_indices.add(index)
        if seen_files.intersection(report["files"]):
            issues.append(f"test files repeated across shards at shard {index}")
        seen_files.update(report["files"])
        result["shards"].append(report)
        for key in (*COUNTS, "file_count", "elapsed_seconds"):
            result[key] += report[key]
        if (
            report["status"] != "success"
            or report["pytest_exit_code"] != 0
            or report["issues"]
            or report["failures"]
            or report["errors"]
        ):
            issues.append(f"shard {index} did not succeed")
    missing = sorted(set(range(1, total + 1)) - seen_indices)
    if missing:
        issues.append("missing shard reports: " + ", ".join(map(str, missing)))
    result["shards"].sort(key=lambda report: report["index"])
    result["status"] = "failure" if issues else "success"
    return result


def render_summary(report: dict) -> str:
    aggregate = "shards" in report
    title = "CI test total" if aggregate else f"Test shard {report['index']} / {report['total']}"
    lines = [
        f"## {title}: {report['status']}",
        "",
        "| Shard | Files | Tests | Passed | Failed | Errors | Skipped | Elapsed (s) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    rows = report["shards"] if aggregate else []
    for item in [*rows, report]:
        label = "Total" if aggregate and item is report else str(item["index"])
        cells = [item[key] for key in ("file_count", *COUNTS)]
        lines.append(
            "| " + " | ".join(map(str, [label, *cells, f"{item['elapsed_seconds']:.3f}"])) + " |"
        )
    if aggregate:
        lines.extend(
            [
                "",
                f"Ruff: **{report['lint_result']}**. Test matrix: **{report['matrix_result']}**.",
                "Total elapsed sums the pytest durations of all shards.",
            ]
        )
    if report["issues"]:
        lines.extend(["", *(f"- {issue}" for issue in report["issues"])])
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    shard = commands.add_parser("shard")
    shard.add_argument("--index", type=int, required=True)
    shard.add_argument("--total", type=int, required=True)
    shard.add_argument("--files", type=Path, required=True)
    shard.add_argument("--junit", type=Path, required=True)
    shard.add_argument("--exit-code", type=int, required=True)
    shard.add_argument("--elapsed", type=float, required=True)
    aggregate = commands.add_parser("aggregate")
    aggregate.add_argument("--reports", type=Path, required=True)
    aggregate.add_argument("--total", type=int, required=True)
    for name in ("--lint-result", "--matrix-result"):
        aggregate.add_argument(name, required=True)
    for command in (shard, aggregate):
        command.add_argument("--output", type=Path, required=True)
    args = vars(parser.parse_args(argv))
    command = args.pop("command")
    output = args.pop("output")
    if args["total"] < 1:
        parser.error("--total must be positive")
    report = shard_report(**args) if command == "shard" else aggregate_report(**args)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    summary = render_summary(report)
    print(summary, end="")
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(path).open("a", encoding="utf-8") as stream:
            stream.write(summary)
    return 0 if report["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
