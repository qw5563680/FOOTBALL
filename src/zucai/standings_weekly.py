"""Friday standings collection, offline comparison and a read-only daily notice."""

import argparse
import json
import logging
import os
import re
import sqlite3
from collections import Counter
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from zucai import cloud_standings_probe as probe
from zucai.cloud_feeds import MANIFEST, archive_info, restore_feeds
from zucai.predict.base import utc
from zucai.predict.goal_pricing import standings_check as check
from zucai.predict.goal_pricing.league_standings import (
    ADJUSTMENTS_PATH,
    ZONES_PATH,
    read_league_zones,
)
from zucai.predict.seasons import season_bounds, season_for
from zucai.sources.base import _atomic_write

WEEKLY = "scoreboard/standings/weekly.json"
CHECK = "scoreboard/standings/check.json"
CONFIGS = (ZONES_PATH, ADJUSTMENTS_PATH, check.EXCEPTIONS)
ALERTS = check.ISSUES | {check.STOPPED}
LOG = logging.getLogger(__name__)


def _read(path):
    return json.loads(path.read_bytes()) if path.is_file() else None


def _write(path, doc):
    header = {k: v for k, v in doc.items() if k != "seasons"}
    text = json.dumps(header, ensure_ascii=False)[:-1] + ', "seasons": [\n'
    text += ",\n".join(json.dumps(row, ensure_ascii=False) for row in doc["seasons"])
    path.parent.mkdir(exist_ok=True, parents=True)
    _atomic_write(path, (text + "\n]}\n").encode())


def _plan(now):
    plan = probe.season_plan()
    latest = {}
    configured = set(check.indexed(plan))
    for page in plan:
        league = page["league"]
        start = season_bounds(page["season"], league)[0]
        if start <= now and (league not in latest or start > latest[league][0]):
            latest[league] = (start, page)
    missing = [
        league for league in probe.LEAGUES if (league, season_for(now, league)) not in configured
    ]
    return [row for _, row in latest.values()], missing


def collect(archive, run_id, now):
    if (
        os.getenv("GITHUB_ACTIONS") != "true"
        or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
        or os.getenv("GITHUB_REF") != "refs/heads/main"
        or os.getenv("GITHUB_REF_NAME") != "main"
        or os.getenv("FEED_MODE") != "apis"
        or not re.fullmatch(r"\d+-\d+", run_id)
    ):
        raise ValueError("只在主干每天采集的 apis 作业里取积分榜")
    deadline = probe.monotonic() + 8 * 60
    now = utc(now)
    week = (now.date() - timedelta(days=(now.weekday() - 4) % 7)).isoformat()
    old = _read(archive / WEEKLY)
    same_week = old and old["week"] == week
    if same_week and old["complete"]:
        return None
    pages, missing = _plan(now)
    report = dict(
        run_id=run_id + "-standings",
        fetched_utc=now.isoformat(),
        week=week,
        unconfigured=missing,
        max_requests=30,
        requests=0,
        seasons=pages,
        stopped_reason=None,
    )
    before = (archive / MANIFEST).read_bytes()
    meta = archive_info(archive)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        if probe.QUOTA in meta["files"]:
            (root / probe.QUOTA).parent.mkdir(parents=True, exist_ok=True)
            _atomic_write(root / probe.QUOTA, (archive / probe.QUOTA).read_bytes())
        release = probe.ReleaseStore()
        try:
            if same_week:
                probe._resume(old, pages, release, root, weekly=True)
            probe._collect(report, root, release, root, deadline=deadline)
        except (OSError, ValueError, probe.GitHubRateLimited) as exc:
            report["stopped_reason"] = probe.failure_reason(exc)
        finally:
            release.session.close()
            # Only quota belongs in feed_manifest. Publish it even if ZIP verification failed.
            probe._publish(archive, root, meta, before, [probe.QUOTA])
    for row in pages:
        if row["outcome"] == "pending":
            row["reason"] = report["stopped_reason"] or "尚未取到积分榜"
    report["counts"] = dict(Counter(r["outcome"] for r in pages))
    report["complete"] = len(pages) == len(probe.LEAGUES) and all(
        r["outcome"] in ("complete", "reused", "empty") for r in pages
    )
    report["last_success_utc"] = (
        report["fetched_utc"] if report["complete"] else (old or {}).get("last_success_utc")
    )
    report["first_attempt_utc"] = (old or {}).get("first_attempt_utc", report["fetched_utc"])
    _write(archive / WEEKLY, report)
    LOG.info("官方积分榜请求 %s 次，结果 %s", report["requests"], report["counts"])
    return report


