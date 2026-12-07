"""Archive frozen model copies after the daily report and recover them on demand."""

import argparse
import json
import logging
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from zucai.forecast_archive import (
    MANIFEST,
    latest_model_runs,
    validate_forecast_manifest,
    verify_forecast_run,
)
from zucai.model_packages import (
    INDEX,
    download_package,
    model_file_groups,
    package_name,
    unpack_package,
    upload_package,
    validate_packages,
    write_packages,
)
from zucai.stats_release import RELEASE_ASSET_LIMIT, ReleaseStore

LOG = logging.getLogger(__name__)
DAILY_LIMIT = 60
DAILY_SECONDS = 15 * 60


def _manifest(archive):
    path = archive / MANIFEST
    if path.is_symlink():
        raise ValueError("预测清单不允许符号链接")
    raw = path.read_bytes()
    return validate_forecast_manifest(json.loads(raw)), raw


def _run_order(run):
    numbers = re.fullmatch(r"(\d+)-(\d+)", run)
    return (int(numbers[1]), int(numbers[2]), run) if numbers else (-1, -1, run)


def _run_directory(archive, run):
    directory = archive / "models" / run
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
        raise ValueError(f"模型副本目录无效：{run}")
    return directory


def _directory_members(directory):
    files = set()
    for child in directory.rglob("*"):
        if child.is_symlink() or not (child.is_file() or child.is_dir()):
            raise ValueError(f"模型副本含无效文件：{directory.name}")
        if child.is_file():
            files.add(child.relative_to(directory).as_posix())
    return files


def _require_local_run(archive, manifest, groups, run):
    if _directory_members(_run_directory(archive, run)) != groups[run].keys():
        raise ValueError(f"模型目录的文件与预测清单不符：{run}")
    verify_forecast_run(archive, manifest, run)


def _adopt(archive, packages, removed, original_manifest, original_index, work):
    # The caller stages the resulting tree and uses the data branch publisher once.
    index_path = archive / INDEX
    if (archive / MANIFEST).read_bytes() != original_manifest or (
        index_path.read_bytes() if index_path.exists() else None
    ) != original_index:
        raise ValueError("模型副本处理期间冻结清单或索引发生变化")
    backups = work / "removed"
    backups.mkdir()
    moved = []
    try:
        for directory in removed:
            backup = backups / directory.name
            directory.rename(backup)
            moved.append((directory, backup))
        write_packages(archive, packages)
    except BaseException:
        for directory, backup in reversed(moved):
            backup.rename(directory)
        raise


def collect_models(
    archive, release, run_id, *, limit=DAILY_LIMIT, seconds=DAILY_SECONDS, clock=None, timer=None
):
    """Archive a daily batch. Network and detached checkout publication are caller-owned."""
    archive = Path(archive)
    clock = clock or (lambda: datetime.now(UTC))
    timer = timer or monotonic
    deadline = timer() + seconds if seconds is not None else None
    manifest, raw = _manifest(archive)
    if run_id not in manifest["runs"]:
        raise ValueError("本班缺少已冻结的预测运行")
    groups = model_file_groups(manifest)
    packages = validate_packages(archive, manifest)
    index_path = archive / INDEX
    original_index = index_path.read_bytes() if index_path.exists() else None
    keep = {run_id, *latest_model_runs(archive, manifest), *sorted(groups, key=_run_order)[-3:]}
    queue = sorted(
        groups.keys() - packages.keys(), key=lambda item: (item != run_id, _run_order(item))
    )
    previous = set(packages)
    present = {
        run: directory for run in groups if (directory := _run_directory(archive, run)).is_dir()
    }
    # Missing, unindexed copies are never accepted, even when outside today's upload limit.
    if groups.keys() - present.keys() - previous:
        raise ValueError("预测归档有未打包且缺失的模型副本")
    processed = 0
    selections = {}
    last_tag = None
    reason = None
    locations = None

    def time_up():
        return deadline is not None and timer() >= deadline

    with TemporaryDirectory(dir=archive.parent, prefix="model-packages-") as stage:
        stage = Path(stage)
        for run in queue:
            if limit is not None and processed >= limit:
                reason = "已到份数上限"
                break
            if time_up():
                reason = "已到时间上限"
                break
            if locations is None:
                locations = release.model_package_locations({package_name(item) for item in queue})
            _require_local_run(archive, manifest, groups, run)
            if time_up():
                reason = "已到时间上限"
                break
            files = groups[run]
            made = clock().astimezone(UTC)
            tags = locations.get(package_name(run), ())
            with TemporaryDirectory(dir=stage) as temporary:
                work = Path(temporary)
                if tags:
                    # Verify every existing copy. A collision in another model library is
                    # still an error, even when the first matching asset is valid.
                    entries = [
                        upload_package(
                            archive,
                            release,
                            tag,
                            run,
                            files,
                            work,
                            packaged_at=made.isoformat(),
                            packaged_run=run_id,
                        )
                        for tag in tags
                    ]
                    entry = entries[0]
                else:
                    month = f"models-{made:%Y%m}"
                    if month not in selections:
                        selections[month] = release.select_monthly_release(month)
                    if time_up():
                        reason = "已到时间上限"
                        break
                    entry = upload_package(
                        archive,
                        release,
                        selections[month].tag,
                        run,
                        files,
                        work,
                        packaged_at=made.isoformat(),
                        packaged_run=run_id,
                    )
            packages[run] = entry
            last_tag = entry["tag"]
            processed += 1
        removals = []
        for run, directory in present.items():
            if run not in packages or run in keep:
                continue
            if run in previous:
                _require_local_run(archive, manifest, groups, run)
            removals.append(directory)
        usage = None
        if last_tag is not None:
            selected = next((item for item in selections.values() if item.tag == last_tag), None)
            usage = selected.usage() if selected is not None else release.asset_usage(last_tag)
        if processed or removals:
            _adopt(archive, packages, removals, raw, original_index, stage)
    return {
        "packaged": processed,
        "historical": len(packages.keys() - previous - {run_id}),
        "retained": len(present) - len(removals),
        "remaining": len(groups.keys() - packages.keys()),
        "usage": usage,
        "reason": reason,
    }


