"""T31 command boundary: offline replays, or one explicitly requested Actions index page."""

import logging
import os
from datetime import date
from pathlib import Path

LOG = logging.getLogger(__name__)


def add_stats_parser(sub):
    parser = sub.add_parser("stats", help="技术数据解析、存储与身份索引，不生成模型特征")
    commands = parser.add_subparsers(dest="stats_command", required=True)
    pregame = commands.add_parser("pregame-lineups", help="只采赛前首发到独立附件库")
    pregame.add_argument("--archive", type=Path, required=True)
    coverage = commands.add_parser("pregame-coverage", help="按北京日和赛事清点赛前首发")
    coverage.add_argument("--archive", type=Path, required=True)
    coverage.add_argument("--from", dest="start", type=date.fromisoformat, required=True)
    coverage.add_argument("--to", dest="end", type=date.fromisoformat, required=True)
    restore = commands.add_parser("restore-rows", help="从 Release 分片恢复全部技术数据历史行")
    restore.add_argument(
        "--db", type=Path, default=Path(os.environ.get("ZUCAI_DB", "data/zucai.db"))
    )
    restore.add_argument("--archive", type=Path, help="feeds 归档目录；默认读取数据库旁持久清单")
    restore.add_argument(
        "--release",
        help="仅恢复指定库的行分片，如 stats-raw-202612-2；默认恢复所有库",
    )
    restore.add_argument("--repository", help="GitHub owner/repo；默认 GITHUB_REPOSITORY")
    people = commands.add_parser("restore-people", help="单独恢复人员数据，供离线对照使用")
    people.add_argument("--db", type=Path, required=True, help="已经恢复的 feeds 数据库")
    people.add_argument("--archive", type=Path, help="核对同一份 feeds 归档；默认读数据库旁清单")
    assets = people.add_mutually_exclusive_group()
    assets.add_argument("--repository", help="GitHub owner/repo；默认 GITHUB_REPOSITORY")
    assets.add_argument("--shard-cache", type=Path, help="仅用目录中的已下载附件，不联网")
    periods = commands.add_parser("relabel-periods", help="从本地原件重标直连比赛的统计时段")
    periods.add_argument("--db", type=Path, required=True, help="已恢复技术行的隔离数据库副本")
    periods.add_argument("--raw-archives", type=Path, required=True, help="已下载的原件包目录")
    replay = commands.add_parser("replay-fd", help="按哈希清单离线重放已有 fd CSV，不请求网络")
    replay.add_argument("--db", type=Path, required=True)
    replay.add_argument(
        "--plan", type=Path, required=True, help="原件/sidecar哈希和真实捕获时间清单"
    )
    replay.add_argument("--leagues-file", type=Path)
    replay.add_argument("--aliases-file", type=Path)
    for command in ("migrate", "ingest-fd", "link", "ingest-apif", "ingest-injuries"):
        item = commands.add_parser(command)
        item.add_argument(
            "--db", type=Path, default=Path(os.environ.get("ZUCAI_DB", "data/zucai.db"))
        )
        if command == "migrate":
            continue
        item.add_argument("--raw-location", help="长期原件归档位置；不改变或上传原件")
        if command == "link":
            source = item.add_mutually_exclusive_group(required=True)
            source.add_argument("--raw-file", type=Path, help="已归档的 fixtures 原件（离线）")
            source.add_argument(
                "--fetch", action="store_true", help="仅 Actions 手动：请求一页索引原件"
            )
            item.add_argument("--league", type=int, required=True)
            item.add_argument("--season", type=int, required=True)
            item.add_argument("--aliases-file", type=Path)
        else:
            item.add_argument("--raw-file", type=Path, required=True)
            if command == "ingest-fd":
                item.add_argument("--div", required=True)
                item.add_argument("--season", required=True)
                item.add_argument("--leagues-file", type=Path)
                item.add_argument("--aliases-file", type=Path)
            elif command == "ingest-injuries":
                item.add_argument("--league", type=int, required=True)
                item.add_argument("--season", type=int, required=True)
                item.add_argument(
                    "--daily", action="store_true", help="已归档的日常原件；历史季页不能使用"
                )
            else:
                item.add_argument(
                    "--endpoint",
                    choices=("statistics", "statistics_half", "events", "lineups", "players"),
                    required=True,
                )
                item.add_argument(
                    "--fixture-file",
                    type=Path,
                    required=True,
                    help="含 fixture 状态/主客 ID 的已归档 fixtures 页",
                )


