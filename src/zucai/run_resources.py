"""Local resource accounting for the sequential daily workers (Linux Actions)."""

import argparse
import logging
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

LOG = logging.getLogger(__name__)
GB = 10**9
CHILD_LIMIT = 11 * GB
PARENT_LIMIT = 3 * GB
MEMORY_EXIT = 86
RESTORE_SECONDS = 20 * 60
APIS_SECONDS = 180 * 60
HEADER = (
    "\n|阶段|用时（秒）|内存峰值 GB|开始剩余 GB|结束剩余 GB|结果|\n|---|---:|---:|---:|---:|---|\n"
)


class MemoryExceeded(RuntimeError):
    pass


def _peak():
    try:
        import resource
    except ImportError:
        return 0
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)


def _existing_processes():
    """Some Linux kernels omit the per-thread children files."""
    if (
        not sys.platform.startswith("linux")
        or Path(f"/proc/self/task/{os.getpid()}/children").exists()
    ):
        return None
    return set(os.listdir("/proc"))


def _descendants(root, existing):
    if existing is None:
        pending = [root]
        seen = set()
        while pending:
            pid = pending.pop()
            if pid in seen:
                continue
            seen.add(pid)
            yield pid
            try:
                tasks = os.listdir(f"/proc/{pid}/task")
            except OSError:
                continue
            for thread in tasks:
                try:
                    raw = Path(f"/proc/{pid}/task/{thread}/children").read_bytes()
                    pending.extend(map(int, raw.split()))
                except OSError:
                    continue
        return

    # A pre-existing process cannot be a child of a worker just started.
    # Forget exited PIDs, and look up parentage only for new processes. This
    # avoids reading thousands of unrelated stat files on a busy runner.
    live = set(os.listdir("/proc"))
    existing.intersection_update(live)
    children = {}
    for name in live - existing:
        if name.isdecimal():
            try:
                fields = Path(f"/proc/{name}/stat").read_bytes().rsplit(b") ", 1)[1].split()
                children.setdefault(int(fields[1]), []).append(int(name))
            except (OSError, IndexError, ValueError):
                continue
    pending = [root]
    while pending:
        pid = pending.pop()
        yield pid
        pending.extend(children.pop(pid, ()))


def _tree(root, existing):
    """Sum resident pages for all descendants, including those in other sessions."""
    if not sys.platform.startswith("linux"):
        return {root: 0}
    page = os.sysconf("SC_PAGE_SIZE")
    result = {}
    for pid in _descendants(root, existing):
        try:
            resident = Path(f"/proc/{pid}/statm").read_bytes().split()[1]
            result[pid] = int(resident) * page
        except (OSError, IndexError, ValueError):
            continue
    return result


def _stop(process, tree):
    if os.name == "posix":
        # The worker owns a new session. Never signal our runner's group.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        for pid in tree:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    else:
        process.kill()
    process.wait()


def _record(label, start, free, peak, result, *, seconds=None, limit=None):
    elapsed = time.monotonic() - start
    alerts = []
    if seconds and elapsed > seconds * 0.7:
        alerts.append("用时超过时限的 70%")
    if limit and peak > limit * 0.7:
        alerts.append("内存超过上限的 70%")
    if alerts:
        result += " ⚠ " + "、".join(alerts)
        LOG.warning("资源提醒 %s %s", label, result)
    remaining = shutil.disk_usage(".").free
    row = f"|{label}|{elapsed:.3f}|{peak / GB:.3f}|{free / GB:.2f}|{remaining / GB:.2f}|{result}|\n"
    LOG.info("资源记录 %s", row.strip())
    try:
        if log := os.getenv("ZUCAI_RESOURCE_LOG"):
            with open(log, "a", encoding="utf-8") as f:
                f.write(row)
    except OSError:
        LOG.warning("资源提醒 无法写入资源记录，详见日志", exc_info=True)


