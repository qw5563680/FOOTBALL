"""Check changed data-branch blob sizes without loading their contents."""

import argparse
import html
import json
import subprocess
import sys
from pathlib import Path

WARN_BYTES = 50_000_000
BLOCK_BYTES = 95_000_000


def _git(root, *args, data=None):
    result = subprocess.run(["git", "-C", str(root), *args], input=data, capture_output=True)
    if result.returncode:
        raise ValueError("无法检查待发布的数据分支文件大小")
    return result.stdout


def changed_large_files(root, base, candidate):
    """Return (path, bytes) for changed regular blobs larger than the warning limit."""
    base = _git(root, "rev-parse", "--verify", f"{base}^{{commit}}").decode("ascii").strip()
    if candidate == "INDEX":
        versions = ("--cached", base)
    else:
        head = _git(root, "rev-parse", "--verify", f"{candidate}^{{commit}}")
        versions = (base, head.decode("ascii").strip())
    records = _git(
        root,
        "diff",
        "--raw",
        "-z",
        "--no-renames",
        "--abbrev=64",
        "--diff-filter=AMT",
        *versions,
        "--",
    ).split(b"\0")[:-1]
    changed = {}
    for header, path in zip(records[::2], records[1::2], strict=True):
        _, mode, previous_oid, oid, _ = header.split()
        if mode in (b"100644", b"100755") and oid != previous_oid:
            changed[path] = oid
    if not changed:
        return []
    oids = sorted(set(changed.values()))
    sizes = _git(
        root, "cat-file", "--batch-check=%(objecttype) %(objectsize)", data=b"\n".join(oids) + b"\n"
    ).splitlines()
    lengths = {}
    for oid, record in zip(oids, sizes, strict=True):
        kind, length = record.split()
        if kind != b"blob":
            raise ValueError("无法校验待发布的 Git 文件")
        lengths[oid] = int(length)
    return [
        (path.decode("utf-8", errors="backslashreplace"), lengths[oid])
        for path, oid in sorted(changed.items())
        if lengths[oid] > WARN_BYTES
    ]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--candidate", required=True)
    args = parser.parse_args(argv)
    try:
        records = changed_large_files(args.archive, args.base, args.candidate)
    except (OSError, ValueError):
        sys.stdout.write("数据分支发布拦截：无法检查待发布文件大小。\n")
        return 1
    blocked = False
    for key, size in records:
        refused = size > BLOCK_BYTES
        blocked |= refused
        action = "数据分支发布拦截（超过 95 MB）" if refused else "数据分支文件提醒（超过 50 MB）"
        path = html.escape(json.dumps(key, ensure_ascii=False)[1:-1])
        sys.stdout.write(f"- {action}：<code>{path}</code>，{size:,} 字节。\n")
    return int(blocked)


if __name__ == "__main__":
    raise SystemExit(main())