def _verified_copy(archive, manifest, entry, release, directory):
    path = download_package(entry, release, directory)
    restored = directory / "files"
    unpack_package(entry, path, restored)
    verify_forecast_run(archive, manifest, entry["run_id"], model_directory=restored)
    return restored


def verify_downloads(archive, release, run_ids=()):
    """Check immutable package bytes and the accompanying frozen prediction evidence."""
    archive = Path(archive)
    manifest, _ = _manifest(archive)
    entries = validate_packages(archive, manifest)
    selected = list(dict.fromkeys(run_ids)) if run_ids else sorted(entries, key=_run_order)
    if any(run not in entries for run in selected):
        raise ValueError("指定运行没有已归档的模型包")
    for run in selected:
        with TemporaryDirectory(prefix="verify-model-package-") as stage:
            _verified_copy(archive, manifest, entries[run], release, Path(stage))
    return selected


def restore_model(archive, destination, release, run_id):
    """Restore a model copy only into a caller-chosen disposable destination."""
    archive, destination = Path(archive), Path(destination)
    manifest, _ = _manifest(archive)
    entries = validate_packages(archive, manifest)
    if run_id not in entries:
        raise ValueError("指定运行没有已归档的模型包")
    models = destination / "models"
    if models.is_symlink():
        raise ValueError("模型恢复目录不允许符号链接")
    target = _run_directory(destination, run_id)
    if target.exists():
        raise FileExistsError(f"目标已存在：{target}")
    models.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=models, prefix="restore-model-package-") as stage:
        restored = _verified_copy(archive, manifest, entries[run_id], release, Path(stage))
        if target.exists() or target.is_symlink():
            raise FileExistsError(f"目标已存在：{target}")
        restored.rename(target)
    return target


def _summary_line(report):
    usage = report["usage"]
    location = (
        f"模型附件库 `{usage['tag']}` 已用 {usage['used']} / {RELEASE_ASSET_LIMIT}"
        if usage is not None
        else "本班无附件库用量"
    )
    reason = f"；{report['reason']}" if report["reason"] else ""
    return (
        f"模型副本：本班打包 {report['packaged']} 份（以前的 {report['historical']} 份），"
        f"数据分支上留 {report['retained']} 份，还没打包 {report['remaining']} 份；"
        f"{location}{reason}。"
    )


def _summary(line, *, failed=False):
    (LOG.warning if failed else LOG.info)("%s", line)
    if location := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(location).open("a", encoding="utf-8") as output:
            output.write(f"\n{line}\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    collect = actions.add_parser("collect", help="打包本班和历史模型副本")
    collect.add_argument("--archive", type=Path, required=True)
    collect.add_argument("--run-id", required=True)
    collect.add_argument("--max-seconds", type=int, default=DAILY_SECONDS)
    verify = actions.add_parser("verify-download", help="下载并完整核对模型包")
    verify.add_argument("--archive", type=Path, required=True)
    verify.add_argument("--run-id", action="append", default=[])
    restore = actions.add_parser("restore", help="恢复指定运行的模型副本")
    restore.add_argument("--archive", type=Path, required=True)
    restore.add_argument("--run-id", required=True)
    restore.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.action == "collect":
        if not 1 <= args.max_seconds <= DAILY_SECONDS:
            collect.error(f"--max-seconds 必须在 1 到 {DAILY_SECONDS} 之间")
        try:
            report = collect_models(
                args.archive, ReleaseStore(), args.run_id, seconds=args.max_seconds
            )
        except (OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
            detail = (str(exc).splitlines() or [type(exc).__name__])[0]
            _summary(f"模型副本：本班归档失败（{detail}）。", failed=True)
            return 1
        _summary(_summary_line(report))
    elif args.action == "verify-download":
        completed = verify_downloads(args.archive, ReleaseStore(), args.run_id)
        LOG.info("模型副本：已下载并核对 %d 份。", len(completed))
    else:
        path = restore_model(args.archive, args.destination, ReleaseStore(), args.run_id)
        LOG.info("模型副本已恢复至 %s。", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