@contextmanager
def local_summary(directory, state):
    """An offline run without an Actions log still gets a single table at the end."""
    if not state or not os.getenv("GITHUB_STEP_SUMMARY") or os.getenv("ZUCAI_RESOURCE_LOG"):
        yield
        return
    os.environ["ZUCAI_RESOURCE_LOG"] = str(Path(directory) / "resources.md")
    try:
        yield
    finally:
        try:
            summarize(state if (Path(state) / "technical").exists() else None)
        finally:
            del os.environ["ZUCAI_RESOURCE_LOG"]


@contextmanager
def measure(label, *, seconds=None, limit=None):
    start = time.monotonic()
    free = shutil.disk_usage(".").free
    result = "完成"
    try:
        yield
    except BaseException:
        result = "失败"
        raise
    finally:
        _record(label, start, free, _peak(), result, limit=limit, seconds=seconds)


@contextmanager
def _worker_slot():
    # All model supervisors in the same job use one slot. Even if optional stages
    # are launched together in future they cannot each spend the 11 GB allowance.
    log = os.getenv("ZUCAI_RESOURCE_LOG")
    if not log or not sys.platform.startswith("linux"):
        yield
        return
    import fcntl

    with open(log + ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


@contextmanager
def _terminate_with_worker():
    # GNU timeout also wraps optional stages. Unwind the supervisor on TERM
    # so a long-running worker in its own session cannot outlive its stage.
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    previous = signal.signal(signal.SIGTERM, _terminated)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, previous)


def supervise(command, label, *, timeout, limit=CHILD_LIMIT, env=None, warn_seconds=None):
    """Bound a single worker tree. Its failure must not kill the fallback controller."""
    start = time.monotonic()
    free = shutil.disk_usage(".").free
    peak = 0
    result = "失败"
    try:
        with _worker_slot(), _terminate_with_worker():
            existing = _existing_processes()
            process = subprocess.Popen(command, env=env, start_new_session=True)
            tree = {}
            try:
                while process.poll() is None:
                    sampled = time.monotonic()
                    tree = _tree(process.pid, existing)
                    peak = max(peak, sum(tree.values()))
                    if peak > limit:
                        result = "内存超过上限"
                        raise MemoryExceeded(f"{label} 内存超过上限 {limit} 字节")
                    remaining = timeout - (time.monotonic() - start)
                    if remaining <= 0:
                        result = "超时"
                        raise subprocess.TimeoutExpired(command, timeout)
                    try:
                        interval = max(0.01, sampled + 0.1 - time.monotonic())
                        process.wait(timeout=min(remaining, interval))
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if process.poll() is None:
                    _stop(process, tree)
            if process.returncode:
                raise subprocess.CalledProcessError(process.returncode, command)
            result = "完成"
    finally:
        _record(label, start, free, peak, result, seconds=warn_seconds, limit=limit)


def summarize(state=None):
    log = os.getenv("ZUCAI_RESOURCE_LOG")
    rows = Path(log).read_text(encoding="utf-8") if log and Path(log).exists() else ""
    note = ""
    if state is not None:
        from zucai.job_technical import final_check

        note = final_check(state)
        LOG.info("%s", note)
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as output:
            output.write(HEADER + rows + "\n" + note + "\n")


def _terminated(signum, frame):
    raise SystemExit(128 + signum)


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", action="store_true")
    parser.add_argument("--state", type=Path)
    parser.add_argument("--stage")
    parser.add_argument("--seconds", type=float, default=APIS_SECONDS)
    parser.add_argument("--collection", action="store_true")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.summary:
        summarize(args.state)
        return 0
    if not args.stage or not args.command or args.command[0] != "--":
        parser.error("需要 --stage 阶段 -- 命令")
    try:
        with measure(args.stage + "监护进程", limit=PARENT_LIMIT):
            supervise(
                args.command[1:],
                args.stage,
                timeout=args.seconds,
                warn_seconds=APIS_SECONDS if args.collection else None,
            )
    except MemoryExceeded:
        return MEMORY_EXIT
    except subprocess.TimeoutExpired:
        return 124
    except subprocess.CalledProcessError as exc:
        return exc.returncode if exc.returncode > 0 else 128 - exc.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
