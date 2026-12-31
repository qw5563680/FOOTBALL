"""Admission and stop rules for the separate post-digest stats run."""

import argparse
import json
import os
import re
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from zucai.watchdog import GATE_RUN_TITLE, SLOTS, GitHub, _manual_daily

QUEUE_STATES = ("queued", "pending", "requested", "waiting")
WORKFLOWS = ("football-feeds.yml", "football-stats-tail.yml")
BOT = "github-actions[bot]"
ADMISSION_MARKER = "Record accepted tail admission"
DISPATCH_WAIT = 600
POLL_INTERVAL = 15
CHECKPOINT_REQUESTS = 600
# Unpacking takes 13 to 17 minutes and questions stop 20 minutes before the next daily slot.
# A tail admitted later than this asks next to nothing and only keeps other writers waiting.
ADMISSION_MARGIN = timedelta(minutes=40)
CHECKPOINT_INTERVAL = timedelta(minutes=15)
STOP_LABELS = {
    "next_daily": "距下一班不到 20 分钟",
    "elapsed": "已跑满 240 分钟",
    "reserve": "当天剩余额度不足 1,000 次",
    "queued": "有其他数据写入在排队",
    "queue_unavailable": "无法核实排队状态",
    "quota": "达到现有配额或请求上限",
    "rate_limited": "收到限流信号",
    "collection_failed": "采集失败",
    "archive_failed": "归档失败，补采结果尚未提交",
}


class TailPaused(ValueError):
    """The next request must wait for a later backfill run."""


def next_daily(now):
    now = now.astimezone(UTC)
    daily = [now.replace(hour=hour, minute=40, second=0, microsecond=0) for hour in SLOTS]
    return next((slot for slot in daily if slot > now), daily[0] + timedelta(days=1))


class TailBudget:
    def __init__(self, started, waiting):
        self.deadline = next_daily(started) - timedelta(minutes=20)
        self.elapsed = started + timedelta(minutes=240)
        self.waiting = waiting
        self.last_queue_check = None

    def check(self, now, count, remaining, *, poll_queue=True):
        if now >= self.deadline:
            return "next_daily"
        if now >= self.elapsed:
            return "elapsed"
        if remaining < 1_000:
            return "reserve"
        if poll_queue and (self.last_queue_check is None or count >= self.last_queue_check + 50):
            self.last_queue_check = count
            return self.queue_stop()
        return None

    def queue_stop(self):
        """Probe the writer queue without applying time or quota limits."""
        try:
            return "queued" if self.waiting() else None
        except (OSError, ValueError, KeyError, TypeError):
            return "queue_unavailable"

    def before_batch(self, now, remaining, *, count=0):
        self.last_queue_check = count
        return self.check(now, count, remaining, poll_queue=False) or self.queue_stop()


def publish_feed_checkpoint(archive, receipt=None, *, publisher):
    """Push one checked feed snapshot while the tail still holds the writer lock."""
    archive = Path(archive).resolve()
    base = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=archive, text=True).strip()
    environment = {**os.environ, "PUBLISH_EXPECTED_BASE": base}
    if receipt is not None:
        environment["STATS_TAIL_CHECKPOINT"] = str(receipt["checkpoint"])
    proc = subprocess.run(["bash", str(Path(publisher).resolve())], cwd=archive, env=environment)
    if proc.returncode:
        raise OSError("补采检查点发布未确认成功")
    return base


def summarize_checkpoint(receipt):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    duration = time.monotonic() - receipt["started_at"]
    result = (
        f"补采保存第 {receipt['checkpoint']} 批，新增本批完成场次 {receipt['fixtures']}，"
        f"本批请求 {receipt['requests']}，保存耗时 {duration:.1f} 秒，"
        f"数据分支本批变更文件共 {receipt['changed_bytes']} 字节。"
        if receipt["requests"]
        else "补采本轮结束状态已发布，本次没有新增请求。"
    )
    try:
        with Path(path).open("a", encoding="utf-8") as output:
            output.write(f"\n{result}\n")
    except OSError:
        print("补采检查点已发布，但无法追加运行摘要。")


def queue_waiting(client, run_id):
    """Only workflows sharing the production write group affect this admission."""
    for workflow in WORKFLOWS:
        for status in QUEUE_STATES:
            path = f"{client.root}/workflows/{workflow}/runs"
            for page in range(1, 11):
                result = client.request(
                    path, query={"status": status, "per_page": 100, "page": page}
                )
                runs = result["workflow_runs"]
                if not isinstance(runs, list):
                    raise ValueError("GitHub 排队列表格式无效")
                if any(
                    int(run["id"]) != run_id
                    and not (
                        workflow == "football-feeds.yml"
                        and run.get("display_title") == GATE_RUN_TITLE
                    )
                    for run in runs
                ):
                    return True
                if len(runs) < 100 or page * 100 >= result["total_count"]:
                    break
            else:
                raise ValueError("GitHub 排队列表不完整")
    return False


def daily_source(client, payload):
    run = payload["workflow_run"]
    if (
        run["head_branch"] != "main"
        or run["status"] != "completed"
        or run["conclusion"] in {"cancelled", "skipped"}
        or run["event"] not in {"schedule", "workflow_dispatch"}
    ):
        return False
    jobs = client.listing(
        f"{client.root}/runs/{int(run['id'])}/attempts/{int(run['run_attempt'])}/jobs", "jobs"
    )
    # An early gate can succeed while skipping the whole chain, including digest.
    digest_ran = any(
        job.get("name") == "digest" and job.get("conclusion") in {"success", "failure"}
        for job in jobs
    )
    return digest_ran and (run["event"] == "schedule" or _manual_daily({"jobs": jobs}))


