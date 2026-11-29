"""Run the single-match trial using the pinned checkout's prediction command."""

import argparse
import subprocess
from pathlib import Path

from zucai import cli
from zucai.prematch import official


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--reviewed-sha", required=True)
    args, predict_args = parser.parse_known_args(argv)
    checkout = Path(__file__).resolve().parents[1]
    head = subprocess.check_output(["git", "-C", str(checkout), "rev-parse", "HEAD"], text=True)
    if args.reviewed_sha != head.strip():
        parser.error("实测代码与固定提交不一致")
    if Path(official.__file__).resolve() != checkout / "src/zucai/prematch/official.py":
        parser.error("官方统计模块未从固定提交的检出目录加载")
    return cli.main(["predict", "--data-first", "--trained-history-only", *predict_args])


if __name__ == "__main__":
    raise SystemExit(main())
