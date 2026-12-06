"""Admission and stop rules for the separate post-digest stats run."""

import argparse
import json
import os
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from zucai.watchdog import GATE_RUN_TITLE, SLOTS, GitHub, _manual_daily

QUEUE_STATES = ("queued", "pending", "requested", "waiting")
WORKFLOWS = ("football-feeds.yml", "football-stats-tail.yml")
CHECKPOINT_REQUESTS = 50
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
            return self._queue_stop()
        return None

    def _queue_stop(self):
        try:
            return "queued" if self.waiting() else None
        except (OSError, ValueError, KeyError, TypeError):
            return "queue_unavailable"

    def before_batch(self, now, remaining):
        return self.check(now, 0, remaining, poll_queue=False) or self._queue_stop()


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("admit",))
    parser.parse_args()
    allowed = False
    try:
        if os.environ.get("GITHUB_EVENT_NAME") != "workflow_run":
            raise ValueError("补采只能由整条每日链结束后触发")
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
        client = actions_client()
        now = datetime.now(UTC)
        allowed = (
            next_daily(now) - now > timedelta(minutes=20)
            and daily_source(client, event)
            and not queue_waiting(client, int(os.environ["GITHUB_RUN_ID"]))
        )
    except (OSError, ValueError, KeyError, TypeError):
        print("无法核实每日链或排队状态，未安排补采。")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as stream:
        stream.write(f"allowed={str(allowed).lower()}\n")


if __name__ == "__main__":
    main()