def model_tables(database, cutoff):
    # This path runs with the scoreboard's plain installation, without the model engine.
    from zucai.predict.goal_pricing import history, t164_context
    from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds
    from zucai.predict.goal_pricing.manual_lists import TableCensus
    from zucai.predict.goal_pricing.neutral_venues import NeutralVenues

    uri = database.resolve().as_uri() + "?mode=ro&immutable=1"
    engine = create_engine("sqlite+pysqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
    try:
        with Session(engine) as session:
            rounds = read_schedule_rounds(session)
            names, labels = check.club_labels(session.connection().connection.driver_connection)
    finally:
        engine.dispose()
    zones = read_league_zones()
    corpus = history.load_corpus(database, with_absences=False, date_late=True)
    rows = t164_context.full_history(corpus, cutoff, neutral_venues=NeutralVenues.read())
    schedule = MotivationSchedule(corpus._fixtures, zones, rounds, full_profile=True)
    official = corpus.official_results(cutoff, rows)
    return TableCensus(official, zones, schedule.rounds, cutoff=cutoff), names, labels


def _signature(row):
    return row["outcome"], *(
        sorted(team["team_id"] for team in row[side]) for side in ("official", "ours")
    )


def mark_history(report, previous, source, now):
    prior = check.indexed((previous or {}).get("seasons", []))
    current = check.indexed(source["seasons"])
    for key, row in check.indexed(report["seasons"]).items():
        old = prior.get(key)
        if key in current or row["outcome"] not in ALERTS:
            continue
        if old and _signature(row) == _signature(old):
            row["original"] = old.get("original", False)
            if "notice_utc" in old:
                row["notice_utc"] = old["notice_utc"]
        elif previous is None:
            row["original"] = True
        else:
            row["original"] = False
            row["notice_utc"] = now.isoformat()


def run_check(archive, now):
    weekly = archive / WEEKLY
    if not weekly.is_file():
        return None
    now = utc(now)
    source = _read(weekly)
    previous = _read(archive / CHECK)
    configs = {p.name: sha256(p.read_bytes()).hexdigest() for p in CONFIGS}
    fingerprint = sha256(weekly.read_bytes()).hexdigest()
    if (
        previous
        and previous["weekly_sha256"] == fingerprint
        and previous["config_sha256"] == configs
    ):
        return None
    paths = [p for p in (archive / probe.REPORT, weekly) if p.exists()]
    pages = check.read_pages(paths, overlay=True)
    exceptions = check.read_exceptions(CONFIGS[2])
    with TemporaryDirectory(prefix="zucai-standings-") as work:
        database = Path(work) / "data/zucai.db"
        restore_feeds(archive, database)
        before = probe.file_sha256(database)
        result = check.compare_all(
            pages,
            *model_tables(database, now),
            exceptions=exceptions,
            previous=(previous or {}).get("seasons", []),
        )
        if probe.file_sha256(database) != before:
            raise ValueError("对积分榜时库发生变化")
    result.update(
        run_id=source["run_id"],
        fetched_utc=source["fetched_utc"],
        checked_utc=now.isoformat(),
        config_sha256=configs,
        database_sha256=before,
        weekly_sha256=fingerprint,
        last_success_utc=source["fetched_utc"]
        if source["complete"]
        else (previous or {}).get("last_success_utc"),
    )
    mark_history(result, previous, source, now)
    _write(archive / CHECK, result)
    LOG.info("官方积分榜对数结果 %s", result["counts"])
    return result


def _notice(weekly, report, now):
    current = check.indexed(weekly["seasons"])
    recent = []
    new = 0
    for key, row in check.indexed(report.get("seasons", [])).items():
        if row["outcome"] not in ALERTS:
            continue
        if key in current:
            recent.append(f"{key[0]} {row['outcome']}")
        elif row.get("notice_utc") and now - utc(row["notice_utc"]) < timedelta(days=8):
            new += 1
    if recent:
        yield f"现在这一季 {len(recent)} 个联赛对不上（{'、'.join(recent[:3])}）"
    if new:
        yield f"往季新冒出 {new} 季对不上"
    last = (
        report.get("last_success_utc") or weekly.get("first_attempt_utc") or weekly["fetched_utc"]
    )
    elapsed = now - utc(last)
    if elapsed > timedelta(days=8):
        reason = (
            "没取到"
            if not weekly["complete"] or now - utc(weekly["fetched_utc"]) > timedelta(days=8)
            else "取到了没对成"
        )
        yield f"{elapsed.days} 天没对成（{reason}）"
    if missing := weekly["unconfigured"]:
        yield f"{len(missing)} 个联赛这一季没配积分表，没对"


def digest(archive, now):
    try:
        weekly = _read(archive / WEEKLY)
        if not weekly:
            return ""
        notes = list(_notice(weekly, _read(archive / CHECK) or {}, utc(now)))
        return "官方积分榜：" + "；".join(notes) + "。" if notes else ""
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        LOG.warning("官方积分榜文件读不出，日报其他部分照常")
        return ""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    for operation in ("collect", "check"):
        command = sub.add_parser(operation)
        command.add_argument("--archive", type=Path, required=True)
        if operation == "collect":
            command.add_argument("--run-id", required=True)
    args = parser.parse_args(argv)
    now = datetime.now(UTC)
    if args.operation == "collect":
        collect(args.archive, args.run_id, now)
    else:
        run_check(args.archive, now)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
