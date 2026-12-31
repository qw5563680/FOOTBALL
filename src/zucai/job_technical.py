"""One job-local, pinned technical database shared by the daily readers."""

import json
import logging
import os
import shutil
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from time import monotonic

from zucai.predict.goal_pricing import t263_transfers, technical
from zucai.predict.goal_pricing.technical import TechnicalRestoreError
from zucai.run_resources import MemoryExceeded, supervise
from zucai.sources.base import _atomic_write
from zucai.stats_archive import ROWS_MANIFEST
from zucai.stats_release import ReleaseStore, sha256, validate_name, validate_tag

LOG = logging.getLogger(__name__)
TRANSFER_SECONDS = 3 * 60


def _write(path, data):
    _atomic_write(path, json.dumps(data, ensure_ascii=False, allow_nan=False).encode())


def _identity(run):
    return {key: run[key] for key in ("run_id", "database_sha256", "feed_manifest_sha256")}


class _PublicAttachments(ReleaseStore):
    """Trial has no secrets. Fetch the same assets without the REST inventory quota."""

    def __init__(self):
        super().__init__(token="")
        self.session.trust_env = False

    def _asset_url(self, asset):
        tag, name = asset
        validate_tag(tag)
        validate_name(name)
        return f"https://github.com/{self.repository}/releases/download/{tag}/{name}"

    def download(self, tag, name, dest):
        return self._download_asset((tag, name), dest)


def _release(cache):
    if cache:
        return technical._LocalRelease(Path(cache))
    trial = os.getenv("ZUCAI_OPERATION") == "trial" or os.getenv("GITHUB_JOB") == "trial"
    return _PublicAttachments() if trial else ReleaseStore()


def _restore(root):
    from zucai.cloud_predict import _goal_pricing_technical_source

    request = json.loads((root / "request.json").read_bytes())
    run = request["run"]
    manifest, digest = _goal_pricing_technical_source(
        Path(request["archive"]), run, root, restore=True
    )
    db = root / "restored.db"
    inputs = technical.restore_technical_database(
        request["database"],
        db,
        manifest,
        expected_database_sha256=run["database_sha256"],
        expected_manifest_sha256=digest,
        release=_release(request["cache"]),
        shard_cache=request["cache"],
        transfers=False,
    )
    # restore_rows has already checked every row against the pinned snapshot.
    # Seal both the verified SQLite bytes and the (possibly redirected) proof.
    db.chmod(0o444)
    _write(
        root / "result.json",
        {
            **_identity(run),
            **asdict(inputs),
            "restored_sha256": sha256(db),
            "proof_sha256": sha256(root / technical._PROOF),
        },
    )


def prepare(root, archive, database, run, *, cache, timeout, limit):
    """Create once, retaining an explicit failure even if the worker is killed."""
    if root.exists():
        return
    root.mkdir()
    (root.parent / "technical-required").touch()
    start = monotonic()
    identity = _identity(run)
    _write(
        root / "request.json",
        {
            "run": {**identity, "feed_snapshot": run["feed_snapshot"]},
            "archive": str(archive),
            "database": str(database),
            "cache": str(cache) if cache else None,
        },
    )
    try:
        supervise(
            [sys.executable, "-m", "zucai.job_technical", str(root)],
            "技术统计还原",
            timeout=timeout,
            warn_seconds=timeout,
            limit=limit,
        )
        report = json.loads((root / "result.json").read_bytes())
    except subprocess.TimeoutExpired:
        report = {"reason": "technical_restore_timeout"}
    except MemoryExceeded:
        report = {"reason": "technical_restore_failed", "memory": True}
    except (OSError, ValueError, subprocess.CalledProcessError):
        LOG.exception("技术统计还原进程失败")
        report = {"reason": "technical_restore_failed"}
    if report.get("reason"):
        # A killed worker may have left an incomplete database or unpacked shards.
        # Only this worker's new scratch directory is disposable.
        shutil.rmtree(root, ignore_errors=True)
        root.mkdir(exist_ok=True)
    report["seconds"] = monotonic() - start
    _write(root / "receipt.json", {**identity, **report})
    if not report.get("reason") and (root / t263_transfers.MANIFEST).exists():
        _fetch_transfers(root)


