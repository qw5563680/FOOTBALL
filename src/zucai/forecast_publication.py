"""Post-push forecast receipts and read-only legacy publication evidence."""

import argparse
import hashlib
import logging
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from zucai.forecast_archive import MANIFEST, _path, _read, _write, verify_forecasts
from zucai.publication_history import (
    PublicationHistoryError,
    check_history,
    git_read,
    resolve_history,
)
from zucai.report.render import _timestamp
from zucai.sfc_publication import PUBLISHED_REF
from zucai.sources.base import _atomic_write

LOG = logging.getLogger(__name__)
ATTACHMENT_LABELS = {
    "absences_": "赛前缺阵",
    "web_facts_": "联网记录清单",
    "goal_pricing_": "进球定价后台附件",
    "dixon_coles_": "旧模型后台附件",
    "goal_pricing_previous_": "上一任模型后台附件",
}


def candidates(manifest):
    for run in (manifest or {}).get("runs", {}).values():
        if run.get("coverage_path"):
            yield run, run["coverage_path"], "coverage_"
        for entry in run["forecasts"].values():
            yield entry, entry["path"] + "/forecast.json", ""
            for prefix in (
                "experimental_",
                "parlay_",
                "source_versions_",
                *ATTACHMENT_LABELS,
            ):
                if entry.get(prefix + "path"):
                    yield entry, entry[prefix + "path"], prefix


def _requires_receipt(entry, prefix):
    return entry.get("publication_required") or prefix in {
        "source_versions_",
        "coverage_",
        *ATTACHMENT_LABELS,
    }


def _candidate_generation(archive, entry, path, prefix):
    """Later evidence cannot inherit the primary batch's earlier clock."""
    if prefix in ATTACHMENT_LABELS:
        label = ATTACHMENT_LABELS[prefix]
        if path != f"{entry['path']}/{prefix[:-1]}.json":
            raise ValueError(f"{label}发布时间路径与主批次不符")
        document = _read(_path(Path(archive), path))
        if document.get("batch_id") != entry["batch_id"]:
            raise ValueError(f"{label}发布时间批次不符")
        return max(_timestamp(document.get("generated_utc")), _timestamp(entry["generated_utc"]))
    if prefix != "source_versions_":
        return _timestamp(entry["generated_utc"])
    if path != entry["path"] + "/source_versions.json":
        raise ValueError("来源候选发布时间路径与主批次不符")
    document = _read(_path(Path(archive), path))
    if document.get("batch_id") != entry["batch_id"]:
        raise ValueError("来源候选发布时间批次不符")
    return max(
        _timestamp(document.get("generated_utc")),
        _timestamp(entry.get("source_versions_attached_utc")),
    )


def git_evidence(archive, paths, *, published_ref=PUBLISHED_REF, repository=None):
    """First additions reachable from the data remote, verified against exact bytes.

    A separate repository is permitted for exported, immutable offline snapshots;
    both snapshot and historical blob must match the caller's manifest SHA256.
    No fetch, checkout, index update, or archive write is performed here.
    """
    if not re.fullmatch(r"refs/remotes/[^/]+/data/football-feeds", published_ref):
        raise ValueError("发布时间必须来自远程 data/football-feeds 分支")
    root = Path(repository or archive).resolve()

    def git(*args, input=None):
        return git_read(root, *args, input=input)

    if not paths:
        return {}
    try:
        check_history(root, published_ref)
        history = git(
            "log",
            "--reverse",
            "--topo-order",
            "--format=%H%x09%cI",
            "--diff-filter=A",
            "--name-only",
            published_ref,
            "--",
            "forecasts",
        ).decode()
        additions = {}
        commit = stamp = None
        for line in history.splitlines():
            if re.match(r"^[0-9a-f]{40,64}\t", line):
                commit, stamp = line.split("\t", 1)
            elif line in paths and line not in additions and commit:
                additions[line] = (commit, stamp)
        raw = git(
            "cat-file",
            "--batch",
            input="".join(f"{commit}:{path}\n" for path, (commit, _) in additions.items()).encode(),
        )
        evidence, offset = {}, 0
        for path, (commit, stamp) in additions.items():
            newline = raw.index(b"\n", offset)
            header = raw[offset:newline].split()
            if len(header) != 3 or header[1] != b"blob":
                raise PublicationHistoryError("数据分支历史不可用：Git blob 响应无效")
            size = int(header[2])
            offset = newline + 1
            sha = hashlib.sha256(raw[offset : offset + size]).hexdigest()
            offset += size + 1
            if (
                sha != paths[path]
                or hashlib.sha256((archive / path).read_bytes()).hexdigest() != sha
            ):
                continue
            evidence[path] = dict(
                candidate_path=path,
                candidate_sha256=sha,
                commit=commit,
                published_utc=_timestamp(stamp).isoformat(),
                ref=published_ref,
                method="historical_first_containing_commit",
            )
        return evidence
    except (OSError, subprocess.SubprocessError, ValueError, UnicodeError) as exc:
        if isinstance(exc, PublicationHistoryError):
            raise
        raise PublicationHistoryError(
            "数据分支历史不可用：Git 历史或原件读取失败（" + type(exc).__name__ + "）"
        ) from exc