def actions_client():
    repository, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    if not repository or not token:
        raise ValueError("补采需要 GitHub 运行读取权限")
    return GitHub(repository, token)


def _dispatch_source(client, inputs, repository, *, monotonic, sleep):
    run_id, attempt = (inputs.get(key) for key in ("source_run_id", "source_run_attempt"))
    if not all(
        isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,19}", value)
        for value in (run_id, attempt)
    ):
        return None, "来源运行号或尝试次数无效", 0

    polls = 0
    try:
        workflow_id = client.request(client.workflow)["id"]
        path = f"{client.root}/runs/{run_id}/attempts/{attempt}"
        deadline = monotonic() + DISPATCH_WAIT
        while True:
            polls += 1
            run = client.request(path)
            if (
                run["id"] != int(run_id)
                or run["run_attempt"] != int(attempt)
                or run["workflow_id"] != workflow_id
                or run["repository"]["full_name"] != repository
                or run["head_repository"]["full_name"] != repository
                or run["head_branch"] != "main"
                or run["event"] != "workflow_dispatch"
                or run["actor"]["login"] != BOT
            ):
                return None, "来源不是本仓库 main 上由自带钥匙启动的每日工作流", polls
            remaining = deadline - monotonic()
            if run["status"] == "completed" and remaining >= 0:
                return run, None, polls
            if remaining < POLL_INTERVAL:
                if remaining > 0:
                    sleep(remaining)
                return None, "等待满 10 分钟，来源运行仍未结束", polls
            sleep(POLL_INTERVAL)
    except (OSError, ValueError, KeyError, TypeError):
        return None, "无法核实来源运行或指定尝试", polls


def _already_admitted(client, source):
    title = (
        f"Football technical data tail / source {source['id']} / attempt {source['run_attempt']}"
    )
    created = datetime.fromisoformat(source["created_at"])
    if created.tzinfo is None:
        raise ValueError("来源运行创建时间有缺失")
    tails = client.listing(
        f"{client.root}/workflows/football-stats-tail.yml/runs",
        "workflow_runs",
        branch="main",
        event="workflow_dispatch",
        created=f">={created.astimezone(UTC).isoformat()}",
    )
    for run in tails:
        if run["display_title"] != title:
            continue
        # Include every attempt of a tail run. Its rerun must not repeat an accepted admission.
        jobs = client.listing(f"{client.root}/runs/{int(run['id'])}/jobs", "jobs", filter="all")
        for job in jobs:
            if job["name"] != "admission":
                continue
            marker = next(
                (step for step in (job.get("steps") or []) if step["name"] == ADMISSION_MARKER),
                {},
            ).get("conclusion")
            if marker == "success":
                return True
            if job.get("conclusion") == "success" and marker != "skipped":
                raise ValueError("已完成的补采放行记录缺少明确的放行标记")
    return False


def admit(client, event_name, event, repository, run_id, *, clock, monotonic, sleep):
    """Apply the same daily and queue checks after verifying either handoff route."""
    polls = 0
    if event_name == "workflow_dispatch":
        source, reason, polls = _dispatch_source(
            client, event["inputs"], repository, monotonic=monotonic, sleep=sleep
        )
        if reason is not None:
            return False, reason, polls
    elif event_name == "workflow_run":
        source = event["workflow_run"]
        if source["head_repository"]["full_name"] != repository:
            return False, "来源运行不属于本仓库", polls
        if source["actor"]["login"] == BOT:
            return False, "自带钥匙启动的每日链由手动入口接续", polls
    else:
        return False, "补采只能由整条每日链结束后触发", polls

    try:
        now = clock()
        deadline = next_daily(now) - ADMISSION_MARGIN
        if now >= deadline:
            return False, "距下一班不超过 40 分钟", polls
        if not daily_source(client, {"workflow_run": source}):
            return False, "来源不是已跑过日报的整条每日链", polls
        if event_name == "workflow_dispatch" and _already_admitted(client, source):
            return False, "这一次来源尝试已放行过补采", polls
        if queue_waiting(client, run_id):
            return False, STOP_LABELS["queued"], polls
        if clock() >= deadline:
            return False, "距下一班不超过 40 分钟", polls
    except (OSError, ValueError, KeyError, TypeError):
        return False, "无法核实每日链或排队状态，未安排补采", polls
    return True, "已核实整条每日链完成，允许补采", polls


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("admit",))
    parser.parse_args()
    allowed, polls = False, 0
    event_name = os.environ.get("GITHUB_EVENT_NAME")
    try:
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
        allowed, reason, polls = admit(
            actions_client(),
            event_name,
            event,
            os.environ["GITHUB_REPOSITORY"],
            int(os.environ["GITHUB_RUN_ID"]),
            clock=lambda: datetime.now(UTC),
            monotonic=time.monotonic,
            sleep=time.sleep,
        )
    except (OSError, ValueError, KeyError, TypeError):
        reason = "无法核实每日链或排队状态，未安排补采"
    detail = f"补采放行检查：{reason}。"
    if event_name == "workflow_dispatch":
        detail += f"来源运行状态共查询 {polls} 次。"
    print(detail)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as stream:
            stream.write(detail + "\n")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as stream:
        stream.write(f"allowed={str(allowed).lower()}\n")


if __name__ == "__main__":
    main()
