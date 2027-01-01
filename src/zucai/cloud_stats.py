"""Actions entry point for isolated technical-data backfill and daily observations."""

import argparse
import json
import logging
import os
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path

from zucai.cloud_feeds import restore_feeds
from zucai.stats_batch import collect_batch
from zucai.stats_batch_policy import confirmed_fixture_charge
from zucai.stats_failures import REASON_CODES, reason_code
from zucai.stats_release import ReleaseStore, validate_name, write_release_summary
from zucai.stats_schedule import plan
from zucai.stats_scope import DETAILS, read_directory, use_directory
from zucai.stats_tail import (
    STOP_LABELS,
    TailBudget,
    actions_client,
    publish_feed_checkpoint,
    queue_waiting,
    summarize_checkpoint,
)

LOG = logging.getLogger(__name__)


def write_outputs(report):
    """Each workflow step retains its own safe status even after another source runs."""
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    status = report.get("status")
    if status not in ("complete", "partial", "failure"):
        status = "failure"
    codes = list(
        dict.fromkeys(
            code if isinstance(code, str) and code in REASON_CODES else "COLLECTION_FAILED"
            for code in report.get("reason_codes", [])
        )
    )
    if status != "complete" and not codes:
        codes = ["COLLECTION_FAILED"]
    with Path(path).open("a", encoding="utf-8") as output:
        output.write(f"status={status}\nreason_codes={json.dumps(codes)}\n")


def require_actions(mode):
    event = os.environ.get("GITHUB_EVENT_NAME")
    allowed = {
        "daily": {"workflow_dispatch", "schedule"},
        "backfill": {"workflow_dispatch"},
        "tail": {"workflow_run", "workflow_dispatch"},
    }
    if os.environ.get("GITHUB_ACTIONS") != "true" or event not in allowed[mode]:
        raise ValueError("技术采集仅允许 Actions；历史回填只允许 workflow_dispatch")