def fetch_index(database, *, league_id, season):
    from zucai.cloud_probe import require_probe_actions
    from zucai.sources.api_football import ApiFootball
    from zucai.sources.base import RawStore

    require_probe_actions()
    ApiFootball.index_scope(league_id=league_id, season=season)
    if not Path(database).is_file():
        raise ValueError("索引需要已有数据库")
    client = ApiFootball(
        store=RawStore(Path(database).parent / "raw"),
        quota_path=Path(database).parent / "state/api_football_quota.json",
    )
    try:
        return client.fetch_index_raw(league_id=league_id, season=season)
    finally:
        client.session.close()


def run_stats(args):
    from zucai.db import get_engine
    from zucai.sources.football_data import CONFIG_ROOT
    from zucai.stats_schema import migrate_stats
    from zucai.stats_storage import ingest_apif, ingest_fd, link_archive

    if args.stats_command == "pregame-coverage":
        from zucai.pregame_coverage import report

        print(report(args.archive, args.start, args.end))
        return
    if args.stats_command == "pregame-lineups":
        from zucai.pregame_lineups import run

        return run(args.archive)
    if args.stats_command == "replay-fd":
        from zucai.fd_stats_replay import replay_fd

        result = replay_fd(
            args.db, args.plan, leagues_path=args.leagues_file, aliases_path=args.aliases_file
        )
    elif args.stats_command == "restore-rows":
        from zucai.stats_release import ReleaseStore
        from zucai.stats_rows import restore_rows

        result = restore_rows(
            args.db, args.archive, release=ReleaseStore(args.repository), tag=args.release
        )
    elif args.stats_command == "restore-people":
        from zucai.stats_people_rows import restore_people_rows
        from zucai.stats_release import ReleaseStore

        if args.shard_cache is not None and not args.shard_cache.is_dir():
            raise ValueError("本地人员技术附件目录不存在")
        release = ReleaseStore(args.repository) if args.shard_cache is None else None
        result = restore_people_rows(
            args.db, args.archive, release=release, shard_cache=args.shard_cache
        )
    elif args.stats_command == "relabel-periods":
        from zucai.stats_archive import read_rows_manifest
        from zucai.stats_audit import AUDIT_FILE, write_audit
        from zucai.stats_cursor import CURSOR_FILE, load_cursor, save_cursor
        from zucai.stats_period_queue import period_inventory
        from zucai.stats_period_relabel import SavedRawArchives, relabel_periods

        manifest = read_rows_manifest(args.db)
        if not args.db.is_file() or not manifest or not args.raw_archives.is_dir():
            raise ValueError("重标需要已恢复技术行的数据库、其持久清单及本地原件包目录")
        cursor_path = args.db.parent / CURSOR_FILE
        cursor = load_cursor(cursor_path)
        before = period_inventory(args.db, cursor)
        relabel = relabel_periods(
            args.db,
            raw_archives=manifest.get("raw_archives", ()),
            release=SavedRawArchives(args.raw_archives),
            cursor=cursor,
        )
        if relabel.audit:
            write_audit(args.db.parent / AUDIT_FILE, relabel.audit)
        if relabel.changes and cursor["records"]:
            save_cursor(cursor_path, cursor)
        result = dict(relabel.summary, before=before, after=period_inventory(args.db, cursor))
    elif args.stats_command == "migrate":
        if not args.db.is_file():
            raise ValueError("技术数据迁移需要已有数据库")
        engine = get_engine(args.db)
        try:
            migrate_stats(engine)
        finally:
            engine.dispose()
        result = {"tables": 5}
    elif args.stats_command == "ingest-injuries":
        from zucai.injuries_storage import ingest_injuries

        result = ingest_injuries(
            args.db,
            args.raw_file,
            league_id=args.league,
            season=args.season,
            raw_location=args.raw_location,
            daily=args.daily,
        )
    elif args.stats_command == "ingest-fd":
        result = ingest_fd(
            args.db,
            args.raw_file,
            div=args.div,
            season=args.season,
            leagues_path=args.leagues_file,
            aliases_path=args.aliases_file,
            raw_location=args.raw_location,
        )
    elif args.stats_command == "link":
        path = (
            fetch_index(args.db, league_id=args.league, season=args.season)
            if args.fetch
            else args.raw_file
        )
        result = link_archive(
            args.db,
            path,
            league_id=args.league,
            season=args.season,
            aliases_path=args.aliases_file or CONFIG_ROOT / "team_aliases/api_football.json",
            raw_location=args.raw_location,
        )
    else:
        result = ingest_apif(
            args.db,
            args.raw_file,
            fixture_file=args.fixture_file,
            endpoint=args.endpoint,
            raw_location=args.raw_location,
        )
    LOG.info("技术数据 %s：%s", args.stats_command, result)
    return result