def _validated_receipt(archive, entry, path, prefix, sha):
    receipt = entry.get(prefix + "publication_evidence")
    published = entry.get(prefix + "published_utc")
    if not receipt:
        return None
    try:
        valid = (
            receipt["method"] == "post_push_confirmation"
            and re.fullmatch(r"[0-9a-f]{40,64}", receipt["commit"])
            and re.fullmatch(r"refs/remotes/[^/]+/data/football-feeds", receipt["ref"])
            and receipt["candidate_path"] == path
            and receipt["candidate_sha256"] == sha
            and hashlib.sha256((Path(archive) / path).read_bytes()).hexdigest() == sha
            and receipt["published_utc"] == published
            and _timestamp(published).astimezone(UTC)
            >= _candidate_generation(archive, entry, path, prefix).astimezone(UTC)
        )
    except (KeyError, ValueError, TypeError, OverflowError, OSError):
        valid = False
    return receipt if valid else None


def _require_formal_goal_receipts(archive, entry, files):
    main_path = f"{entry['path']}/forecast.json"
    goal_path = entry["goal_pricing_path"]
    primary = _validated_receipt(archive, entry, main_path, "", files[main_path])
    goal = _validated_receipt(archive, entry, goal_path, "goal_pricing_", files[goal_path])
    if (
        primary is None
        or goal is None
        or primary["commit"] != goal["commit"]
        or primary["ref"] != goal["ref"]
    ):
        raise ValueError(f"进球定价正式预测及附件缺少同一发布提交的有效回执：{goal_path}")


def publication_times(
    archive,
    manifest,
    *,
    published_ref=PUBLISHED_REF,
    repository=None,
    pending=None,
    require_legacy_history=True,
):
    """New batches require receipts; old batches alone may use commit timestamps."""
    resolved, legacy = {}, {}
    for entry, path, prefix in candidates(manifest):
        # Report and settlement read the frozen forecast; these separate model attachments
        # have their own receipts for independent review.
        if prefix in {"goal_pricing_", "dixon_coles_", "goal_pricing_previous_"}:
            continue
        if entry.get(prefix + "publication_evidence"):
            receipt = _validated_receipt(archive, entry, path, prefix, manifest["files"].get(path))
            if receipt is not None:
                resolved[path] = receipt
        elif not _requires_receipt(entry, prefix):
            legacy[path] = (manifest["files"][path], entry["generated_utc"])
    try:
        resolved.update(
            resolve_history(
                archive,
                "forecast",
                legacy,
                lambda paths: git_evidence(
                    archive, paths, published_ref=published_ref, repository=repository
                ),
                pending=pending,
            )
        )
    except PublicationHistoryError:
        if require_legacy_history:
            raise
        LOG.warning("旧预测 Git 发布历史不可用，覆盖清单只沿用带有效回执的预测")
    return resolved


