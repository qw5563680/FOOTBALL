"""Reconstruct and transport a single read-only T164 input, including its sidecars."""

import argparse
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import requests
import zstandard

from zucai.artifact_github import restore_reserve
from zucai.github_api import GitHubApi, GitHubRateLimited
from zucai.predict.goal_pricing import t263_referees, t263_transfers
from zucai.stats_audit import audit_files
from zucai.stats_release import ReleaseStore, sha256

LOG = logging.getLogger(__name__)
ROWS = "state/stats_rows_manifest.json"


def sidecars(database):
    root = database.parent
    ingest = root / "state/audit/stats_ingest_audit.csv"
    return {
        path.relative_to(root).as_posix(): sha256(path)
        for path in (
            root / ROWS,
            root / "state/audit/injuries_ingest_audit.csv",
            *(audit_files(ingest) or [ingest]),
            *t263_transfers.list_files(root),
            *t263_referees.list_files(root),
        )
    }


def check_injuries(database):
    root = database.parent
    assets = json.loads((root / ROWS).read_bytes()).get("injury_receipts", [])
    for asset in assets:
        name = asset["relative_path"]
        path = root / name
        if (
            Path(name).is_absolute()
            or not path.resolve().is_relative_to(root.resolve())
            or not path.is_file()
        ):
            raise ValueError(f"伤停凭证缺失或路径无效 {name}")
        if path.stat().st_size != asset["size"]:
            raise ValueError(f"伤停凭证大小不符 {name}")
        if sha256(path) != asset["sha256"]:
            raise ValueError(f"伤停凭证 SHA256 不符 {name}")
    return len(assets)


def reconstruction(database, archive, data_commit):
    if not re.fullmatch("[0-9a-f]{40}", data_commit):
        raise ValueError("还原需要完整数据提交号")
    return dict(
        data_commit=data_commit,
        manifest_sha256=sha256(archive / "feed_manifest.json"),
        database=dict(sha256=sha256(database)),
        sidecars={key: dict(sha256=value) for key, value in sidecars(database).items()},
    )


def write_reconstruction(database, archive, data_commit, path):
    check_injuries(database)
    value = reconstruction(database, archive, data_commit)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(value, sort_keys=True) + "\n")
    LOG.info("还原库 SHA256 %s", value["database"]["sha256"])


def pack(root, target):
    """Hash uncompressed files. Never include the working tree or the replay outputs."""
    files = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"库目录中有链接 {path}")
        if path.is_file():
            files[path.relative_to(root).as_posix()] = [path.stat().st_size, sha256(path)]
    with (
        target.open("xb") as output,
        zstandard.ZstdCompressor(level=3).stream_writer(output) as stream,
        tarfile.open(mode="w|", fileobj=stream) as tar,
    ):
        raw = json.dumps(files, sort_keys=True).encode()
        header = tarfile.TarInfo("files.json")
        header.size = len(raw)
        tar.addfile(header, BytesIO(raw))
        for name in files:
            tar.add(root / name, arcname=name, recursive=False)


def unpack(source, destination):
    """Stream into an empty directory. Check the exact file set, including missing files."""
    destination.mkdir()
    with (
        source.open("rb") as data,
        zstandard.ZstdDecompressor().stream_reader(data) as stream,
        tarfile.open(mode="r|", fileobj=stream) as tar,
    ):
        first = tar.next()
        if not first or not first.isfile() or first.name != "files.json":
            raise ValueError("整库附件缺少 files.json")
        expected = json.load(tar.extractfile(first))
        while item := tar.next():
            name = item.name
            path = destination / name
            if (
                not item.isfile()
                or name not in expected
                or Path(name).is_absolute()
                or ".." in Path(name).parts
                or path.exists()
            ):
                raise ValueError(f"整库附件文件无效 {name}")
            size, digest = expected.pop(name)
            path.parent.mkdir(exist_ok=True, parents=True)
            with path.open("xb") as out:
                shutil.copyfileobj(tar.extractfile(item), out, length=1024 * 1024)
            if path.stat().st_size != size or sha256(path) != digest:
                raise ValueError(f"整库附件大小或 SHA256 不符 {name}")
        if expected:
            raise ValueError(f"整库附件缺少 {min(expected)}")


def quota(label):
    try:
        response = requests.get(
            "https://api.github.com/rate_limit",
            headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"]},
            timeout=20,
        )
        response.raise_for_status()
        core = response.json()["resources"]["core"]
        left, reset, total = core["remaining"], core["reset"], core["limit"]
        if not all(type(n) is int for n in (left, reset, total)) or not 0 <= left <= total:
            raise ValueError("GitHub 余量无效")
    except (requests.RequestException, KeyError, ValueError, TypeError):
        LOG.warning("%s GitHub 余量未知", label)
        return None
    LOG.info("%s GitHub 剩余 %d / %d 次，恢复时间 %d", label, left, total, reset)
    return left, reset


