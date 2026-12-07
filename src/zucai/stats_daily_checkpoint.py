"""Local restore points for the two technical steps in one daily job."""

import json
import os
import shutil
from pathlib import Path

from zucai.sources.base import _atomic_write
from zucai.stats_release import validate_name

_RECEIPT = "updates.json"
_FAILED_SELECTION = "selection-failed"
_QUOTA = "state/api_football_quota.json"


def daily_workflow_run_id():
    run, attempt = os.environ.get("GITHUB_RUN_ID"), os.environ.get("GITHUB_RUN_ATTEMPT")
    if os.environ.get("GITHUB_ACTIONS") == "true" and run and attempt:
        return f"{run}-{attempt}"
    return None


def daily_checkpoint(database, run_id):
    validate_name(run_id)
    return database.parent.parent / f".stats-daily-{run_id}"


def record_failed_selection(checkpoint):
    checkpoint.mkdir(exist_ok=True)
    _atomic_write(checkpoint / _FAILED_SELECTION, b"")


def selection_failed(checkpoint):
    return (checkpoint / _FAILED_SELECTION).is_file()


def replace_files(updates, backups, *, retain=False):
    completed = []
    backups.mkdir()
    try:
        for index, (target, source) in enumerate(updates.items()):
            target.parent.mkdir(parents=True, exist_ok=True)
            backup = backups / str(index) if target.exists() else None
            if backup is not None:
                os.replace(target, backup)
            completed.append((target, backup))
            if source is not None:
                os.replace(source, target)
        if retain:
            receipt = [(str(target.resolve()), backup is not None) for target, backup in completed]
            _atomic_write(backups / _RECEIPT, json.dumps(receipt).encode())
    except BaseException:
        for target, backup in reversed(completed):
            target.unlink(missing_ok=True)
            if backup is not None:
                os.replace(backup, target)
        raise


def restore_daily_checkpoint(checkpoint, database, archive, work):
    """Restore the pre-technical data while keeping the charged quota on disk."""
    receipt = checkpoint / _RECEIPT
    if not receipt.is_file():
        return False
    roots = database.parent.resolve(), archive.resolve()
    quota = (database.parent / _QUOTA).resolve()
    updates = {}
    staging = work / "restore-daily"
    staging.mkdir()
    for index, (name, existed) in enumerate(json.loads(receipt.read_bytes())):
        target = Path(name)
        if not any(target.is_relative_to(root) for root in roots):
            raise ValueError("日报技术回滚路径超出本班工作目录")
        if target == quota:
            continue
        source = None
        if existed:
            source = staging / str(index)
            # Keep the original backup available even if restoring a later file fails.
            os.link(checkpoint / str(index), source)
        updates[target] = source
    replace_files(updates, work / "restored-daily-backups")
    discard_checkpoint(checkpoint)
    return True


def discard_checkpoint(checkpoint):
    shutil.rmtree(checkpoint, ignore_errors=True)
