"""Stage technical collections and publish immutable evidence before adopting data."""

import hashlib
import json
import logging
import os
import shutil
import sqlite3
from collections import Counter
from contextlib import ExitStack, closing
from datetime import UTC, date
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from zucai import stats_halves, stats_tail
from zucai.cloud_apis import failure_reason
from zucai.cloud_feeds import MANIFEST, archive_info, daily_collection, digest, export_feeds
from zucai.fixture_batch import MAX_FIXTURES
from zucai.sources.api_common import LocalValidationError
from zucai.sources.api_football import ApifConnectionError
from zucai.sources.apif_quota import QuotaExceeded
from zucai.sources.apif_stats import instant, parse_endpoint
from zucai.sources.base import RawStore, _atomic_write
from zucai.sources.football_data import CONFIG_ROOT, FootballDataCoUk
from zucai.sources.sporttery import BEIJING
from zucai.stats_audit import AUDIT_FILE, audit_batch, audit_files
from zucai.stats_client import (
    DETAILS,
    LineupWindowMissed,
    StatsClient,
    StatsStopped,
)
from zucai.stats_context import refresh_context
from zucai.stats_cursor import CURSOR_FILE, cursor_files, save_cursor
from zucai.stats_failures import add_issue, archive_failure_code, reason_code
from zucai.stats_finished_fixtures import (
    already_observed,
    endpoint_view,
    read_batch,
    saved_endpoint_observations,
)
from zucai.stats_fixture_repair import fixture_originals, retry_fixture_links
from zucai.stats_identity import fd_coverage, reconcile_fd_aliases
from zucai.stats_link_gaps import injury_index_units, link_gaps
from zucai.stats_people_queue import collect_people
from zucai.stats_people_rows import PEOPLE_MANIFEST, publish_people_rows, restore_people_rows
from zucai.stats_period_queue import unknown_direct_periods
from zucai.stats_probe import parse_response
from zucai.stats_release import ReleaseHttpError, publish_raw
from zucai.stats_rows import publish_rows, restore_rows
from zucai.stats_schedule import (
    coverage,
    due,
    empty_reply,
    fd_units,
    fixture_season_region,
    index_units,
    injury_units,
    is_error_review,
    load_cursor,
    match_units,
    migrate_review_errors,
    record,
    requeue_batch_exclusions,
    requeue_moved_fixtures,
    requeue_rejected_rows,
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


class _ReleaseSelectionError(OSError):
    """Selection failed before the current batch could spend supplier quota."""


def _select_release(release, at):
    try:
        return release.select_monthly_release(f"stats-raw-{at.astimezone(UTC):%Y%m}")
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        raise _ReleaseSelectionError(
            "技术归档选库失败，该批未采集：" + failure_reason(exc)
        ) from exc


def _supplier_rate_error(raw):
    try:
        document = json.loads(raw)
    except (TypeError, ValueError, UnicodeError):
        return False
    errors = document.get("errors") if isinstance(document, dict) else None
    return isinstance(errors, dict) and any(
        key.replace("_", "").replace("-", "").lower() in {"ratelimit", "requests", "quota"}
        for key in errors
    )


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


def _adopt(database, staged, archive, feed, meta, old, backups):
    updates = {database: staged}
    staged_cursor = cursor_files(staged.parent / CURSOR_FILE)
    halves = staged.parent / stats_halves.DIRECTORY
    managed = {*staged_cursor, *audit_files(staged.parent / AUDIT_FILE), *halves.glob("*")}
    for source in (staged.parent / "state").rglob("*"):
        if source.is_file() and not source.name.endswith(".lock"):
            key = source.relative_to(staged.parent).as_posix()
            target = database.parent / key
            if (
                source in managed
                and target.is_file()
                and not target.is_symlink()
                and meta["files"].get(key) == digest(target)
            ):
                continue
            updates[target] = source
    cursor_keys = {path.relative_to(staged.parent) for path in staged_cursor}
    for path in (database.parent / stats_halves.DIRECTORY).glob("*.jsonl"):
        if not (halves / path.name).exists():
            updates[path] = None
    for path in cursor_files(database.parent / CURSOR_FILE):
        if path.relative_to(database.parent) not in cursor_keys:
            updates[path] = None
    updates.update(_feed_updates(archive, feed, meta, old))
    _adopt_files(updates, backups)


def _feed_updates(archive, feed, meta, old):
    updates = {
        archive / key: feed / key
        for key, sha in meta["files"].items()
        if old["files"].get(key) != sha
        or not (archive / key).is_file()
        or (archive / key).is_symlink()
    }
    updates[archive / MANIFEST] = feed / MANIFEST
    updates.update({archive / key: None for key in set(old["files"]) - set(meta["files"])})
    return updates


def _adopt_files(updates, backups):
    completed = []
    backups.mkdir()
    try:
        for i, (target, source) in enumerate(updates.items()):
            target.parent.mkdir(parents=True, exist_ok=True)
            backup = backups / str(i) if target.exists() else None
            if backup:
                os.replace(target, backup)
            completed.append((target, backup))
            if source is not None:
                os.replace(source, target)
    except BaseException:
        for target, backup in reversed(completed):
            target.unlink(missing_ok=True)
            if backup:
                os.replace(backup, target)
        raise


def _daily_archives(previous, report, *, fd_only):
    """Keep failed attempts by source until a committed retry, within one Beijing day."""
    day = instant(report["observed_utc"]).astimezone(BEIJING).date().isoformat()
    run = report["run_id"].removesuffix("-fd") if fd_only else report["run_id"]
    notes = {
        source: note
        for source, note in previous.get("daily_archives", {}).items()
        if note["date_beijing"] == day
        and (note["run_id"] == run or (note["failures"] and not note["recovered"]))
    }
    if report["mode"] != "daily":
        return notes

    source = "fd" if fd_only else "apif"
    failures = list(notes.get(source, {}).get("failures", ()))
    failed = report.get("archive_failed", False)
    if failed:
        failures.append(
            dict(
                run_id=run,
                observed_utc=report["observed_utc"],
                reason_codes=[archive_failure_code(report)],
            )
        )
    rejected = report["rejected_rows"]
    if failures or rejected:
        saved = report["inserted"] > 0
        if fd_only:
            saved = report.get("fd_saved", report.get("reused_files", 0) > 0)
        notes[source] = dict(
            date_beijing=day,
            run_id=run,
            observed_utc=report["observed_utc"],
            failures=failures,
            recovered=bool(failures and not failed and saved),
            inserted=report["inserted"],
            rejected_rows=rejected,
        )
    return notes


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
    previous = collection.get("stats", {})
    if notes := _daily_archives(previous, report, fd_only=fd_only):
        report = {**report, "daily_archives": notes}
    if fd_only:
        # The same workflow can run an FD-only batch after the APIF batch.
        carried = {
            key: previous[key]
            for key in ("daily_injuries", "daily_statistics", "stats_progress")
            if isinstance(previous, dict) and key in previous
        }
        report = {**carried, **report}
    return {**collection, "stats": report}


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
    import_lineups=False,
    resume=True,
    max_requests=7000,
    fixture_batch_charge=None,
    publish_checkpoint=None,
    team_corrections=(),
    client_factory=StatsClient,
    fd_factory=FootballDataCoUk,
):
    database, archive = Path(database), Path(archive)
    tail = phase == "tail"
    if include_people and not tail:
        raise ValueError("球队资料必须排在日报后的技术补采")
    if tail and (not daily or tail_budget is None):
        raise ValueError("历史补采需要独立的停止策略")
    if publish_checkpoint is not None and not tail:
        raise ValueError("只允许日报后补采发布检查点")
    if fixture_batch_charge is not None and (
        not daily or type(fixture_batch_charge) is not int or not 1 <= fixture_batch_charge < 20
    ):
        raise ValueError("批量技术请求须使用已核对的每日班或补采班计费")
    original = archive_info(archive)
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
    destination = None
    if publish_checkpoint is None:
        # Daily API-Football and FD each enter here as independent publications.
        try:
            destination = _select_release(release, now)
        except _ReleaseSelectionError as exc:
            code = reason_code(exc, "archive_upload")
            add_issue(report, "archive", "archive_upload", code)
            report.update(archive_failed=True, errors=[str(exc)])
            if tail:
                report.update(tail_stop="archive_failed", requests_by_beijing_day={})
            for key in ("daily_injuries", "daily_statistics"):
                if key in report:
                    report[key]["reason_codes"] = [code]
            if daily and not tail:
                report["archive_failure_code"] = code
                _quota_only(database, archive, original, report, fd_only=fd_only)
            write_daily_summary(report, fd_only=fd_only)
            return report
        report["release_tag"] = destination.tag
    with (
        TemporaryDirectory(prefix="stats-stage-", dir=database.parent.parent) as temp,
        ExitStack() as contexts,
    ):
        root = Path(temp)
        shard_cache = root / "history-shards"
        staged = root / "data" / database.name
        shutil.copytree(database.parent, staged.parent)
        raw_root = root / "tail-raw" if publish_checkpoint is not None else staged.parent / "raw"
        assets = root / "assets"
        assets.mkdir()
        state = staged.parent / "state"
        state.mkdir(exist_ok=True)
        cursor_path = staged.parent / CURSOR_FILE
        audit_path = staged.parent / AUDIT_FILE
        cursor = load_cursor(cursor_path)
        batch_mode = fixture_batch_charge is not None
        if batch_mode:
            requeue_batch_exclusions(cursor)
        source = client_factory(
            store=RawStore(raw_root),
            quota_path=quota_path,
            max_requests=max_requests,
            # Post-digest tail follows its own quota stops. Daily collection can recheck.
            quota_run_id=None if tail else run_id,
        )
        tail_requests = Counter()
        day_fixture_counts = Counter()
        completed_single_fixtures = set()
        people_in_progress = False
        current_archive = original
        saved_requests = saved_fixtures = saved_people_requests = saved_batches = 0
        saved_half_requests = 0
        half_store = None
        include_halves = (
            tail and stats_halves.COLLECT_HALVES and "statistics" in selection["endpoints"]
        )
        checkpoint_number = 1
        saved_file_counts = (0, 0, 0)
        saved_records = None
        checkpoint_started = None
        need_admission = True
        if fixture_batch_charge is not None:
            report["fixture_batch"] = {"charge": fixture_batch_charge, "requests": 0}
        if tail:
            report["requests_by_beijing_day"] = tail_requests

            def tail_checkpoint(stamp):
                nonlocal need_admission
                remaining = source.quota.describe()["remaining_quota"]
                if publish_checkpoint is not None and need_admission:
                    reason = tail_budget.before_batch(stamp, remaining, count=source.request_count)
                    need_admission = False
                else:
                    reason = tail_budget.check(stamp, source.request_count, remaining)
                if reason:
                    raise TailPaused(reason)

            def before_tail_request(stamp):
                nonlocal destination, checkpoint_started
                tail_checkpoint(stamp)
                if destination is None:
                    destination = _select_release(release, source.now())
                    # Pagination and retries can pass the cutoff while choosing a library.
                    tail_checkpoint(source.now())
                # Admission can precede restoring personnel rows. Time only collection.
                if publish_checkpoint is not None and checkpoint_started is None:
                    checkpoint_started = source.now()

            source.batch_preflight = before_tail_request
        stopped = None
        restored_scoped_snapshot = {}
        saved_observations = {}
        lineup_state = None
        period_relabel = corrections = None
        period_rechecks = {}
        period_receipts = {}
        injury_relink_dirty = False
        fixture_proofs = dict(proofs=0, same_match_groups=0, double_scored_groups=0)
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
            return f"release:{destination.tag}/stats-raw-{asset_run_id()}.zip#{relative}"

        def asset_run_id():
            return run_id if publish_checkpoint is None else f"{run_id}-cp-{checkpoint_number:03d}"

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
                and not item.get("period_recheck")
                and item["endpoint"] == "statistics"
                and item["league"] in xg_leagues
                and item["season"] >= 2024
            )

        def previously_collected(item):
            return (
                item["phase"] == "history"
                and not item.get("period_recheck")
                and already_observed(item, saved_observations)
                and (not needs_xg(item) or item["fixture_id"] in complete_xg)
            )

        def prepare(item, context):
            if daily and stopped:
                return False  # Keep unattempted work discoverable without filling the cursor.
            old = cursor["records"].get(item["key"], {})
            if old.get("outcome") == "ok" and old.get("unit", {}).get("period_recheck"):
                # A terminal recheck (including an unknown status) is not an xG retry.
                return False
            if (
                needs_xg(item)
                and old.get("outcome") == "ok"
                and item["fixture_id"] not in complete_xg
            ):
                record(cursor, item, "pending", now, reason="XG_MISSING")
            if previously_collected(item):
                return False
            if (
                item.get("period_recheck")
                and old.get("outcome") == "ok"
                and not old.get("unit", {}).get("period_recheck")
            ):
                record(cursor, item, "pending", now, reason="原单项回答缺少结束方式")
            if item["key"] not in cursor["records"]:
                record(cursor, item, "pending", now)
            if not due(
                item,
                cursor,
                now,
                daily=daily,
                review_errors=tail,
                retry_batch_empty=batch_mode and tail,
            ):
                return False
            reason = unsupported(
                item, cursor, context, permission_only=batch_mode or item["phase"] == "pregame"
            )
            if reason:
                record(cursor, item, "unsupported", now, reason=reason, review_errors=tail)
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
                    cursor,
                    item,
                    "error",
                    now,
                    reason="索引缺少已归档 fixture 上下文；先运行 index",
                    review_errors=tail,
                )
                add_issue(report, item["provider"], endpoint, "FIXTURE_CONTEXT_MISSING")
                return False
            if (
                endpoint in ("statistics", "events", "lineups", "players")
                and item["phase"] != "pregame"
                and context["fixture"]["status"]["short"] not in {"FT", "AET", "PEN"}
                and not context.get("direct")
                and not item.get("linked_finished")
            ):
                record(
                    cursor,
                    item,
                    "error",
                    now,
                    reason="完赛 fixture 状态尚未取得，不推断 FT",
                    review_errors=tail,
                )
                add_issue(report, item["provider"], endpoint, "FIXTURE_NOT_FINISHED")
                return False
            return True

        def handle(item, context=None, *, bundled=None, attempted_keys=None, incidental=False):
            nonlocal injury_relink_dirty, stopped
            if bundled is None and not prepare(item, context):
                return
            endpoint = item["endpoint"]
            count, page_count = source.request_count, len(source.pages)
            drop_count = source.drop_status_requests
            path, raw, raw_location, metadata = None, None, None, {}
            try:
                if tail and bundled is None:
                    if endpoint in DETAILS:
                        tail_checkpoint(source.now())
                    else:
                        before_tail_request(source.now())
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
                            **({"injury_index": True} if item.get("injury_index") else {}),
                        )
                        metadata = source.store.load_metadata(path)
                        raw = path.read_bytes()
                        raw_location = location(path)
                    else:
                        raw, provenance, block, context = bundled
                        metadata = {
                            "status_code": 200,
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
                    if incidental and parsed["outcome"] == "empty":
                        # This endpoint did not trigger a request. Keep its last receipt
                        # and retry clock intact, including metadata-only lineups.
                        return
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
                        if endpoint == "lineups" and not doc.get("errors"):
                            # A malformed roster fails the probe before the storage
                            # parser can write its usual rejection receipt.
                            write_audit(
                                audit_path,
                                [
                                    dict(
                                        endpoint=endpoint,
                                        provider_fixture_id=item["fixture_id"],
                                        league=item["league"],
                                        season=item["season"],
                                        outcome="rejected",
                                        reason="响应无效",
                                        detail=parsed["reason"],
                                        captured_utc=metadata["fetched_at_utc"],
                                        raw_sha256=metadata["sha256"],
                                        raw_location=raw_location,
                                    )
                                ],
                            )
                            result["rejected"] = 1
                    elif (
                        bundled is not None
                        and item.get("period_recheck")
                        and parsed["outcome"] == "empty"
                    ):
                        # An empty block must not append null versions over the single values.
                        result = {}
                    elif endpoint == "index":
                        result = link_archive(
                            staged,
                            path,
                            league_id=item["league_id"],
                            season=item["season"],
                            aliases_path=CONFIG_ROOT / "team_aliases/api_football.json",
                            raw_location=location(path),
                            observed_utc=source.now(),
                        )
                        for key in fixture_proofs:
                            fixture_proofs[key] += result.get(key, 0)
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
                        if updated := result.get("relinked_rows", 0):
                            injury_relink_dirty = True
                            report["injury_relinked_rows"] = (
                                report.get("injury_relinked_rows", 0) + updated
                            )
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
                                verified_batch=True,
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
                        review_errors=tail,
                        response_error=(
                            tail and parsed["outcome"] == "error" and not _supplier_rate_error(raw)
                        ),
                        **(
                            {
                                "batch_empty": parsed["outcome"] == "empty"
                                and parsed["reason"] != "XG_MISSING"
                            }
                            if bundled is not None
                            else {}
                        ),
                    )
                    if (
                        tail
                        and fixture_batch_charge is None
                        and endpoint in DETAILS
                        and parsed["outcome"] == "ok"
                    ):
                        completed_single_fixtures.add(item["fixture_id"])
                    if entry and entry.get("circuit_opened"):
                        write_audit(
                            audit_path,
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
                        review_errors=tail,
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
                    review_errors=tail,
                    response_error=(
                        tail
                        and outcome == "error"
                        and http == 200
                        and raw is not None
                        and isinstance(exc, (ValueError, TypeError, KeyError))
                        and not _supplier_rate_error(raw)
                    ),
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
                if (
                    attempted_keys is not None
                    and source.request_count - count > source.drop_status_requests - drop_count
                ):
                    attempted_keys.add(item["key"])
                if tail and source.request_count > count:
                    day = source.now().astimezone(BEIJING).date().isoformat()
                    tail_requests[day] += source.request_count - count

        def failed_member(item, reason, provenance=None, *, requested=True, response_error=False):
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
                review_errors=tail,
                response_error=response_error,
                **fields,
            )
            report["status"] = "partial"
            code = "AUTHORIZATION_DENIED" if source.last_http in {401, 403} else "RESPONSE_INVALID"
            add_issue(report, "apif", item["endpoint"], code)

        def fetch_fixture_batch(groups, incidental, *, attempted_keys=None):
            nonlocal stopped
            ids = [fixture for fixture, _ in groups]
            items = [pair for _, pairs in groups for pair in pairs]
            # Only first-time work reduces the outstanding fixture count used for ETA.
            queued = {
                item["fixture_id"]
                for item, _ in items
                if not cursor["records"][item["key"]].get("batch_empty")
            }
            started, pages = source.request_count, len(source.pages)
            drop_count = source.drop_status_requests
            path = provenance = None
            rejected_response = False
            try:
                try:
                    path = source.fetch_finished_fixtures(
                        ids, confirmed_charge=fixture_batch_charge
                    )
                except ApifConnectionError:
                    LOG.warning("批量技术数据请求断线，按原额度和限速再问一次")
                    path = source.fetch_finished_fixtures(
                        ids, confirmed_charge=fixture_batch_charge
                    )
                members, problems, provenance = read_batch(
                    path,
                    ids,
                    location(path),
                    direct_fixture_ids={
                        fixture_id for fixture_id, pairs in groups if pairs[0][1].get("direct")
                    },
                )
                rejected_response = True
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
                # read_batch only raises LocalValidationError after validating the
                # archived HTTP 200 original and its request scope.
                rejected_response = (
                    tail
                    and path is not None
                    and isinstance(exc, LocalValidationError)
                    and not _supplier_rate_error(path.read_bytes())
                )
                if not rejected_response:
                    stopped = "RESPONSE_INVALID"
                    if tail:
                        report["tail_stop"] = "collection_failed"
            finally:
                charged = source.request_count - started
                if (
                    attempted_keys is not None
                    and charged > source.drop_status_requests - drop_count
                ):
                    attempted_keys.update(item["key"] for item, _ in items)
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
                    if item["key"] in incidental:
                        continue
                    failed_member(
                        item,
                        problems[fixture_id],
                        provenance,
                        requested=bool(charged),
                        response_error=rejected_response,
                    )
                    continue
                try:
                    bundled = endpoint_view(
                        members[fixture_id],
                        fixture_id,
                        endpoint,
                        context,
                        provenance,
                        linked_finished=item.get("linked_finished", False),
                    )
                except (ValueError, TypeError, KeyError) as exc:
                    failed_member(item, failure_reason(exc), provenance, response_error=True)
                    continue
                handle(item, context, bundled=bundled, incidental=item["key"] in incidental)
                entry = cursor["records"][item["key"]]
                if item.get("period_recheck") and entry.get("batch_empty"):
                    status = bundled[3]["fixture"]["status"]["short"]
                    period_receipts[fixture_id, endpoint] = status, entry
            if tail:
                day_fixture_counts[day_key] += sum(
                    all(
                        cursor["records"][item["key"]].get("outcome") == "ok"
                        or cursor["records"][item["key"]].get("batch_empty")
                        for item, _ in pairs
                    )
                    for fixture_id, pairs in groups
                    if fixture_id in queued
                )

        def collect_finished(pairs, *, attempted_keys=None):
            groups, incidental = [], set()
            for fixture_id, same_fixture in groupby(pairs, key=lambda pair: pair[0]["fixture_id"]):
                available, extras = [], []
                for item, context in same_fixture:
                    if prepare(item, context):
                        available.append((item, context))
                    elif (
                        context
                        and empty_reply(cursor["records"].get(item["key"], {}))
                        and not unsupported(item, cursor, context, permission_only=True)
                        and not previously_collected(item)
                    ):
                        extras.append((item, context))
                if not available:
                    continue
                # Reuse this fixture's answer without adding a fixture to the request.
                incidental.update(item["key"] for item, _ in extras)
                groups.append((fixture_id, available + extras))
                if len(groups) == MAX_FIXTURES:
                    fetch_fixture_batch(groups, incidental, attempted_keys=attempted_keys)
                    save_completed()
                    if stopped:
                        return
                    groups.clear()
                    incidental.clear()
            if groups:
                fetch_fixture_batch(groups, incidental, attempted_keys=attempted_keys)
                save_completed()

        def fixture_work_left(item, context):
            if (
                not context
                or item.get("missed")
                or is_error_review(item, cursor)
                or unsupported(item, cursor, context, permission_only=batch_mode)
            ):
                return False
            if item["phase"] != "pregame" and (
                context["fixture"]["status"]["short"] not in {"FT", "AET", "PEN"}
                and not context.get("direct")
                and not item.get("linked_finished")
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
            nonlocal stopped, people_in_progress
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
                people_in_progress = True
                collect_people(
                    staged,
                    source,
                    now,
                    location,
                    report,
                    checkpoint=tail_checkpoint,
                    requests_by_day=tail_requests,
                    save_completed=save_completed if publish_checkpoint is not None else None,
                )
            except TailPaused as exc:
                stopped = report["tail_stop"] = str(exc)
            except (StatsStopped, QuotaExceeded) as exc:
                stop({"provider": "apif", "endpoint": "all"}, exc)
            finally:
                people_in_progress = False
            counts = report.get("people", {})
            report["inserted"] += counts.get("inserted", 0)
            report["rejected_rows"] += counts.get("rejected", 0)

            return not stopped

        def half_issue(exc):
            nonlocal half_store
            half_store = None
            LOG.warning("半场统计已跳过，错误类型：%s", type(exc).__name__)
            add_issue(report, "apif", "statistics_half", "COLLECTION_FAILED")

        def install_halves(changes):
            with TemporaryDirectory(dir=root) as temporary:
                files = Path(temporary)
                updates = {}
                for path, data in changes.items():
                    source_path = None
                    if data is not None:
                        source_path = files / path.name
                        source_path.write_bytes(data)
                    updates[path] = source_path
                _adopt_files(updates, files / "backups")

        def collect_tail_halves():
            nonlocal stopped, half_store
            try:
                half_store = stats_halves.HalfStore(staged.parent / stats_halves.DIRECTORY)
                with fixture_originals(half_store.packages, release) as read_original:
                    if counts := stats_halves.reread(half_store, read_original):
                        report["half_reread"] = counts
                through = frozen.get("snapshot", {}).get("max_ids", {}).get("match_stats") or 0
                fixtures = stats_halves.eligible_fixtures(
                    staged, selection, now, through_id=through
                )
                work = stats_halves.collect_halves(
                    half_store, fixtures, source, location, report, tail_requests
                )
            except Exception as exc:
                half_issue(exc)
                return
            while half_store is not None:
                try:
                    if next(work, None) is None:
                        return
                except TailPaused as exc:
                    stopped = report["tail_stop"] = str(exc)
                    return
                except (StatsStopped, QuotaExceeded) as exc:
                    stop({"provider": "apif", "endpoint": "statistics_half"}, exc)
                    return
                except _ReleaseSelectionError:
                    raise
                except Exception as exc:
                    half_issue(exc)
                    return
                # Failures publishing a shared checkpoint remain fatal.
                save_completed()

        def season_group(unit):
            item, _ = unit
            return fixture_season_region(
                instant(item["kickoff_utc"]),
                now,
                item["league_id"],
                item["season"],
            )

        def tail_groups(items):
            if not period_rechecks:
                yield from groupby(items, key=season_group)
                return
            groups = {"current": [], "period_recheck": [], "history": []}
            fixtures = {fixture for fixture, _ in period_rechecks}
            for item, context in items:
                if context and item["fixture_id"] in fixtures:
                    if (item["fixture_id"], item["endpoint"]) in period_rechecks:
                        item = dict(item, period_recheck=True)
                    groups["period_recheck"].append((item, context))
                else:
                    groups[season_group((item, context))].append((item, context))
            yield from ((region, pairs) for region, pairs in groups.items() if pairs)

        def collect_tail_queue(items):
            if stopped:
                return
            people_done = False
            for region, group in tail_groups(items):
                if region == "history" and include_people:
                    if not collect_tail_people():
                        return
                    people_done = True
                # The tail queue already excludes the fixtures assigned to daily collection.
                # Check for unattempted work before moving on to people or halves.
                attempted_keys = (
                    set() if include_halves or (region == "current" and include_people) else None
                )
                units = list(group)
                if fixture_batch_charge is not None:
                    collect_finished(units, attempted_keys=attempted_keys)
                else:
                    for item, context in units:
                        handle(item, context, attempted_keys=attempted_keys)
                        save_completed()
                        if stopped:
                            return
                if stopped or (
                    attempted_keys is not None
                    and any(
                        item["key"] not in attempted_keys and fixture_work_left(item, context)
                        for item, context in units
                    )
                ):
                    return
            if include_people and not people_done and not collect_tail_people():
                return
            if include_halves and not stopped:
                collect_tail_halves()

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

        def relink_pending_injuries():
            nonlocal injury_relink_dirty
            from zucai.injuries_storage import relink_injuries

            outcome = relink_injuries(staged)
            if updated := outcome["linked_rows"]:
                injury_relink_dirty = True
                report["injury_relinked_rows"] = report.get("injury_relinked_rows", 0) + updated
            report["unlinked_injuries_by_reason"] = outcome["unlinked_by_reason"]

        def collect_injury_indexes():
            started = source.request_count
            for item in injury_index_units(staged, selection, now):
                handle(item)
                count = source.request_count - started
                if count:
                    report["injury_index_requests"] = count
                save_completed(relink_pending_injuries)
                if stopped:
                    break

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

        def timed(name, operation, *args, **kwargs):
            if publish_checkpoint is None:
                return operation(*args, **kwargs)
            started = monotonic()
            try:
                return operation(*args, **kwargs)
            finally:
                LOG.info("补采存档 %s %.3f 秒", name, monotonic() - started)

        def save_progress():
            nonlocal stage
            linkage = link_gaps(staged, source.now())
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
                report["stats_progress"]["link_gaps"] = linkage
            if not daily and any(row["outcome"] == "error" for row in cursor["records"].values()):
                report["status"] = "partial"
                if not report.get("reason_codes"):
                    add_issue(report, "all", "all", "COLLECTION_FAILED")
            summary = coverage(cursor, now)
            from zucai.identity_inventory import split_counts

            summary["split_identities"] = split_counts(staged)
            summary.update(fd_coverage(staged, review_day=source.now().astimezone(BEIJING).date()))
            prior_coverage = state / "stats_coverage.json"
            if prior_coverage.exists():
                prior = json.loads(prior_coverage.read_bytes())
                if "identity_recheck" in prior:
                    summary["identity_recheck"] = prior["identity_recheck"]
                if "pregame_lineups" in prior and lineup_state is None:
                    summary["pregame_lineups"] = prior["pregame_lineups"]
            if lineup_state is not None:
                from zucai.pregame_import import update_coverage

                if not tail or checkpoint_number == 1:
                    update_coverage(staged, lineup_state, cursor, source.now())
                summary["pregame_lineups"] = lineup_state
            summary["link_gaps"] = linkage
            if tail or fixture_batch_charge is not None:
                summary["fixture_progress"] = report["stats_progress"]
            from zucai.stats_availability import annotate_coverage

            annotate_coverage(summary, staged)
            summary["direct_unknown_period"] = unknown_direct_periods(staged)
            stage = "archive_validation"
            audit.flush()
            save_cursor(cursor_path, cursor)
            save_json(state / "stats_coverage.json", summary)
            return summary

        def save_archive(*, final):
            nonlocal destination, stage, current_archive
            nonlocal checkpoint_number, checkpoint_started, need_admission
            nonlocal saved_requests, saved_fixtures, saved_people_requests, saved_batches
            nonlocal saved_half_requests
            nonlocal injury_relink_dirty, period_relabel, saved_file_counts, saved_records
            nonlocal corrections
            started_at = monotonic()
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
            if any(fixture_proofs.values()):
                report["technical_same_match"] = fixture_proofs.copy()
            fresh_periods = bool(period_receipts)
            if fresh_periods:
                from zucai.stats_period_relabel import apply_fresh_periods

                period_relabel = apply_fresh_periods(
                    staged, period_rechecks, period_receipts, period_relabel
                )
                report.setdefault("period_rechecks", []).append(period_relabel.summary)
                write_audit(audit_path, period_relabel.audit)
                period_receipts.clear()
            # Archive failure here leaves all database/audit/cursor edits in this temp dir.
            requests = source.request_count - saved_requests
            people_total = report.get("people", {}).get("requests", 0)
            people_requests = people_total - saved_people_requests
            half_total = report.get("half_statistics", {}).get("requests", 0)
            half_requests = half_total - saved_half_requests
            relabeled = period_relabel is not None and bool(period_relabel.changes)
            corrected = corrections is not None and bool(corrections.changes)
            identity_changed = report["identity"]["merged_teams"] and checkpoint_number == 1
            file_counts = (
                report["downloaded_files"],
                report.get("reused_files", 0),
                report["context_updates"],
            )
            match_or_fd = (
                requests > people_requests + half_requests
                or file_counts != saved_file_counts
                or identity_changed
                or relabeled
                or corrected
                or injury_relink_dirty
                or (checkpoint_number == 1 and report.get("pregame_import", {}).get("inserted"))
            )
            manifest_only = (
                final
                and checkpoint_number > 1
                and not requests
                and not match_or_fd
                and not (half_store is not None and half_store.changed)
                and not restored_scoped_snapshot
                and not fresh_periods
                # Preparing the next fixture can register pending work before a stop.
                and cursor["records"] == saved_records
            )
            if manifest_only:
                needs_release = False
                summary = report["coverage"]
            else:
                summary = timed("算进度", save_progress)
                prior_path = state / "stats_rows_manifest.json"
                previous = json.loads(prior_path.read_bytes()) if prior_path.exists() else None
                if previous and identity_changed:
                    previous["identity_redirects"] = [
                        *previous.get("identity_redirects", []),
                        *report["identity"]["identity_redirects"],
                    ]
                needs_release = (
                    requests or match_or_fd or restored_scoped_snapshot or previous is None
                )
            raw_archives = []
            if needs_release:
                if destination is None:
                    destination = _select_release(release, source.now())
                stage = "archive_upload"
                tag = destination.tag
                if raw_root.exists():
                    raw = timed(
                        "传原件",
                        publish_raw,
                        raw_root,
                        assets,
                        release=release,
                        tag=tag,
                        run_id=asset_run_id(),
                    )
                    if raw is not None:
                        raw_archives.append(raw)
                if match_or_fd or restored_scoped_snapshot or previous is None:
                    timed(
                        "publish_rows",
                        publish_rows,
                        staged,
                        assets,
                        release=release,
                        tag=tag,
                        run_id=asset_run_id(),
                        previous=previous,
                        raw_archives=raw_archives if match_or_fd else (),
                        shard_cache=shard_cache,
                        **({"period_relabel": period_relabel} if relabeled else {}),
                        **({"team_corrections": corrections} if corrected else {}),
                    )
                if people_requests:
                    timed(
                        "publish_people_rows",
                        publish_people_rows,
                        staged,
                        assets,
                        release=release,
                        tag=tag,
                        run_id=asset_run_id(),
                        raw_archives=raw_archives,
                        shard_cache=shard_cache,
                    )
            # Re-reading an old page can change a month even in a zero-request checkpoint.
            if half_store is not None and (half_requests or half_store.changed):
                package = raw_archives[0] if half_requests and raw_archives else None
                try:
                    half_store.write(package, install_halves)
                except Exception as exc:
                    half_issue(exc)
            if destination is not None and (needs_release or publish_checkpoint is None):
                report.update(release_tag=destination.tag, release_usage=destination.usage())
            if not manifest_only and quota_path.exists():
                shutil.copyfile(quota_path, state / quota_path.name)
            snapshot = {key: value for key, value in report.items() if key != "coverage"}
            if people_in_progress:
                people = report.get("people", {})
                snapshot["inserted"] += people.get("inserted", 0)
                snapshot["rejected_rows"] += people.get("rejected", 0)
            fixtures = (
                sum(day_fixture_counts.values())
                if fixture_batch_charge is not None
                else len(completed_single_fixtures)
            )
            if publish_checkpoint is not None:
                snapshot.update(
                    checkpoints_committed=saved_batches + int(requests > 0),
                    saved_requests=source.request_count,
                    saved_fixtures=fixtures,
                )
            # Per-day totals add this run once, even when only the stop reason changes.
            collection = _batch_collection(original, snapshot, fd_only=fd_only)
            stage = "archive_validation"
            with TemporaryDirectory(prefix="stats-publish-", dir=root) as temporary:
                files = Path(temporary)
                feed = files / "feed"
                if manifest_only:
                    meta = {**current_archive, "collection": collection}
                    # Preserve export_feeds' field order so only the tail record changes.
                    feed.mkdir()
                    (feed / MANIFEST).write_text(
                        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                    )
                else:
                    meta = timed(
                        "export_feeds",
                        export_feeds,
                        staged,
                        feed,
                        date.fromisoformat(original["through_beijing"]),
                        run_id,
                        collection=collection,
                        status_collection=daily_collection(collection) if daily else None,
                    )
                    _copy_evidence(raw_root, database.parent / "raw")
                    _copy_evidence(assets, database.parent / "stats_assets")
                if publish_checkpoint is not None:
                    changed_bytes = (feed / MANIFEST).stat().st_size + sum(
                        (feed / key).stat().st_size
                        for key, sha in meta["files"].items()
                        if current_archive["files"].get(key) != sha
                    )
                if final:
                    _adopt(
                        database, staged, archive, feed, meta, current_archive, files / "backups"
                    )
                else:
                    _adopt_files(
                        _feed_updates(archive, feed, meta, current_archive), files / "backups"
                    )
            if publish_checkpoint is not None:
                receipt = {
                    "checkpoint": checkpoint_number,
                    "requests": requests,
                    "fixtures": fixtures - saved_fixtures,
                    "changed_bytes": changed_bytes,
                    "started_at": started_at,
                    "final": final,
                }
                stage = "archive_upload"
                timed("发布脚本", publish_checkpoint, archive, receipt)
                saved_file_counts = file_counts
                saved_requests, saved_fixtures = source.request_count, fixtures
                saved_people_requests = people_total
                saved_half_requests = half_total
                saved_batches += int(requests > 0)
                report.update(
                    checkpoints_committed=saved_batches,
                    saved_requests=saved_requests,
                    saved_fixtures=saved_fixtures,
                )
                current_archive = meta
                if not final:
                    if raw_root.exists():
                        shutil.rmtree(raw_root)
                    shutil.rmtree(assets)
                    assets.mkdir()
                    source.pages.clear()
                    checkpoint_number += 1
                    # record() replaces entries, so keep only a shallow snapshot of the map.
                    saved_records = cursor["records"].copy()
                    checkpoint_started = None
                    need_admission = True
                    destination = None
                    period_relabel = corrections = None
                    injury_relink_dirty = False
                    restored_scoped_snapshot.clear()
            report["coverage"] = summary
            stage = "collection"

        def save_completed(flush=None):
            if (
                publish_checkpoint is None
                or stopped
                or source.request_count == saved_requests
                or (
                    source.request_count - saved_requests < stats_tail.CHECKPOINT_REQUESTS
                    and source.now() - checkpoint_started < stats_tail.CHECKPOINT_INTERVAL
                )
            ):
                return
            if flush is not None:
                flush()
            save_archive(final=False)

        try:
            if tail:
                migrate_review_errors(cursor)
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
            audit = contexts.enter_context(audit_batch(audit_path))
            if original.get("technical_data", {}).get("version") in (2, 3):
                restore_rows(
                    staged,
                    archive,
                    release=release,
                    shard_cache=shard_cache,
                    scoped_snapshot=restored_scoped_snapshot,
                )
            if import_lineups:
                from zucai.pregame_import import import_pending

                prior = state / "stats_coverage.json"
                lineup_state = (
                    json.loads(prior.read_bytes()).get("pregame_lineups", {})
                    if prior.exists()
                    else {}
                )
                intake = import_pending(staged, release, lineup_state, source.now())
                report["pregame_import"] = intake
                report["inserted"] += intake["inserted"]
                LOG.info("赛前首发附件入库 %s", intake)
            if team_corrections:
                from zucai.team_corrections import correct_teams

                corrections = correct_teams(
                    staged, team_corrections, cursor=cursor, now=source.now()
                )
                corrections.audit(state, run_id, team_corrections)
                report["team_corrections"] = dict(
                    changed=sorted({match for match, _ in corrections.changes}),
                    skipped=dict(corrections.skipped),
                )
            if tail:
                from zucai.stats_period_relabel import relabel_periods

                frozen = original.get("technical_data", {})
                period_relabel = relabel_periods(
                    staged,
                    raw_archives=frozen.get("raw_archives", ()),
                    release=release,
                    cursor=cursor,
                    pending=period_rechecks if fixture_batch_charge is not None else None,
                )
                if period_relabel.changes or period_relabel.audit:
                    report["period_relabel"] = period_relabel.summary
                    write_audit(audit_path, period_relabel.audit)
            if batch_mode:
                rejected_rows = set()
                saved_observations = saved_endpoint_observations(
                    audit_path, now, rejected_rows=rejected_rows
                )
                requeue_rejected_rows(cursor, rejected_rows)
            with closing(sqlite3.connect(staged)) as db:
                moved = requeue_moved_fixtures(
                    cursor, dict(db.execute("SELECT match_id,kickoff_utc FROM matches"))
                )
            if moved:
                report["moved_fixture_units"] = moved
            if xg_leagues:
                complete_xg = _complete_xg(staged)
                # Reopen old `ok` statistics before queue ordering, so missing
                # xG is retried alongside other unfinished work under the same cap.
                for entry in list(cursor["records"].values()):
                    item = entry["unit"]
                    if (
                        entry["outcome"] == "ok"
                        and not item.get("period_recheck")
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
                from zucai.stats_captured_fd import ingest_captured_files, weekly_fd_saved

                stage = "fd_raw"
                cached = ingest_captured_files(staged, raw_root, selection, now, cursor, location)
                # Lineups stored above already count as rows of this batch.
                report.update(cached, inserted=report["inserted"] + cached["inserted"])
                if fd_only and cursor.get("fd_weekly_keys"):
                    report["fd_saved"] = not cached.get("unavailable_files") and weekly_fd_saved(
                        cursor
                    )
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
            report["context_updates"], report["context_batch_pages_skipped"] = (
                (0, 0)
                if tail
                else refresh_context(
                    staged,
                    raw_root,
                    location,
                    observed_utc=source.now(),
                    proof_report=fixture_proofs,
                )
            )

            def detail_queue():
                return resume_units(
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

            def queue_ids():
                return {item["fixture_id"] for item, _ in detail_queue()}

            if tail:
                with fixture_originals(frozen.get("raw_archives", ()), release) as read_original:
                    recheck = retry_fixture_links(
                        staged,
                        raw_root,
                        read_original=read_original,
                        observed_utc=source.now(),
                        queue_ids=queue_ids,
                    )
                if "identity_recheck" in recheck:
                    report["identity_recheck"] = recheck["identity_recheck"]
                report["context_updates"] += recheck["index_updates"]
                for key in fixture_proofs:
                    fixture_proofs[key] += recheck[key]
                if recheck["unavailable_originals"]:
                    report["fixture_link_originals_unavailable"] = recheck["unavailable_by_reason"]
            stage = "collection"
            relink_pending_injuries()
            if tail:
                collect_injury_indexes()
                if report.get("injury_index_requests"):
                    relink_pending_injuries()
            injuries_waiting = daily_injuries is not None and phase == "recent"
            if daily_injuries is not None and not injuries_waiting:
                collect_injuries(injuries)
            fixture_queue = detail_queue()
            if tail and (include_people or include_halves or period_rechecks):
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
                        and not unsupported(
                            item, cursor, context, permission_only=item["phase"] == "pregame"
                        )
                    ):
                        add_issue(report, item["provider"], item["endpoint"], injury_stop)
                        break
                    handle(item, context)
                    save_completed()
                    if tail and stopped:
                        break
            if injuries_waiting:
                collect_injuries(injuries)
            if not daily:
                collect_injuries(injury_units(selection))
            save_archive(final=True)
            source.session.close()
            write_daily_summary(report, fd_only=fd_only)
            return report
        except Exception as exc:
            source.session.close()
            # Name the kind of failure in the run log. Only the class name: the text of a
            # request error can carry a signed download address.
            LOG.warning("技术归档失败，错误类型：%s", type(exc).__name__)
            if isinstance(exc, _ReleaseSelectionError):
                stage = "archive_upload"
                error = str(exc)
            else:
                error = "技术归档失败，该批数据库/游标未提交：" + failure_reason(exc)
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
                errors=[error],
            )
            if destination is not None:
                report.update(release_tag=destination.tag, release_usage=destination.usage())
            if tail:
                report.update(tail_stop="archive_failed", observed_utc=source.now().isoformat())
            report.pop("stats_progress", None)
            report.pop("fd_saved", None)  # The staged cursor was rolled back.
            if daily and not tail:
                report["archive_failure_code"] = code
            update_daily_report(failure=code)
            if publish_checkpoint is None:
                _quota_only(database, archive, original, report, fd_only=fd_only)
            else:
                # The remote ref may already have moved despite a lost push response.
                report.update(
                    checkpoints_committed=saved_batches,
                    saved_requests=saved_requests,
                    saved_fixtures=saved_fixtures,
                )
            write_daily_summary(report, fd_only=fd_only)
            return report