def _restore(archive, root, release):
    from zucai.cloud_feeds import restore_feeds
    from zucai.predict.goal_pricing.technical import restore_technical_database

    source = root / "feeds.db"
    restore_feeds(archive, source)
    # Every name would read as unknown, and nobody would notice.
    # Check every month before distributing the archive to the workers.
    if not sum(1 for _ in t263_referees.sightings(root)):
        raise ValueError("这份存档里没有裁判名字，大考不能跑")
    restore_technical_database(
        source, root / "zucai.db", root / ROWS, release=release, transfers=False
    )
    # The daily run may go on without the transfer list. An exam that has one may not.
    if (root / t263_transfers.MANIFEST).exists():
        t263_transfers.stage(root, release=release)
    source.unlink()


def _limited(error):
    # The technical reader wraps the innermost Release error with the shard name.
    while error:
        if isinstance(error, GitHubRateLimited):
            return True
        error = error.__cause__
    return False


def guarded_restore(archive, destination):
    """Budget a third cold restore on top of the two reserved for the daily chain."""
    reserve = restore_reserve(json.loads((archive / ROWS).read_bytes()), {})
    os.environ["ZUCAI_GITHUB_RESERVE"] = str(reserve)
    waited = attempts = 0
    while True:
        started = time.time()
        before = quota("还原前")
        waited += max(0, time.time() - started)
        if waited >= 7200:
            raise RuntimeError("等待 GitHub 余量已满 2 小时")
        if before and before[0] >= reserve + reserve // 2:
            attempts += 1
            api = GitHubApi(wait_for_quota=False, share_usage=False)
            api.quota["core"] = before
            try:
                with TemporaryDirectory(dir=destination.parent) as temp:
                    root = Path(temp) / "data"
                    _restore(archive, root, ReleaseStore(api=api))
                    root.rename(destination)
                return
            except (ValueError, OSError, RuntimeError) as exc:
                if not _limited(exc):
                    raise
                if attempts == 3:
                    raise RuntimeError("还原碰到 GitHub 预留底线，重来两次仍不足") from exc
            finally:
                after = quota("还原后")
            # A failed check must not turn into a spin, even for a stale reset time.
            before = after
        delay = before[1] + 1 - time.time() if before else 180
        if delay <= 0:
            delay = 180
        delay = min(delay, 7200 - waited)
        LOG.info("给每日两次还原预留 %d 次，等待 %.1f 秒", reserve, delay)
        time.sleep(delay)
        waited += delay
        if waited >= 7200:
            raise RuntimeError("等待 GitHub 余量已满 2 小时")


# Workflow entry point. Each job gets a fresh workspace and only the same run's artifacts.
TRANSFER = Path("transfer")
CHECKPOINT = TRANSFER / "checkpoint"
LOCKED = TRANSFER / "locked"
DB = Path("data/zucai.db")
ARCHIVE = Path("archive")
DATABASE_PACK = Path("bundle/database.tar.zst")
PART = Path("part")
PRIOR = Path("prior")


def groups(weeks, width):
    """Use the minimum number of contiguous parts, preferring month boundaries."""
    if not weeks:
        raise ValueError("回放窗口无可分的周")
    width = width or len(weeks)
    left = 0
    while left < len(weeks):
        end = min(len(weeks), left + width)
        if end < len(weeks):
            remaining = (len(weeks) - end + width - 1) // width
            earliest = max(left + 1, len(weeks) - remaining * width)
            end = next(
                (i for i in range(end, earliest - 1, -1) if weeks[i][:7] != weeks[i - 1][:7]), end
            )
        yield left + 1, end - left
        left = end


def plan(windows, widths):
    from zucai.predict.goal_pricing.t164_replay import TEAM_ABLATIONS

    selection, comparison = windows
    detail, ablation, holdout = widths
    tasks = []

    def add(phase, weeks, width, feature=None):
        for start, count in groups(weeks, width):
            key = f"{feature or phase}-{start}"
            task = dict(id=key, phase=phase, first_week=start, weeks=count)
            if feature:
                task["feature"] = feature
            tasks.append(task)

    add("selection-data", selection, detail)
    for feature in TEAM_ABLATIONS:
        add("ablation", comparison, ablation, feature)
    add("holdout", comparison, holdout)
    if len(tasks) > 256:
        raise ValueError("超过 GitHub 矩阵上限 256 份，请调大每份周数")
    return tasks


