"""Stage technical collections and publish immutable evidence before adopting data."""

import hashlib
import json
import logging
import shutil
import sqlite3
from collections import Counter
from datetime import date
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory

import requests

from zucai.cloud_apis import failure_reason
from zucai.cloud_feeds import MANIFEST, archive_info, daily_collection, export_feeds
from zucai.fixture_batch import MAX_FIXTURES
from zucai.sources.apif_quota import QuotaExceeded
from zucai.sources.apif_stats import instant, parse_endpoint
from zucai.sources.base import RawStore, _atomic_write
from zucai.sources.football_data import CONFIG_ROOT, FootballDataCoUk
from zucai.sources.sporttery import BEIJING
from zucai.stats_client import (
    DETAILS,
    LineupWindowMissed,
    StatsClient,
    StatsStopped,
)
from zucai.stats_context import refresh_context
from zucai.stats_daily_checkpoint import (
    daily_checkpoint,
    daily_workflow_run_id,
    discard_checkpoint,
    record_failed_selection,
    replace_files,
    restore_daily_checkpoint,
    selection_failed,
)
from zucai.stats_failures import add_issue, reason_code
from zucai.stats_finished_fixtures import (
    already_observed,
    endpoint_view,
    read_batch,
    saved_endpoint_observations,
)
from zucai.stats_identity import reconcile_fd_aliases
from zucai.stats_people_queue import collect_people
from zucai.stats_people_rows import PEOPLE_MANIFEST, publish_people_rows, restore_people_rows
from zucai.stats_probe import parse_response
from zucai.stats_release import ReleaseHttpError, publish_raw, validate_tag
from zucai.stats_rows import publish_rows, restore_rows
from zucai.stats_schedule import (
    coverage,
    due,
    fd_units,
    fixture_season_region,
    index_units,
    injury_units,
    load_cursor,
    match_units,
    record,
    resume_units,
    unsupported,
    write_daily_summary,
)
from zucai.stats_storage import (
    ingest_apif,
    ingest_apif_payload,
    ingest_fd,
    link_archive,
    write_audit,
)
from zucai.stats_tail import TailPaused

LOG = logging.getLogger(__name__)


