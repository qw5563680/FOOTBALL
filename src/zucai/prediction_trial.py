"""Measure one model in an isolated local checkout. No publication or pointer update."""

import argparse
import logging
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from zucai import cloud_predict, run_resources
from zucai.formal_model import GOAL_PRICING, _selection, _with_parameters
from zucai.publication_history import git_read


def trial(archive, version, run_id, out, *, params=None):
    selected = _with_parameters(_selection(GOAL_PRICING, version))
    if selected.configuration_error:
        raise ValueError(f"试算版本不可用 {version}（{selected.configuration_error}）")
    archive = Path(archive).resolve(strict=True)
    out = Path(out).resolve()
    if out.is_relative_to(archive) or out.exists():
        raise ValueError("试算输出须为数据副本外的新目录")
    commit = git_read(archive, "rev-parse", "HEAD").decode().strip()
    with TemporaryDirectory(prefix="zucai-trial-") as temporary:
        root = Path(temporary)
        snapshot, state = root / "snapshot", root / "production-state"
        # Only the local working tree is writable. Even an accidental git push
        # from the copy has no remote or checkout credentials to use.
        with run_resources.measure("准备试算副本"):
            subprocess.run(
                [
                    "git",
                    "clone",
                    "--local",
                    "--shared",
                    "--no-checkout",
                    str(archive),
                    str(snapshot),
                ],
                check=True,
                timeout=180,
            )
            for args in (("remote", "remove", "origin"), ("checkout", "--detach", commit)):
                subprocess.run(["git", "-C", str(snapshot), *args], check=True, timeout=180)
        if summary := os.getenv("GITHUB_STEP_SUMMARY"):
            with open(summary, "a", encoding="utf-8") as stream:
                stream.write(f"\n试算 `{version}`，数据提交 `{commit}`，不发布。\n")
        try:
            result = cloud_predict._run_selected(
                snapshot, params, run_id, selected, production_state=state, feed_commit=commit
            )
            out.mkdir(parents=True)
            for day, entry in result["forecasts"].items():
                shutil.copytree(snapshot / entry["path"], out / day)
            if result["formal_model_version"] != version:
                raise RuntimeError(f"试算未完成（{result.get('formal_fallback_reason')}）")
            return result
        finally:
            run_resources.summarize(state)


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    trial(args.archive, args.version, args.run_id, args.out)


if __name__ == "__main__":
    main()