def validate(options):
    from zucai.predict.goal_pricing.t164_replay import trial_ranges

    trial = trial_ranges(options["trial_weeks"], options["version"])
    if not trial and options["stop_first"]:
        raise ValueError("真跑不能故意停下分片")
    if not trial and not re.fullmatch(r"t164-v[1-9]\d*", options["version"]):
        raise ValueError("须指定完整版编号")
    if not trial and (options["version"] == "t164-v99" or not options.get("readiness", "").strip()):
        raise ValueError("真跑须填正式版本（t164-v99 只给试跑）和数据前提回执")
    if not re.fullmatch(r"[1-9]\d*,\d+,[1-9]\d*", options["sizes"]):
        raise ValueError("每份周数应为 选参明细,去掉一样,留出，如 4,0,2")
    if not 1 <= int(options["leg_minutes"]) <= 330:
        raise ValueError("每棒限时须为 1 到 330 分钟")


def _output(name, value):
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as stream:
        stream.write(f"{name}={value}\n")


def _obtain_database(job, first):
    # The first round of shards must never stampede the Release API. Later retries are serial.
    if job in ("shard", "finish") and DATABASE_PACK.exists():
        unpack(DATABASE_PACK, DB.parent)
    else:
        if first:
            raise ValueError("首轮缺少整库附件，请只重跑失败的任务，串行还原")
        guarded_restore(ARCHIVE, DB.parent)


def _work(job, options, part, attempt, name):
    from zucai.predict.goal_pricing.t164_replay import T157_SELECTION_SHA, read_lock, run

    commit = options["data_commit"]
    t157 = TRANSFER / "t157-selection.json"
    receipt = TRANSFER / "reconstruction.json"
    readiness = TRANSFER / "readiness.json"
    if job == "select1":
        TRANSFER.mkdir()
        shutil.copyfile("old/acceptance/2026-12-06-t157/selection.json", t157)
        if options["readiness"]:
            readiness.write_bytes(options["readiness"].encode())
    if sha256(t157) != T157_SELECTION_SHA:
        raise ValueError("T157 选参 SHA 不符")
    if options["readiness"] and readiness.read_bytes() != options["readiness"].encode():
        raise ValueError("数据前提回执与派发时不同")
    if job in ("restore", "shard", "finish"):
        read_lock(LOCKED)
    # The first round of shards runs in the same attempt as the restore, whichever that is.
    first = job == "shard" and str(attempt) == os.environ["RESTORE_ATTEMPT"]
    if first and part["id"] == options["stop_first"]:
        raise ValueError(f"试跑按要求第一次停下 {part['id']}")
    _obtain_database(job, first)
    if job == "select1":
        write_reconstruction(DB, ARCHIVE, commit, receipt)
    args = dict(
        data_commit=commit,
        source_pr=options["source_pr"],
        t157_selection=t157,
        reconstruction=receipt,
        version=options["version"],
        as_of=options["as_of"],
        readiness=readiness if options["readiness"] else None,
        trial_weeks=options["trial_weeks"],
        job_id=name,
    )
    if job.startswith("select"):
        run(DB, ARCHIVE, LOCKED, phase="select", checkpoint=CHECKPOINT, **args)
    elif job == "restore":
        windows = run(DB, ARCHIVE, None, phase="plan", locked=LOCKED, checkpoint=CHECKPOINT, **args)
        tasks = plan(windows, list(map(int, options["sizes"].split(","))))
        if options["stop_first"] and options["stop_first"] not in {t["id"] for t in tasks}:
            raise ValueError("试跑指定的停机分片不在计划中")
        (TRANSFER / "plan.json").write_text(json.dumps(tasks), encoding="utf-8")
        DATABASE_PACK.parent.mkdir()
        pack(DB.parent, DATABASE_PACK)
        _output("matrix", json.dumps({"include": tasks}, separators=(",", ":")))
    else:
        tasks = json.loads((TRANSFER / "plan.json").read_bytes())
        parts = sorted(PRIOR.glob("t245-part-*-try-*"))
        if job == "shard":
            if part not in tasks:
                raise ValueError("本份与拆分清单不符")
            PART.mkdir()
            shutil.copyfile(CHECKPOINT / "input.json", PART / "input.json")
            work = {k: v for k, v in part.items() if k != "id"}
            run(DB, ARCHIVE, None, locked=LOCKED, checkpoint=PART, parts=parts, **work, **args)
        else:
            for task in tasks:
                prefix = f"t245-part-{task['id']}-try-"
                if not any(path.name.startswith(prefix) for path in parts):
                    raise ValueError(f"缺少分片 {task['id']}")
            run(
                DB,
                ARCHIVE,
                Path("report"),
                strict=True,
                locked=LOCKED,
                checkpoint=CHECKPOINT,
                parts=parts,
                **args,
            )