def write_summary(report):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return

    def cell(value):
        return str(value).replace("|", "\\|").replace("\n", " ").replace("\r", " ")

    with Path(path).open("a", encoding="utf-8") as output:
        output.write("\n## 技术数据采集\n\n")
        output.write(
            f"状态：{cell(report['status'])}；API 请求 {report['requests']}；"
            f"fd 文件 {report.get('downloaded_files', 0)}；新增行 {report.get('inserted', 0)}；"
            f"剩余配额 {report.get('remaining_quota', '未知')}。\n\n"
        )
        if corrections := report.get("team_corrections"):
            output.write(f"换队已改 {cell('、'.join(corrections['changed']) or '无')}。\n\n")
            for key, reason in corrections["skipped"].items():
                output.write(f"- {cell(key)} 跳过，{cell(reason)}\n")
        if skipped := report.get("context_batch_pages_skipped"):
            output.write(f"比赛信息刷新跳过 API-Football 批量原件 {skipped} 页。\n\n")
        if report.get("mode") == "tail":
            stopped = STOP_LABELS.get(report.get("tail_stop"), "本轮已结束")
            if report.get("tail_stop") == "halves_reserve":
                stopped = "半场统计已为其他任务预留 2,500 次额度"
            output.write(
                f"已保存 {report.get('checkpoints_committed', 0)} 批，"
                f"完成 {report.get('saved_fixtures', 0)} 场，"
                f"已保存请求计数 {report.get('saved_requests', 0)} 次。"
                f"结束状态：{stopped}。\n\n"
            )
            if halves := report.get("half_statistics"):
                output.write(
                    f"上下半场统计：这一趟问 {halves['requests']} 场，有数 {halves['ok']}，"
                    f"还剩 {halves['remaining']} 场。\n\n"
                )
            if again := report.get("half_reread"):
                output.write(
                    f"上下半场统计拿原件重读：有数 {again.get('ok', 0)} 场，"
                    f"照旧不用 {again.get('refused', 0)} 场，"
                    f"没读到 {again.get('unread', 0)} 场。\n\n"
                )
        if (periods := report.get("period_relabel")) and not report.get("archive_failed"):
            by_status = periods["updated_by_status"]
            output.write(
                f"技术数据时段重标 {periods['updated_matches']} 场、{periods['updated_rows']} 行"
                f"（FT {by_status['FT']}、AET {by_status['AET']}、PEN {by_status['PEN']}）。"
                f"原件待核 {periods['audited_matches']} 场，明细见技术采集审计。\n\n"
            )
        if people := report.get("people"):
            output.write(
                f"球队资料覆盖 {people['teams_in_scope']} 支；请求 {people['requests']}；"
                f"取得 {people['ok']}，空 {people['empty']}，分页受限 {people['partial']}，"
                f"失败 {people['error']}。\n\n"
            )
        output.write(
            "| 赛事 | 季 | 端点 | 范围 | 应取 | 已取 | 有效 | 空值 | 失败 | 未支持 | 拒绝行 |\n"
        )
        output.write("|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|\n")
        for row in report.get("coverage", {}).get("rows", []):
            fields = (
                "league",
                "season",
                "endpoint",
                "phase",
                "expected",
                "fetched",
                "valid",
                "null",
                "failed",
                "unsupported",
            )
            output.write(
                "| "
                + " | ".join(cell(row[key]) for key in fields)
                + f" | {row.get('rejected_rows', 0)} |\n"
            )
        output.write(
            "\n索引按页、fd 按文件、逐场端点按已链接比赛计数；拒绝行单列，空字段保留 null。\n"
        )
        injuries = report.get("coverage", {}).get("injuries")
        if injuries is not None:
            output.write(
                "\n伤停存储：captured "
                + cell(injuries["captured_rows"])
                + "；backfilled "
                + cell(injuries["backfilled_rows"])
                + "；已关联 / 总行数 "
                + cell(injuries["linked_rows"])
                + " / "
                + cell(injuries["total_rows"])
                + "；关联率 "
                + cell(injuries["linkage_rate"])
                + "（空集为缺失；不进入正式预测）。\n"
            )
        errors = (
            [
                "技术统计采集原因码：" + (code if code in REASON_CODES else "COLLECTION_FAILED")
                for code in report["reason_codes"]
            ]
            if report.get("reason_codes")
            else report.get("errors", [])
        )
        for error in errors:
            output.write("\n- " + cell(error) + "\n")
    write_release_summary(report.get("release_usage"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("backfill", "daily", "tail"))
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--db", type=Path, default=Path("data/zucai.db"))
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--leagues")
    parser.add_argument("--seasons")
    parser.add_argument("--endpoints")
    parser.add_argument("--max-requests", type=int)
    parser.add_argument("--phase", choices=("recent",))
    parser.add_argument("--resume", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args(argv)
    release = None
    directories = ExitStack()
    try:
        require_actions(args.command)
        validate_name(args.run_id)
        if args.phase and args.command != "daily":
            raise ValueError("--phase recent 仅用于 daily")
        maximum = (
            args.max_requests
            if args.max_requests is not None
            else (300 if args.command == "daily" else 7000)
        )
        if not 1 <= maximum <= 7000:
            raise ValueError("max_requests 必须为 1–7000")
        now = datetime.now(UTC)
        defaults = {
            "daily": "statistics,events,lineups,players,injuries",
            "tail": "statistics,events,lineups,players",
        }
        endpoints = args.endpoints or defaults.get(args.command)
        root = args.db.parent if args.db.exists() else args.archive
        directories.enter_context(use_directory(read_directory(root)))
        selection = plan(args.leagues, args.seasons, endpoints, now)
        if args.command == "daily" and "index" in selection["endpoints"]:
            raise ValueError("daily 不额外请求索引页；fd 只复用本次已下载文件")
        budget = None
        if args.command == "tail":
            if not set(selection["endpoints"]) <= set(defaults["tail"].split(",")):
                raise ValueError("tail 仅采历史单场技术端点")
            client = actions_client()
            run_id = int(os.environ.get("GITHUB_RUN_ID", "0"))
            started = int(os.environ.get("ZUCAI_STATS_TAIL_STARTED", int(now.timestamp())))
            budget = TailBudget(
                datetime.fromtimestamp(started, UTC), lambda: queue_waiting(client, run_id)
            )
            if budget.queue_stop() == "queued":
                # The run behind can do all of this. Unpacking first would hold it up for nothing.
                report = {
                    "status": "complete",
                    "requests": 0,
                    "mode": "tail",
                    "tail_stop": "queued",
                }
                write_outputs(report)
                write_summary(report)
                LOG.info("技术数据没有开始：%s", STOP_LABELS["queued"])
                return 0
        if not args.db.exists():
            restore_feeds(args.archive, args.db)
        release = ReleaseStore()
        charge = (
            confirmed_fixture_charge()
            if args.command != "backfill" and not set(DETAILS).isdisjoint(selection["endpoints"])
            else None
        )
        if args.command == "tail" and os.environ.get("GITHUB_REF") == "refs/heads/main":
            from zucai.identity_retry import retry_before_stats
            from zucai.reschedule_replay import replay_before_stats
            from zucai.season_refresh import refresh_before_stats

            refresh_before_stats(
                args.db,
                args.archive,
                args.run_id,
                budget,
                _publish_refresh,
                now=lambda: datetime.now(UTC),
            )
            # The adopted checkpoint may already contain next season.
            directories.enter_context(use_directory(read_directory(args.db.parent)))
            selection = plan(args.leagues, args.seasons, endpoints, now)
            retry_before_stats(
                args.db,
                args.archive,
                args.run_id,
                budget,
                _publish_identity_retry,
                now=lambda: datetime.now(UTC),
            )
            replay_before_stats(
                args.db,
                args.archive,
                args.run_id,
                budget,
                _publish_reschedule,
                now=lambda: datetime.now(UTC),
                release=release,
            )
        from zucai.team_corrections import read_decisions

        report = collect_batch(
            args.db,
            args.archive,
            selection,
            release=release,
            run_id=args.run_id,
            now=now,
            daily=args.command in {"daily", "tail"},
            team_corrections=read_decisions()
            if args.command in {"daily", "tail"}
            and os.environ.get("GITHUB_REF") == "refs/heads/main"
            else (),
            phase="tail" if args.command == "tail" else args.phase,
            tail_budget=budget,
            include_people=args.command == "tail"
            and not (args.leagues or args.seasons or args.endpoints),
            resume=args.resume,
            max_requests=maximum,
            import_lineups=(
                args.command in {"daily", "tail"}
                and selection["endpoints"] != ["fd"]
                and os.environ.get("GITHUB_REF") == "refs/heads/main"
            ),
            **({"publish_checkpoint": _publish_tail} if args.command == "tail" else {}),
            **({"fixture_batch_charge": charge} if charge is not None else {}),
        )
        write_outputs(report)
        write_summary(report)
        LOG.info(
            "技术数据 %s：请求 %s，新增 %s",
            report["status"],
            report["requests"],
            report["inserted"],
        )
        return int(report.get("archive_failed", False))
    except (ValueError, OSError) as exc:
        code = reason_code(exc)
        write_outputs({"status": "failure", "reason_codes": [code]})
        LOG.error("技术数据启动或归档失败，原因码：%s", code)
        return 1
    finally:
        directories.close()
        if release is not None:
            release.session.close()


def _publish_refresh(archive):
    publisher = Path(__file__).resolve().parents[2] / "scripts/publish-football-feeds.sh"
    publish_feed_checkpoint(archive, {"checkpoint": "season-refresh"}, publisher=publisher)


def _publish_identity_retry(archive):
    publisher = Path(__file__).resolve().parents[2] / "scripts/publish-football-feeds.sh"
    publish_feed_checkpoint(archive, {"checkpoint": "identity-retry"}, publisher=publisher)


def _publish_reschedule(archive):
    publisher = Path(__file__).resolve().parents[2] / "scripts/publish-football-feeds.sh"
    publish_feed_checkpoint(archive, {"checkpoint": "reschedule-replay"}, publisher=publisher)


def _publish_tail(archive, receipt):
    publisher = Path(__file__).resolve().parents[2] / "scripts/publish-football-feeds.sh"
    publish_feed_checkpoint(archive, receipt, publisher=publisher)
    summarize_checkpoint(receipt)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