def confirm_publication(
    archive,
    *,
    published_ref=PUBLISHED_REF,
    clock=None,
    goal_pricing_run=None,
    dixon_coles_run=None,
    previous_goal_run=None,
):
    """Called only after successful push and refresh of the remote-tracking ref.

    Commit time is never used as the new receipt time. The timestamp is sampled
    after checking the published bytes, so pre-push computation cannot qualify.
    """
    archive = Path(archive).resolve()
    manifest = verify_forecasts(archive)
    runs = (manifest or {}).get("runs", {})
    formal_goals = []
    if (
        sum(value is not None for value in (goal_pricing_run, dixon_coles_run, previous_goal_run))
        > 1
    ):
        raise ValueError("只能单独确认一种后台模型附件")
    run_id = goal_pricing_run or dixon_coles_run or previous_goal_run
    if run_id is None:
        formal_goals = [
            forecast
            for run in runs.values()
            if run.get("formal_model") == "goal-pricing"
            for forecast in run["forecasts"].values()
        ]
        formal_goal_paths = {entry["goal_pricing_path"] for entry in formal_goals}
        candidates_to_confirm = [
            (entry, path, prefix)
            for entry, path, prefix in candidates(manifest)
            if prefix not in {"goal_pricing_", "dixon_coles_", "goal_pricing_previous_"}
            or path in formal_goal_paths
        ]
    else:
        prefix = (
            "goal_pricing_"
            if goal_pricing_run is not None
            else "dixon_coles_"
            if dixon_coles_run is not None
            else "goal_pricing_previous_"
        )
        label = ATTACHMENT_LABELS[prefix]
        run = runs.get(run_id)
        if run is None:
            raise ValueError(f"{label}的预测运行不存在：{run_id}")
        if goal_pricing_run is not None and run.get("formal_model") == "goal-pricing":
            raise ValueError("正式进球定价附件须与正式预测一同确认")
        forecasts = run["forecasts"].values()
        if any(prefix + "path" not in entry for entry in forecasts):
            raise ValueError(f"预测运行缺少{label}：{run_id}")
        candidates_to_confirm = [(entry, entry[prefix + "path"], prefix) for entry in forecasts]
    pending = [
        (entry, path, prefix)
        for entry, path, prefix in candidates_to_confirm
        if _requires_receipt(entry, prefix) and not entry.get(prefix + "publication_evidence")
    ]
    evidence = git_evidence(
        archive,
        {path: manifest["files"][path] for _, path, _ in pending},
        published_ref=published_ref,
    )
    # One conservative confirmation time for all files observed on the remote.
    now = (clock or (lambda: datetime.now(UTC)))().isoformat()
    changed = []
    for entry, path, prefix in pending:
        if path not in evidence or _timestamp(now) < _candidate_generation(
            archive, entry, path, prefix
        ):
            continue
        receipt = dict(
            evidence[path],
            published_utc=_timestamp(now).isoformat(),
            method="post_push_confirmation",
        )
        entry[prefix + "published_utc"] = receipt["published_utc"]
        entry[prefix + "publication_evidence"] = receipt
        changed.append(path)
    for entry in formal_goals:
        _require_formal_goal_receipts(archive, entry, manifest["files"])
    if run_id is not None:
        for entry, path, prefix in candidates_to_confirm:
            if _validated_receipt(archive, entry, path, prefix, manifest["files"][path]) is None:
                raise ValueError(f"{ATTACHMENT_LABELS[prefix]}缺少有效发布回执：{path}")
    if changed:
        from tempfile import TemporaryDirectory

        with TemporaryDirectory(prefix=".publication-", dir=archive) as temporary:
            staged = Path(temporary) / MANIFEST
            _write(staged, manifest)
            _atomic_write(archive / MANIFEST, staged.read_bytes())
    return changed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--published-ref", default=PUBLISHED_REF)
    parser.add_argument("--goal-pricing-run")
    parser.add_argument("--dixon-coles-run")
    parser.add_argument("--previous-goal-run")
    args = parser.parse_args(argv)
    confirm_publication(
        args.archive,
        published_ref=args.published_ref,
        goal_pricing_run=args.goal_pricing_run,
        dixon_coles_run=args.dixon_coles_run,
        previous_goal_run=args.previous_goal_run,
    )


if __name__ == "__main__":
    main()