def _monitor(command, deadline, peaks):
    """Only the parent's own timeout is a relay handoff. Never mask a child exit code."""
    from zucai.predict.goal_pricing.t164_replay import resources, update_resources
    from zucai.run_resources import _stop, _terminate_with_worker

    # A cancellation must unwind the monitor and stop the whole leg, not request a handoff.
    with _terminate_with_worker(), subprocess.Popen(command, start_new_session=True) as child:
        try:
            while True:
                update_resources(peaks, resources("."))
                remaining = deadline - time.time()
                if remaining <= 0:
                    if child.poll() is not None:
                        break
                    return False
                try:
                    child.wait(timeout=min(remaining, 2))
                    break
                except subprocess.TimeoutExpired:
                    pass
            if child.returncode:
                raise subprocess.CalledProcessError(child.returncode, command)
        finally:
            if child.returncode != 0:
                _stop(child, ())  # All fits belong to this worker's process group.
    return True


def _progress():
    return sum(
        1
        for phase in ("_base_week", "_candidate_week")
        for _ in (CHECKPOINT / phase).glob("*/*.json")
    )


def _relay(job, completed, progress):
    if not completed and _progress() <= progress:
        raise RuntimeError("限时太短，本棒没有新增一周结果")
    if not completed and job == "select9":
        raise RuntimeError("九棒已用完，选参仍未锁定")
    _output("done", str(completed).lower())


def _instructions():
    from numpy._core._multiarray_umath import __cpu_features__
    from threadpoolctl import threadpool_info

    blas = [x.get("architecture") for x in threadpool_info() if x["internal_api"] == "openblas"]
    features = {k: __cpu_features__.get(k) for k in ("X86_V4", "AVX512_ICL", "AVX512_SPR")}
    LOG.info("OpenBLAS 实际架构 %s，NumPy 实际启用 %s", blas, features)
    if not blas or set(blas) != {"Haswell"} or any(v is not False for v in features.values()):
        raise ValueError("回放的两个指令集开关没有生效")


def workflow(worker):
    from zucai.predict.goal_pricing.t164_replay import Checkpoint, machine, update_resources

    job = os.environ["GITHUB_JOB"]
    options = {"readiness": "", "trial_weeks": "", "stop_first": ""} | json.loads(
        os.environ["REPLAY_INPUTS"]
    )
    attempt = int(os.environ["GITHUB_RUN_ATTEMPT"])
    part = json.loads(os.environ.get("REPLAY_PART", "{}"))
    name = f"{part.get('id', job)}-try-{attempt}"
    if worker:
        _work(job, options, part, attempt, name)
        return
    validate(options)
    LOG.info("回放环境 %s", machine())
    _instructions()
    select = job.startswith("select")
    limit = int(options["leg_minutes"]) if select else 315
    deadline = int(os.environ["T245_STARTED"]) + limit * 60
    if deadline <= time.time():
        raise RuntimeError("限时太短，准备输入已到点")
    before = _progress()
    peaks = {}
    cp = PART if job == "shard" else CHECKPOINT
    try:
        completed = _monitor([sys.executable, "-m", __spec__.name, "--worker"], deadline, peaks)
    finally:
        # A killed writer may leave an uncommitted temporary file; never publish it.
        if select:
            for scratch in TRANSFER.glob("goal-pricing-t164-*"):
                shutil.rmtree(scratch)
        if cp.is_dir():
            for scratch in cp.rglob("write-*"):
                if scratch.is_dir():
                    shutil.rmtree(scratch)
        path = cp / "receipts" / f"{name}.json"
        if path.is_file():
            record = json.loads(path.read_bytes())
            update_resources(record, peaks)
            Checkpoint.save(path, record)
            LOG.info("本机资源 %s", {k: record[k] for k in peaks})
            if job == "shard":
                _output("partial", "true")
    if select:
        _relay(job, completed, before)
    elif not completed:
        raise RuntimeError(f"{name} 到点，请只重跑失败的任务")


def main():
    if sys.argv[1:] in (["--job"], ["--worker"]):
        workflow(sys.argv[1] == "--worker")
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--data-commit", required=True)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    write_reconstruction(args.db, args.archive, args.data_commit, args.out)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