def _fetch_transfers(root):
    """The library is already sealed. A download that hangs may only cost the list itself."""
    try:
        supervise(
            [sys.executable, "-m", "zucai.job_technical", "transfers", str(root)],
            "转会名单",
            timeout=TRANSFER_SECONDS,
        )
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        LOG.warning("转会名单没有还原，要用它的版本这一班出不来：%s", exc)


def require_ready(root, run):
    try:
        receipt = json.loads((root / "receipt.json").read_bytes())
        if not _identity(run).items() <= receipt.items():
            raise ValueError("技术库不属于本班冻结输入")
        if reason := receipt.get("reason"):
            raise TechnicalRestoreError(
                reason, "本班技术库未还原", manifest_sha256=receipt.get("manifest_sha256")
            )
        return receipt
    except TechnicalRestoreError:
        raise
    except (KeyError, AttributeError, TypeError, ValueError, OSError) as exc:
        raise TechnicalRestoreError("technical_data_invalid", "本班还原记录无效") from exc


def verified(root, database, run):
    """Reject changed bytes, stale job state and partial restores before each consumer."""
    db = root / "restored.db"
    try:
        receipt = require_ready(root, run)
        if sha256(Path(database)) != run["database_sha256"]:
            raise ValueError("原库 SHA256 不符")
        if sha256(root / ROWS_MANIFEST) != receipt["manifest_sha256"]:
            raise ValueError("技术行清单 SHA256 不符")
        if sha256(root / technical._PROOF) != receipt["proof_sha256"]:
            raise ValueError("行快照依据已变化")
        inputs = technical.read_technical_inputs(db, checked_sha256=receipt["restored_sha256"])
        if any(receipt[key] != value for key, value in asdict(inputs).items()):
            raise ValueError("行数或还原依据不符")
        return db, inputs, receipt["seconds"]
    except TechnicalRestoreError:
        raise
    except (KeyError, AttributeError, TypeError, ValueError, OSError) as exc:
        raise TechnicalRestoreError("technical_data_invalid", f"本班技术库校验失败：{exc}") from exc


def daily_job():
    return os.getenv("GITHUB_JOB") in {"predict", "trial"}


def shared_root(database):
    root = Path(database).parent / "technical"
    # A daily worker may never start a second restore, even after a lost receipt.
    if root.exists() or (root.parent / "technical-required").exists() or daily_job():
        return root
    return None


def background(archive, run, state, directory, *, reason, release):
    """Reuse a daily receipt, or restore a pre-T188 standalone input in isolation."""
    from zucai.cloud_predict import _goal_pricing_technical_source

    source = Path(state).resolve() / "zucai.db"
    root = shared_root(source)
    started = monotonic()
    manifest, digest = _goal_pricing_technical_source(
        archive, run, directory, restore=root is None and reason is None
    )
    if reason:
        return None, None, None, digest
    if root is not None:
        db, inputs, seconds = verified(root, source, run)
        if inputs.manifest_sha256 != digest:
            raise TechnicalRestoreError("technical_data_invalid", "冻结清单与本班技术库不符")
    else:
        db = directory / "restored.db"
        inputs = technical.restore_technical_database(
            source,
            db,
            manifest,
            expected_database_sha256=run["database_sha256"],
            expected_manifest_sha256=digest,
            release=release,
        )
        seconds = monotonic() - started
    return db, inputs, seconds, digest


def final_check(state):
    root = Path(state) / "technical"
    try:
        receipt = json.loads((root / "receipt.json").read_bytes())
        if reason := receipt.get("reason"):
            return f"技术库未生成（{reason}）。"
        expected = receipt["restored_sha256"]
        actual = sha256(root / "restored.db")
        if actual == expected:
            return f"技术库还原后和收工时 SHA256 相同，均为 `{actual}`。"
        return f"资源提醒 技术库 SHA256 已变化，原为 `{expected}`，现为 `{actual}`。"
    except (OSError, KeyError, ValueError):
        return "资源提醒 本班技术库或还原记录不可读。"


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    root = Path(sys.argv[-1])
    if sys.argv[1] == "transfers":
        cache = json.loads((root / "request.json").read_bytes())["cache"]
        technical.stage_transfers(root, _release(cache))
        return
    try:
        _restore(root)
    except TechnicalRestoreError as exc:
        LOG.warning("技术库还原失败（%s）%s", exc.reason_code, exc)
        _write(
            root / "result.json",
            {"reason": exc.reason_code, "manifest_sha256": exc.manifest_sha256},
        )


if __name__ == "__main__":
    main()