def _complete_xg(database):
    """Latest stored sides, including genuine zeroes, reopen legacy partial `ok` units."""
    latest = {}
    with sqlite3.connect(database) as db:
        for fixture, side, value in db.execute(
            "SELECT provider_fixture_id,side,value FROM match_stats "
            "WHERE provider='apif' AND endpoint='statistics' AND stat_key='expected_goals' "
            "ORDER BY provider_fixture_id,side,version DESC"
        ):
            latest.setdefault((fixture, side), value)
    return {
        fixture
        for fixture, _ in latest
        if all(latest.get((fixture, side)) is not None for side in ("home", "away"))
    }


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(
        path, (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    )


def _copy_evidence(source, target):
    for path in sorted(source.rglob("*")) if source.exists() else []:
        if path.is_symlink():
            raise ValueError("原件归档不允许符号链接")
        if path.is_file():
            dest = target / path.relative_to(source)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists() and dest.read_bytes() != path.read_bytes():
                raise ValueError("原件归档文件名冲突")
            if not dest.exists():
                shutil.copyfile(path, dest)


def _adopt(database, staged, archive, feed, meta, old, backups, *, retain=False):
    updates = {database: staged}
    for source in (staged.parent / "state").rglob("*"):
        if source.is_file() and not source.name.endswith(".lock"):
            updates[database.parent / "state" / source.relative_to(staged.parent / "state")] = (
                source
            )
    for key in [*meta["files"], MANIFEST]:
        updates[archive / key] = feed / key
    updates.update({archive / key: None for key in set(old["files"]) - set(meta["files"])})
    replace_files(updates, backups, retain=retain)


def _batch_collection(original, report, *, fd_only):
    collection = original.get("collection", {})
    tail = report["mode"] == "tail"
    if report.get("archive_failed"):
        # Show this attempt's measured count in its Actions summary. The
        # saved capacity belongs to the last successfully archived batch.
        namespace = "stats_tail" if tail else "stats"
        previous = collection.get(namespace, {})
        report = {key: value for key, value in report.items() if key != "release_usage"}
        if isinstance(previous, dict) and "release_usage" in previous:
            report["release_usage"] = previous["release_usage"]
    if tail:
        previous = collection.get("stats_tail", {}).get("requests_by_beijing_day", {})
        counts = Counter(previous)
        counts.update(report["requests_by_beijing_day"])
        record = {key: value for key, value in report.items() if key != "status"}
        record["tail_status"] = report["status"]
        record["requests_by_beijing_day"] = dict(sorted(counts.items())[-8:])
        if "fixtures_by_beijing_day" in report:
            fixtures = Counter(collection.get("stats_tail", {}).get("fixtures_by_beijing_day", {}))
            fixtures.update(report["fixtures_by_beijing_day"])
            record["fixtures_by_beijing_day"] = dict(sorted(fixtures.items())[-8:])
        if not report.get("archive_failed") and (usage := report.get("release_usage")):
            stats = collection.get("stats", {})
            collection = {**collection, "stats": {**stats, "release_usage": usage}}
        return {**collection, "stats_tail": record}
    if fd_only:
        # The same workflow can run an FD-only batch after the APIF batch.
        previous = collection.get("stats", {})
        carried = {
            key: previous[key]
            for key in ("daily_injuries", "daily_statistics", "stats_progress")
            if isinstance(previous, dict) and key in previous
        }
        report = {**carried, **report}
    return {**collection, "stats": report}


def _paired_daily_release_tag(original, run_id):
    if not run_id.endswith("-fd"):
        return None
    previous = original.get("collection", {}).get("stats")
    if (
        not isinstance(previous, dict)
        or previous.get("mode") != "daily"
        or previous.get("daily_pair") is not True
        or previous.get("run_id") != run_id.removesuffix("-fd")
    ):
        return None
    tag = previous.get("release_tag")
    if not isinstance(tag, str) or not tag.startswith("stats-raw-"):
        return None
    try:
        validate_tag(tag)
    except ValueError:
        return None
    return tag


def _quota_only(database, archive, original, report, *, fd_only):
    """Charged attempts survive archive failure; no staged observations/cursors do."""
    quota = database.parent / "state/api_football_quota.json"
    if quota.exists():
        key = "state/api_football_quota.json"
        target = archive / key
        target.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(target, quota.read_bytes())
        original["files"][key] = hashlib.sha256(target.read_bytes()).hexdigest()
    original["collection"] = _batch_collection(original, report, fd_only=fd_only)
    if report["mode"] != "tail":
        original["collection_status"] = "partial"
    save_json(archive / MANIFEST, original)


def _rollback_paired_daily(checkpoint, database, archive, original, report, code):
    if checkpoint is None or not checkpoint.is_dir():
        return None
    with TemporaryDirectory(prefix="stats-daily-rollback-", dir=checkpoint.parent) as temporary:
        if not restore_daily_checkpoint(checkpoint, database, archive, Path(temporary)):
            return None
    predecessor = original["collection"]["stats"]
    for name in ("daily_statistics", "daily_injuries"):
        if step := predecessor.get(name):
            report[name] = dict(step, reason_codes=sorted({code, *step.get("reason_codes", ())}))
    if injury_report := report.get("daily_injuries"):
        injury_report["ingested"] = predecessor.get("daily_pair_prior_injury_ingested", 0)
    return archive_info(archive)


def collect_batch(
    database,
    archive,
    selection,
    *,
    release,
    run_id,
    now,
    daily=False,
    phase=None,
    tail_budget=None,
    include_people=False,
    resume=True,
    max_requests=7000,
    fixture_batch_charge=None,
    client_factory=StatsClient,
    fd_factory=FootballDataCoUk,
):
    database, archive = Path(database), Path(archive)
    tail = phase == "tail"
    if include_people and not tail:
        raise ValueError("球队资料必须排在日报后的技术补采")
    if tail and (not daily or tail_budget is None):
        raise ValueError("历史补采需要独立的停止策略")
    if fixture_batch_charge is not None and (
        not daily or type(fixture_batch_charge) is not int or not 1 <= fixture_batch_charge < 20
    ):
        raise ValueError("批量技术请求须使用已核对的每日班或补采班计费")
    original = archive_info(archive)
    base_tag = "stats-raw-" + now.strftime("%Y%m")
    quota_path = database.parent / "state/api_football_quota.json"
    report = dict(
        status="complete",
        requests=0,
        downloaded_files=0,
        inserted=0,
        linked_existing=0,
        rejected_rows=0,
        errors=[],
        run_id=run_id,
        observed_utc=now.isoformat(),
        mode="tail" if tail else "daily" if daily else "backfill",
        resume=resume,
    )
    fd_only = daily and selection["endpoints"] == ["fd"]
    observed = dict(run_id=run_id, observed_utc=now.isoformat())
    if daily and "injuries" in selection["endpoints"]:
        daily_injuries = report["daily_injuries"] = dict(
            **observed,
            date_beijing=now.astimezone(BEIJING).date().isoformat(),
            planned=0,
            ingested=0,
            requests=0,
            reason_codes=[],
        )
    else:
        daily_injuries = None
    if daily and not tail and set(DETAILS).intersection(selection["endpoints"]):
        report["daily_statistics"] = dict(**observed, requests=0, reason_codes=[])
    # Select before any provider requests or staged changes. Every asset and
    # raw-location receipt for this batch uses this exact tag. The daily
    # workflow's following FD-only pass is part of that same publication.
    workflow_run = daily_workflow_run_id()
    same_daily_job = (
        fd_only and not tail and workflow_run is not None and run_id == f"{workflow_run}-fd"
    )
    pair_path = daily_checkpoint(database, workflow_run) if same_daily_job else None
    if pair_path is not None and selection_failed(pair_path):
        add_issue(report, "archive", "archive_upload", "ARCHIVE_UPLOAD_FAILED")
        report.update(
            archive_failed=True,
            errors=["同班 API-Football 技术归档选库失败，FD 未采集。"],
        )
        return report
    pinned = _paired_daily_release_tag(original, run_id) if same_daily_job else None
    paired = pair_path if pinned is not None else None
    if paired is not None:
        predecessor = original["collection"]["stats"]
        if predecessor.get("archive_failed") and "RELEASE_REJECTED" in predecessor.get(
            "reason_codes", ()
        ):
            add_issue(report, "archive", "archive_upload", "RELEASE_REJECTED")
            report.update(
                archive_failed=True,
                release_tag=pinned,
                errors=["同班 API-Football 技术归档被 Release 拒绝，FD 未采集。"],
            )
            return report
    retain = (
        daily
        and phase == "recent"
        and not fd_only
        and run_id == workflow_run
        and (database.parent / "raw/football-data-co-uk").is_dir()
    )
    if retain:
        report["daily_pair"] = True
    try:
        destination = (
            release.resume_monthly_release(pinned)
            if pinned is not None
            else release.select_monthly_release(base_tag)
        )
    except (OSError, ValueError, RuntimeError, requests.RequestException) as exc:
        code = reason_code(exc, "archive_upload")
        add_issue(report, "archive", "archive_upload", code)
        report.update(
            archive_failed=True,
            errors=["技术归档选库失败，该批未采集：" + failure_reason(exc)],
        )
        if tail:
            report.update(tail_stop="archive_failed", requests_by_beijing_day={})
        if retain:
            record_failed_selection(daily_checkpoint(database, run_id))
        for key in ("daily_injuries", "daily_statistics"):
            if key in report:
                report[key]["reason_codes"] = [code]
        if restored := _rollback_paired_daily(paired, database, archive, original, report, code):
            report["release_tag"] = pinned
            _quota_only(database, archive, restored, report, fd_only=fd_only)
        write_daily_summary(report)
        return report
    tag = report["release_tag"] = destination.tag
    with TemporaryDirectory(prefix="stats-stage-", dir=database.parent.parent) as temp:
        root = Path(temp)
        shard_cache = root / "history-shards"
        staged = root / "data" / database.name
        shutil.copytree(database.parent, staged.parent)
        raw_root = staged.parent / "raw"
        assets = root / "assets"
        assets.mkdir()
        state = staged.parent / "state"
        state.mkdir(exist_ok=True)
        cursor_path = state / "stats_backfill_cursor.json"
        cursor = load_cursor(cursor_path)
        source = client_factory(
            store=RawStore(raw_root),
            quota_path=quota_path,
            max_requests=max_requests,
            # Post-digest tail follows its own quota stops. Daily collection can recheck.
            quota_run_id=None if tail else run_id,
        )
        tail_requests = Counter()
        day_fixture_counts = Counter()
        if fixture_batch_charge is not None:
            report["fixture_batch"] = {"charge": fixture_batch_charge, "requests": 0}
        if tail:
            report["requests_by_beijing_day"] = tail_requests

            def tail_checkpoint(stamp):
                reason = tail_budget.check(
                    stamp, source.request_count, source.quota.describe()["remaining_quota"]
                )
                if reason:
                    raise TailPaused(reason)

            source.batch_preflight = tail_checkpoint
        stopped = None
        restored_scoped_snapshot = {}
        saved_observations = {}
        complete_xg = set()
        injuries = []
        prior_ingested = 0
        stage = "collection"
        if daily and "statistics" in selection["endpoints"]:
            from zucai.predict.experiments.parallel import XG_WINDOWS

            xg_leagues = set(XG_WINDOWS)
        else:
            xg_leagues = set()

        def location(path):
            relative = Path(path).relative_to(raw_root).as_posix()
            return f"release:{tag}/stats-raw-{run_id}.zip#{relative}"

        def stop(item, exc):
            nonlocal stopped
            stopped = reason_code(exc)
            if tail:
                report["tail_stop"] = "rate_limited" if stopped == "RATE_LIMITED" else "quota"
            report["errors"].append(str(exc))
            add_issue(report, item["provider"], item["endpoint"], stopped)

        def needs_xg(item):
            return (
                daily
                and item["endpoint"] == "statistics"
                and item["league"] in xg_leagues
                and item["season"] >= 2024
            )

        def previously_collected(item):
            return (
                item["phase"] == "history"
                and already_observed(item, saved_observations)
                and (not needs_xg(item) or item["fixture_id"] in complete_xg)
            )

        def prepare(item, context):
            if daily and stopped:
                return False  # Keep unattempted work discoverable without filling the cursor.
            old = cursor["records"].get(item["key"], {})
            if (
                needs_xg(item)
                and old.get("outcome") == "ok"
                and item["fixture_id"] not in complete_xg
            ):
                record(cursor, item, "pending", now, reason="XG_MISSING")
            if previously_collected(item):
                return False
            if item["key"] not in cursor["records"]:
                record(cursor, item, "pending", now)
            if not due(item, cursor, now, daily=daily):
                return False
            reason = unsupported(item, cursor, context)
            if reason:
                record(cursor, item, "unsupported", now, reason=reason)
                if (
                    f"{item['league_id']}:{item['season']}:*" in cursor["unsupported"]
                    or f"{item['league_id']}:{item['season']}:{item['endpoint']}"
                    in cursor["unsupported"]
                ):
                    add_issue(report, item["provider"], item["endpoint"], "AUTHORIZATION_DENIED")
                return False
            if item.get("missed"):
                record(cursor, item, "missed", now, reason="本班未处于开球前 60–30 分钟窗口")
                return False
            if stopped:
                return False
            endpoint = item["endpoint"]
            if endpoint in ("statistics", "events", "lineups", "players") and not context:
                record(
                    cursor, item, "error", now, reason="索引缺少已归档 fixture 上下文；先运行 index"
                )
                add_issue(report, item["provider"], endpoint, "FIXTURE_CONTEXT_MISSING")
                return False
            if (
                endpoint in ("statistics", "events", "lineups", "players")
                and item["phase"] != "pregame"
                and context["fixture"]["status"]["short"] not in {"FT", "AET", "PEN"}
                and not context.get("direct")
            ):
                record(cursor, item, "error", now, reason="完赛 fixture 状态尚未取得，不推断 FT")
                add_issue(report, item["provider"], endpoint, "FIXTURE_NOT_FINISHED")
                return False
            return True

        def handle(item, context=None, *, bundled=None):
            nonlocal stopped
            if bundled is None and not prepare(item, context):
                return
            endpoint = item["endpoint"]
            count, page_count = source.request_count, len(source.pages)
            drop_count = source.drop_status_requests
            path, metadata = None, {}
            try:
                if tail and bundled is None:
                    tail_checkpoint(source.now())
                if endpoint == "fd":
                    fd = fd_factory(store=RawStore(raw_root))
                    try:
                        path = fd.fetch_raw(div=item["div"], season=item["fd_season"])
                    finally:
                        fd.session.close()
                    report["downloaded_files"] += 1
                    metadata = source.store.load_metadata(path)
                    result = ingest_fd(
                        staged,
                        path,
                        div=item["div"],
                        season=item["fd_season"],
                        raw_location=location(path),
                    )
                    record(
                        cursor,
                        item,
                        "ok",
                        instant(metadata["fetched_at_utc"]),
                        requested=True,
                        received=True,
                        raw_sha256=metadata["sha256"],
                        raw_location=location(path),
                        rejected_rows=result.get("rejected", 0),
                    )
                    if daily and result.get("rejected"):
                        add_issue(report, "fd", "fd", "INGEST_REJECTED")
                else:
                    name = "fixtures" if endpoint == "index" else endpoint
                    if bundled is None:
                        path = source.fetch(
                            name,
                            league_id=item["league_id"],
                            season=item["season"],
                            fixture_id=item["fixture_id"] or None,
                            kickoff_utc=item.get("kickoff_utc")
                            if item["phase"] == "pregame"
                            else None,
                        )
                        metadata = source.store.load_metadata(path)
                        raw = path.read_bytes()
                        raw_location = location(path)
                    else:
                        raw, provenance, block = bundled
                        metadata = {
                            "fetched_at_utc": provenance["captured_utc"],
                            "sha256": provenance["raw_sha256"],
                        }
                        raw_location = provenance["raw_location"]
                    parameters = (
                        {"league": str(item["league_id"]), "season": str(item["season"])}
                        if endpoint in {"index", "injuries"}
                        else {"fixture": item["fixture_id"]}
                    )
                    resource = name if endpoint in {"index", "injuries"} else "fixtures/" + name
                    parsed = parse_response(raw, resource, parameters)
                    if bundled is not None and block == "missing":
                        parsed["reason"] = "批量原件缺少该端点区块"
                    doc = json.loads(raw)
                    response_empty = (
                        parsed["results"] == 0
                        if endpoint in DETAILS and parsed["outcome"] in {"ok", "empty"}
                        else None
                    )
                    if parsed["outcome"] == "error":
                        if isinstance(doc.get("errors"), dict) and set(doc["errors"]) & {
                            "plan",
                            "access",
                            "token",
                            "authentication",
                        }:
                            cursor["unsupported"][f"{item['league_id']}:{item['season']}:*"] = (
                                "权限错误，整联赛季暂停待人工复核"
                            )
                            parsed["outcome"] = "unsupported"
                        report["status"] = "partial"
                        result = {}
                    elif endpoint == "index":
                        result = link_archive(
                            staged,
                            path,
                            league_id=item["league_id"],
                            season=item["season"],
                            aliases_path=CONFIG_ROOT / "team_aliases/api_football.json",
                            raw_location=location(path),
                        )
                        parsed.update(outcome="ok", reason="")
                    elif endpoint == "injuries":
                        from zucai.injuries_storage import ingest_injuries

                        result = ingest_injuries(
                            staged,
                            path,
                            league_id=item["league_id"],
                            season=item["season"],
                            raw_location=location(path),
                            daily=daily,
                        )
                        if result.get("invalid"):
                            parsed.update(outcome="error", reason="伤停页解析失败，详见审计")
                    else:
                        if bundled is None:
                            result = ingest_apif(
                                staged,
                                path,
                                endpoint=endpoint,
                                raw_location=raw_location,
                                daily=daily,
                                **({"direct_context": context} if context.get("direct") else {}),
                            )
                        else:
                            result = ingest_apif_payload(
                                staged,
                                raw,
                                provenance,
                                fixture=context,
                                endpoint=endpoint,
                                daily=daily,
                            )
                        if result.get("rejected"):
                            parsed.update(
                                outcome="error", reason="技术行解析或身份校验拒绝，详见审计"
                            )
                        elif needs_xg(item) and parsed["outcome"] == "ok":
                            rows = parse_endpoint(
                                raw,
                                endpoint=endpoint,
                                fixture=context,
                                captured_utc=metadata["fetched_at_utc"],
                            )
                            sides = {
                                row["side"]
                                for row in rows
                                if row.get("stat_key") == "expected_goals"
                                and row["value"] is not None
                            }
                            if sides == {"home", "away"}:
                                complete_xg.add(item["fixture_id"])
                            else:
                                parsed.update(outcome="empty", reason="XG_MISSING")
                    if parsed["outcome"] == "error":
                        add_issue(report, "apif", endpoint, "RESPONSE_INVALID")
                    elif parsed["outcome"] == "unsupported":
                        add_issue(report, "apif", endpoint, "AUTHORIZATION_DENIED")
                    elif daily and parsed["outcome"] == "empty":
                        add_issue(
                            report,
                            "apif",
                            endpoint,
                            "XG_MISSING" if parsed["reason"] == "XG_MISSING" else "RESPONSE_EMPTY",
                        )
                    entry = record(
                        cursor,
                        item,
                        parsed["outcome"],
                        instant(metadata["fetched_at_utc"]),
                        requested=True,
                        received=True,
                        reason=parsed["reason"],
                        batched=bundled is not None,
                        null_fields=parsed["null_fields"],
                        raw_sha256=metadata["sha256"],
                        raw_location=raw_location,
                        rejected_rows=result.get("rejected", 0),
                        response_empty=response_empty,
                        **(
                            {
                                "batch_empty": parsed["outcome"] == "empty"
                                and parsed["reason"] != "XG_MISSING"
                            }
                            if bundled is not None
                            else {}
                        ),
                    )
                    if entry and entry.get("circuit_opened"):
                        write_audit(
                            state / "audit/stats_ingest_audit.csv",
                            [
                                dict(
                                    endpoint=endpoint,
                                    provider_fixture_id=item["fixture_id"],
                                    league=item["league"],
                                    season=item["season"],
                                    outcome="circuit_open",
                                    reason="实测为空",
                                    captured_utc=metadata["fetched_at_utc"],
                                    raw_sha256=metadata["sha256"],
                                    raw_location=raw_location,
                                )
                            ],
                        )
                report["inserted"] += result.get("inserted", 0)
                report["linked_existing"] += result.get("linked", 0)
                report["rejected_rows"] += result.get("rejected", 0)
            except LineupWindowMissed as exc:
                record(cursor, item, "missed", source.now(), reason=str(exc))
            except TailPaused as exc:
                stopped = report["tail_stop"] = str(exc)
            except StatsStopped as exc:
                stop(item, exc)
                if source.request_count - count > source.drop_status_requests - drop_count:
                    record(
                        cursor,
                        item,
                        "error",
                        now,
                        requested=True,
                        received=len(source.pages) > page_count,
                        reason=str(exc),
                    )
            except OSError:
                raise  # Failure to archive originals cannot commit the staged batch.
            except Exception as exc:
                if len(source.pages) > page_count:
                    metadata = source.store.load_metadata(source.pages[-1])
                outcome = "error"
                http = metadata.get("status_code") or (
                    source.last_http if endpoint != "fd" else None
                )
                if http in {401, 403}:
                    outcome = "unsupported"
                    cursor["unsupported"][f"{item['league_id']}:{item['season']}:*"] = (
                        "HTTP 权限错误，整联赛季暂停待人工复核"
                    )
                captured = (
                    instant(metadata["fetched_at_utc"]) if metadata.get("fetched_at_utc") else now
                )
                record(
                    cursor,
                    item,
                    outcome,
                    captured,
                    requested=(
                        bundled is not None
                        or source.request_count - count > source.drop_status_requests - drop_count
                        or endpoint == "fd"
                    ),
                    received=bool(metadata),
                    reason=failure_reason(exc),
                    batched=bundled is not None,
                    http=http,
                    raw_sha256=metadata.get("sha256"),
                    raw_location=raw_location
                    if bundled is not None
                    else (location(source.pages[-1]) if len(source.pages) > page_count else None),
                )
                report["status"] = "partial"
                report["errors"].append(f"{item['key']}: {failure_reason(exc)}")
                add_issue(
                    report,
                    item["provider"],
                    endpoint,
                    reason_code(exc, "fd_raw" if endpoint == "fd" else "collection"),
                )
            else:
                if source.drop_status_requests > drop_count:
                    try:
                        source.quota.check_drop_block()
                    except QuotaExceeded as exc:
                        stop(item, exc)
            finally:
                if tail and source.request_count > count:
                    day = source.now().astimezone(BEIJING).date().isoformat()
                    tail_requests[day] += source.request_count - count

        def failed_member(item, reason, provenance=None, *, requested=True):
            stamp = instant(provenance["captured_utc"]) if provenance else now
            fields = {}
            if provenance:
                fields = {
                    "raw_sha256": provenance["raw_sha256"],
                    "raw_location": (
                        f"{provenance['raw_location']}?fixture={item['fixture_id']}/{item['endpoint']}"
                    ),
                }
            record(
                cursor,
                item,
                "error",
                stamp,
                requested=requested,
                received=bool(provenance),
                reason=reason,
                batched=True,
                **fields,
            )
            report["status"] = "partial"
            code = "AUTHORIZATION_DENIED" if source.last_http in {401, 403} else "RESPONSE_INVALID"
            add_issue(report, "apif", item["endpoint"], code)

        def fetch_fixture_batch(groups):
            nonlocal stopped
            ids = [fixture for fixture, _ in groups]
            items = [pair for _, pairs in groups for pair in pairs]
            started, pages = source.request_count, len(source.pages)
            provenance = None
            try:
                path = source.fetch_finished_fixtures(ids, confirmed_charge=fixture_batch_charge)
                members, problems, provenance = read_batch(path, ids, location(path))
            except TailPaused as exc:
                stopped = report["tail_stop"] = str(exc)
                return
            except StatsStopped as exc:
                stop(items[0][0], exc)
                if source.request_count == started:
                    return
                members, problems = {}, dict.fromkeys(ids, str(exc))
            except (ValueError, TypeError) as exc:
                members, problems = {}, dict.fromkeys(ids, failure_reason(exc))
                stopped = "RESPONSE_INVALID"
                if tail:
                    report["tail_stop"] = "collection_failed"
            finally:
                charged = source.request_count - started
                report["fixture_batch"]["requests"] += charged
                day_key = source.now().astimezone(BEIJING).date().isoformat()
                if tail and charged:
                    tail_requests[day_key] += charged
            if provenance is None and len(source.pages) > pages:
                raw_path = source.pages[-1]
                details = source.store.load_metadata(raw_path)
                provenance = dict(
                    captured_utc=details["fetched_at_utc"],
                    raw_sha256=details["sha256"],
                    raw_location=location(raw_path),
                )
            for item, context in items:
                fixture_id, endpoint = item["fixture_id"], item["endpoint"]
                if fixture_id in problems:
                    failed_member(item, problems[fixture_id], provenance, requested=bool(charged))
                    continue
                try:
                    bundled = endpoint_view(
                        members[fixture_id], fixture_id, endpoint, context, provenance
                    )
                except (ValueError, TypeError, KeyError) as exc:
                    failed_member(item, failure_reason(exc), provenance)
                    continue
                handle(item, context, bundled=bundled)
            if tail:
                day_fixture_counts[day_key] += sum(
                    all(
                        cursor["records"][item["key"]].get("outcome") == "ok"
                        or cursor["records"][item["key"]].get("batch_empty")
                        for item, _ in pairs
                    )
                    for _, pairs in groups
                )

        def collect_finished(pairs):
            groups = []
            for fixture_id, same_fixture in groupby(pairs, key=lambda pair: pair[0]["fixture_id"]):
                available = [
                    (row, context) for row, context in same_fixture if prepare(row, context)
                ]
                if available:
                    groups.append((fixture_id, available))
                if len(groups) == MAX_FIXTURES:
                    fetch_fixture_batch(groups)
                    if stopped:
                        return
                    groups.clear()
            if groups:
                fetch_fixture_batch(groups)

        def fixture_work_left(item, context):
            if not context or item.get("missed") or unsupported(item, cursor, context):
                return False
            if item["phase"] != "pregame" and (
                context["fixture"]["status"]["short"] not in {"FT", "AET", "PEN"}
                and not context.get("direct")
            ):
                return False
            if previously_collected(item) or not due(item, cursor, now, daily=True):
                return False
            old = cursor["records"].get(item["key"], {})
            # An explicitly empty fixture response is not retried again on the
            # same Beijing day before moving on to team endpoints.
            return not (
                old.get("outcome") == "empty"
                and old.get("last_empty_utc")
                and instant(old["last_empty_utc"]).astimezone(BEIJING).date()
                == now.astimezone(BEIJING).date()
            )

        def collect_tail_people():
            nonlocal stopped
            if any(
                item["phase"] == "history"
                and season_group((item, context)) == "current"
                and fixture_work_left(item, context)
                for item, context in match_units(staged, selection, now, daily=True, phase="recent")
            ):
                return False
            try:
                tail_checkpoint(source.now())
                if (archive / PEOPLE_MANIFEST).is_file():
                    try:
                        restore_people_rows(
                            staged, archive, release=release, shard_cache=shard_cache
                        )
                    except (OSError, ValueError, sqlite3.DatabaseError) as exc:
                        add_issue(
                            report, "archive", "restore_rows", reason_code(exc, "restore_rows")
                        )
                        report["people_stop"] = "restore_rows"
                        return False
                collect_people(
                    staged,
                    source,
                    now,
                    location,
                    report,
                    checkpoint=tail_checkpoint,
                    requests_by_day=tail_requests,
                )
            except TailPaused as exc:
                stopped = report["tail_stop"] = str(exc)
            except (StatsStopped, QuotaExceeded) as exc:
                stop({"provider": "apif", "endpoint": "all"}, exc)
            counts = report.get("people", {})
            report["inserted"] += counts.get("inserted", 0)
            report["rejected_rows"] += counts.get("rejected", 0)

            return not stopped

        def season_group(unit):
            item, _ = unit
            return fixture_season_region(
                instant(item["kickoff_utc"]),
                now,
                item["league_id"],
                item["season"],
            )

        def collect_tail_queue(items):
            people_done = False
            for region, group in groupby(items, key=season_group):
                if region == "history":
                    if not collect_tail_people():
                        return
                    people_done = True
                unfinished = False
                if fixture_batch_charge is not None:
                    units = list(group)
                    collect_finished(units)
                    if stopped:
                        return
                    unfinished = region == "current" and any(
                        fixture_work_left(item, context) for item, context in units
                    )
                else:
                    for item, context in group:
                        handle(item, context)
                        if stopped:
                            return
                        if region == "current" and fixture_work_left(item, context):
                            unfinished = True
                if unfinished:
                    return
            if not people_done:
                collect_tail_people()

        def collect_injuries(items):
            started = source.request_count
            try:
                for item, _ in resume_units(((item, None) for item in items), cursor, resume):
                    handle(item)
            finally:
                if daily_injuries is not None:
                    daily_injuries["requests"] = source.request_count - started

        def ingested_injuries():
            return sum(
                cursor["records"].get(item["key"], {}).get("outcome") in {"ok", "empty"}
                for item in injuries
            )

        def update_daily_report(failure=None):
            if daily_injuries is not None:
                daily_injuries["ingested"] = prior_ingested if failure else ingested_injuries()
            for key, endpoints in (
                ("daily_injuries", {"injuries"}),
                ("daily_statistics", DETAILS),
            ):
                if key not in report:
                    continue
                codes = {
                    issue["code"]
                    for issue in report.get("issues", ())
                    if issue["provider"] == "apif" and issue["endpoint"] in endpoints
                }
                if failure:
                    codes.add(failure)
                report[key]["reason_codes"] = sorted(codes)
            if "daily_statistics" in report:
                injury_requests = daily_injuries["requests"] if daily_injuries is not None else 0
                report["daily_statistics"]["requests"] = report["requests"] - injury_requests

        try:
            if daily_injuries is not None:
                # Keep the existing one-unit-per-Beijing-day cursor keys.
                day = daily_injuries["date_beijing"]
                injuries = [
                    dict(item, key=f"{item['key']}:{day}", phase="daily")
                    for item in injury_units(selection, now=now)
                ]
                daily_injuries["planned"] = sum(
                    unsupported(item, {"unsupported": {}}) is None for item in injuries
                )
                prior_ingested = ingested_injuries()
            stage = "restore_rows"
            if original.get("technical_data", {}).get("version") in (2, 3):
                restore_rows(
                    staged,
                    archive,
                    release=release,
                    shard_cache=shard_cache,
                    scoped_snapshot=restored_scoped_snapshot,
                )
            if fixture_batch_charge is not None:
                saved_observations = saved_endpoint_observations(
                    state / "audit/stats_ingest_audit.csv", now
                )
            if xg_leagues:
                complete_xg = _complete_xg(staged)
                # Reopen old `ok` statistics before queue ordering, so missing
                # xG is retried alongside other unfinished work under the same cap.
                for entry in list(cursor["records"].values()):
                    item = entry["unit"]
                    if (
                        entry["outcome"] == "ok"
                        and item["endpoint"] == "statistics"
                        and item["league"] in xg_leagues
                        and item["league_id"] in selection["leagues"]
                        and item["season"] in selection["seasons"]
                        and item["season"] >= 2024
                        and item["fixture_id"] not in complete_xg
                    ):
                        record(cursor, item, "pending", now, reason="XG_MISSING")
            stage = "collection"
            report["identity"] = reconcile_fd_aliases(staged, run_id)
            if daily and not tail:
                from zucai.stats_captured_fd import ingest_captured_files

                stage = "fd_raw"
                cached = ingest_captured_files(staged, raw_root, selection, now, cursor, location)
                report.update(cached)
                if cached.get("rejected_rows"):
                    add_issue(report, "fd", "fd", "INGEST_REJECTED")
                if cached.get("unavailable_files"):
                    add_issue(report, "fd", "fd", "FD_RAW_UNAVAILABLE")
            if not daily:
                for item, _ in resume_units(
                    ((row, None) for row in index_units(selection)), cursor, resume
                ):
                    handle(item)
                for item, _ in resume_units(
                    ((row, None) for row in fd_units(selection)), cursor, resume
                ):
                    handle(item)
            stage = "context_refresh"
            report["context_updates"] = 0 if tail else refresh_context(staged, raw_root, location)
            stage = "collection"
            injuries_waiting = daily_injuries is not None and phase == "recent"
            if daily_injuries is not None and not injuries_waiting:
                collect_injuries(injuries)
            fixture_queue = resume_units(
                match_units(
                    staged,
                    selection,
                    now,
                    daily=daily,
                    phase=phase,
                    current_first=include_people,
                    batch_order=fixture_batch_charge is not None,
                ),
                cursor,
                resume,
                daily=daily,
                fixture_ordered=daily,
            )
            if include_people:
                # Release the queue reader before restoring the staged SQLite sidecars.
                collect_tail_queue(list(fixture_queue))
            elif fixture_batch_charge is not None:
                for fixture_phase, pairs in groupby(
                    fixture_queue, key=lambda pair: pair[0]["phase"]
                ):
                    if fixture_phase == "pregame":
                        for item, context in pairs:
                            handle(item, context)
                        continue
                    if injuries_waiting:
                        injuries_waiting = False
                        collect_injuries(injuries)
                    if not stopped:
                        for _, region_pairs in groupby(pairs, key=season_group):
                            collect_finished(region_pairs)
                            if stopped:
                                break
            else:
                injury_stop = stopped if daily else None
                for item, context in fixture_queue:
                    if injuries_waiting and item["phase"] != "pregame":
                        injuries_waiting = False
                        collect_injuries(injuries)
                        injury_stop = stopped
                    if (
                        injury_stop
                        and context
                        and (
                            item["phase"] == "pregame"
                            or context["fixture"]["status"]["short"] in {"FT", "AET", "PEN"}
                        )
                        and not item.get("missed")
                        and due(item, cursor, now, daily=True)
                        and not unsupported(item, cursor, context)
                    ):
                        add_issue(report, item["provider"], item["endpoint"], injury_stop)
                        break
                    handle(item, context)
                    if tail and stopped:
                        break
            if injuries_waiting:
                collect_injuries(injuries)
            if not daily:
                collect_injuries(injury_units(selection))
            report["requests"] = source.request_count
            if fixture_batch_charge is not None:
                batch_requests = report["fixture_batch"]
                batch_requests["quota_units"] = fixture_batch_charge * batch_requests["requests"]
            if tail and fixture_batch_charge is not None:
                report["fixtures_by_beijing_day"] = day_fixture_counts
            update_daily_report()
            report["remaining_quota"] = source.quota.describe()["remaining_quota"]
            if tail:
                report["observed_utc"] = source.now().isoformat()
            if phase is not None or fixture_batch_charge is not None:
                from zucai.stats_progress import progress

                report["stats_progress"] = progress(
                    staged,
                    selection,
                    cursor,
                    source.now(),
                    batch_order=fixture_batch_charge is not None,
                    saved=previously_collected,
                )
            source.session.close()
            if not daily and any(row["outcome"] == "error" for row in cursor["records"].values()):
                report["status"] = "partial"
                if not report.get("reason_codes"):
                    add_issue(report, "all", "all", "COLLECTION_FAILED")
            summary = coverage(cursor, now)
            if fixture_batch_charge is not None:
                summary["fixture_progress"] = report["stats_progress"]
            from zucai.stats_availability import annotate_coverage

            annotate_coverage(summary, staged)
            save_json(cursor_path, cursor)
            save_json(state / "stats_coverage.json", summary)
            prior_path = state / "stats_rows_manifest.json"
            previous = json.loads(prior_path.read_bytes()) if prior_path.exists() else None
            if previous and report["identity"]["merged_teams"]:
                previous["identity_redirects"] = [
                    *previous.get("identity_redirects", []),
                    *report["identity"]["identity_redirects"],
                ]
            # Archive failure here leaves all database/audit/cursor edits in this temp dir.
            if (
                source.request_count
                or report["downloaded_files"]
                or report.get("reused_files", 0)
                or report["context_updates"]
                or report["identity"]["merged_teams"]
                or restored_scoped_snapshot
                or previous is None
            ):
                stage = "archive_upload"
                raw_archives = []
                if raw_root.exists() and any(path.is_file() for path in raw_root.rglob("*")):
                    raw = publish_raw(raw_root, assets, release=release, tag=tag, run_id=run_id)
                    if raw is not None:
                        raw_archives.append(raw)
                people_requests = report.get("people", {}).get("requests", 0)
                match_or_fd = (
                    source.request_count > people_requests
                    or report["downloaded_files"]
                    or report.get("reused_files", 0)
                    or report["context_updates"]
                    or report["identity"]["merged_teams"]
                )
                if match_or_fd or restored_scoped_snapshot or previous is None:
                    publish_rows(
                        staged,
                        assets,
                        release=release,
                        tag=tag,
                        run_id=run_id,
                        previous=previous,
                        raw_archives=raw_archives if match_or_fd else (),
                        shard_cache=shard_cache,
                    )
                if people_requests:
                    publish_people_rows(
                        staged,
                        assets,
                        release=release,
                        tag=tag,
                        run_id=run_id,
                        raw_archives=raw_archives,
                        shard_cache=shard_cache,
                    )
            report["release_usage"] = destination.usage()
            if retain and daily_injuries is not None:
                report["daily_pair_prior_injury_ingested"] = prior_ingested
            if quota_path.exists():
                shutil.copyfile(quota_path, state / quota_path.name)
            feed = root / "feed"
            feed.mkdir()
            collection = _batch_collection(original, report, fd_only=fd_only)
            stage = "archive_validation"
            meta = export_feeds(
                staged,
                feed,
                date.fromisoformat(original["through_beijing"]),
                run_id,
                collection=collection,
                status_collection=daily_collection(collection) if daily else None,
            )
            _copy_evidence(raw_root, database.parent / "raw")
            _copy_evidence(assets, database.parent / "stats_assets")
            backups = daily_checkpoint(database, run_id) if retain else root / "backups"
            _adopt(database, staged, archive, feed, meta, original, backups, retain=retain)
            if paired is not None:
                discard_checkpoint(paired)
            report["coverage"] = summary
            write_daily_summary(report)
            return report
        except Exception as exc:
            source.session.close()
            # Name the kind of failure in the run log. Only the class name: the text of a
            # request error can carry a signed download address.
            LOG.warning("技术归档失败，错误类型：%s", type(exc).__name__)
            if (
                stage == "archive_upload"
                and isinstance(exc, ValueError)
                and not isinstance(exc, ReleaseHttpError)
            ):
                stage = "archive_validation"
            code = reason_code(exc, stage)
            add_issue(report, "fd" if stage == "fd_raw" else "archive", stage, code)
            _copy_evidence(raw_root, database.parent / "raw")
            _copy_evidence(assets, database.parent / "stats_assets")
            report.update(
                status="partial",
                requests=source.request_count,
                inserted=0,
                linked_existing=0,
                archive_failed=True,
                release_usage=destination.usage(),
                errors=["技术归档失败，该批数据库/游标未提交：" + failure_reason(exc)],
            )
            if tail:
                report.update(tail_stop="archive_failed", observed_utc=source.now().isoformat())
            report.pop("stats_progress", None)
            update_daily_report(failure=code)
            if code == "RELEASE_REJECTED":
                restored = _rollback_paired_daily(paired, database, archive, original, report, code)
                if restored is not None:
                    original = restored
            _quota_only(database, archive, original, report, fd_only=fd_only)
            write_daily_summary(report)
            return report
