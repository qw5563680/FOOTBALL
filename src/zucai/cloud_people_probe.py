"""Manual, bounded team-level APIF evidence; no roster or result rows are imported."""

import csv
import json
import os
import re
import sqlite3
import time
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from zucai.cloud_apis import failure_reason
from zucai.cloud_probe import require_probe_actions
from zucai.github_api import GitHubRateLimited
from zucai.predict.seasons import season_bounds, season_for
from zucai.sources.apif_quota import QuotaExceeded
from zucai.sources.apif_stats import instant
from zucai.sources.base import RawStore, _atomic_write
from zucai.sources.fd_audit import append_unique
from zucai.stats_client import PEOPLE_ENDPOINTS, PEOPLE_PROBE_LIMIT, StatsClient, StatsStopped
from zucai.stats_probe import _fields
from zucai.stats_release import (
    ReleaseRejectedError,
    ReleaseStore,
    publish_raw,
    validate_name,
    write_release_summary,
)

LEAGUES = ("英超", "西甲", "意甲", "德甲", "德乙", "英甲", "日职", "中超")
NATIONAL = ("欧国联", "国际友谊赛")
CUPS = ("英足总杯", "葡萄牙杯")
CATEGORIES = LEAGUES + NATIONAL + CUPS
AUDIT_FILE = "state/audit/apif_people_probes.csv"
ASSET_FILE = "state/audit/apif_people_probe_assets.csv"
QUOTA_FILE = "state/api_football_quota.json"
AUDIT_FIELDS = (
    "run_id",
    "observed_utc",
    "category",
    "team_id",
    "match_id",
    "endpoint",
    "phase",
    "parameters",
    "http",
    "errors",
    "results",
    "paging",
    "field_paths",
    "null_fields",
    "details",
    "raw_sha256",
    "raw_path",
    "elapsed_ms",
    "requests",
    "remaining_quota",
    "daily_headers",
    "charged",
    "outcome",
    "reason",
)
ASSET_FIELDS = ("run_id", "tag", "name", "sha256", "size", "checksums_name", "checksums_sha256")


@dataclass(frozen=True)
class TeamSample:
    category: str
    team_id: int | None = None
    match_id: str = ""


def _positive_id(value):
    return type(value) is int and value > 0


def _provider_team(row, side):
    ids = set()
    if row["source"] == "apif" and re.fullmatch(r"apif:[1-9][0-9]*", row["match_id"]):
        prefix = f"apif:{row['league']}:team:"
        names = (row[f"{side}_name"], *json.loads(row[f"{side}_aliases"]))
        ids.update(
            int(label.rsplit(":", 1)[1])
            for label in names
            if re.fullmatch(rf"(?:apif:team:|{re.escape(prefix)})[1-9][0-9]*", label)
        )
    index_id = row[f"{side}_provider_id"]
    if _positive_id(index_id):
        ids.add(index_id)
    return next(iter(ids)) if len(ids) == 1 else None


def sample_teams(database, cutoff):
    """Resolve one finished home side per category from same-match APIF evidence."""
    stamp = instant(cutoff).isoformat(timespec="microseconds").replace("+00:00", "Z")
    query = f"""
        SELECT m.match_id,m.source,m.league,m.kickoff_utc,m.home_team_id,m.away_team_id,
               h.name AS home_name,h.aliases AS home_aliases,
               a.name AS away_name,a.aliases AS away_aliases,
               i.home_provider_id,i.away_provider_id
        FROM matches m JOIN teams h ON h.id=m.home_team_id JOIN teams a ON a.id=m.away_team_id
        LEFT JOIN apif_fixture_index i ON i.match_id=m.match_id AND i.league=m.league
            AND i.home_team_id=m.home_team_id AND i.away_team_id=m.away_team_id
        WHERE m.status='finished' AND m.kickoff_utc<?
            AND m.league IN ({",".join("?" for _ in CATEGORIES)})
        ORDER BY m.kickoff_utc DESC,m.match_id ASC
    """
    with closing(sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        rows = con.execute(query, (stamp, *CATEGORIES)).fetchall()

    club_ids, club_provider_ids = set(), set()
    # Cup eligibility uses positive membership evidence from both sides in the active league season.
    starts = {
        league: instant(cutoff).replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        if league == "中超"
        else season_bounds(season_for(stamp, league), league)[0]
        for league in LEAGUES
    }
    for row in rows:
        if row["league"] in starts and instant(row["kickoff_utc"]) >= starts[row["league"]]:
            for side in ("home", "away"):
                club_ids.add(row[f"{side}_team_id"])
                if (provider := _provider_team(row, side)) is not None:
                    club_provider_ids.add(provider)
    selected = {}
    for row in rows:
        category = row["league"]
        if category in selected or (provider := _provider_team(row, "home")) is None:
            continue
        if category in CUPS and (row["home_team_id"] in club_ids or provider in club_provider_ids):
            continue
        selected[category] = TeamSample(category, provider, row["match_id"])
    return [selected.get(category, TeamSample(category)) for category in CATEGORIES]


def _dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _objects(value):
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _path_value(row, *path):
    for key in path:
        row = row.get(key) if isinstance(row, dict) else None
    return row


def _date_format(value):
    if not isinstance(value, str):
        return type(value).__name__
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return "YYYY-MM-DD"
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T.*", value):
        return "ISO-8601 datetime"
    return "其他字符串"


def _details(endpoint, rows, team_id):
    if endpoint == "coachs":
        careers = [item for coach in rows for item in _objects(coach.get("career"))]
        own = [row for row in careers if str(_path_value(row, "team", "id")) == str(team_id)]
        latest = sorted(own, key=lambda row: str(row.get("start") or ""), reverse=True)[:3]
        return dict(
            coaches=len(rows),
            career_rows=len(careers),
            ongoing_career_rows=sum("end" in row and row["end"] in (None, "") for row in careers),
            latest_tenures=[{name: row.get(name) for name in ("start", "end")} for row in latest],
            date_formats=sorted(
                {
                    _date_format(row.get(k))
                    for row in careers
                    for k in ("start", "end")
                    if row.get(k) not in (None, "")
                }
            ),
        )
    if endpoint == "transfers":
        transfers = [item for player in rows for item in _objects(player.get("transfers"))]
        dates = sorted(
            row["date"] for row in transfers if _date_format(row.get("date")) == "YYYY-MM-DD"
        )
        return dict(
            players=len(rows),
            transfer_rows=len(transfers),
            earliest_date=dates[0] if dates else None,
            latest_date=dates[-1] if dates else None,
            missing_dates=sum(row.get("date") in (None, "") for row in transfers),
            missing_in_team=sum(
                _path_value(row, "teams", "in", "id") in (None, "") for row in transfers
            ),
            missing_out_team=sum(
                _path_value(row, "teams", "out", "id") in (None, "") for row in transfers
            ),
            date_formats=sorted(
                {
                    _date_format(row["date"])
                    for row in transfers
                    if row.get("date") not in (None, "")
                }
            ),
            types=dict(
                Counter(str(row["type"]) for row in transfers if row.get("type") not in (None, ""))
            ),
        )
    players = [item for team in rows for item in _objects(team.get("players"))]
    return dict(
        players=len(players),
        missing_player_ids=sum(p.get("id") in (None, "") for p in players),
        has_number=any(p.get("number") not in (None, "") for p in players),
        has_position=any(p.get("position") not in (None, "") for p in players),
    )


def _inspect(row, body, team_id):
    if not isinstance(body, dict):
        row.update(outcome="error", reason="API JSON 不是对象")
        return
    result, paging = body.get("response"), body.get("paging")
    row.update(
        errors=_dump(body.get("errors")), results=_dump(body.get("results")), paging=_dump(paging)
    )
    paths = list(_fields(result))
    row.update(
        field_paths=_dump(sorted({key for key, _ in paths})),
        null_fields=_dump(sorted({key for key, value in paths if value in (None, "")})),
    )
    if row["endpoint"] == "status":
        return
    if body.get("errors") not in ([], {}):
        row.update(outcome="error", reason="API errors 非空或缺失，详见 errors 列和原件")
        return
    params = body.get("parameters")
    if (
        body.get("get") != row["endpoint"]
        or not isinstance(params, dict)
        or set(params) - {"team", "page"}
        or str(params.get("team")) != str(team_id)
        or str(params.get("page", 1)) != "1"
        or not isinstance(paging, dict)
        or type(paging.get("current")) is not int
        or paging["current"] != 1
        or type(paging.get("total")) is not int
        or paging["total"] < 1
        or not isinstance(result, list)
        or any(not isinstance(item, dict) for item in result)
        or type(body.get("results")) is not int
        or body["results"] != len(result)
        or row["endpoint"] == "players/squads"
        and any(
            _path_value(item, "team", "id") is not None
            and str(_path_value(item, "team", "id")) != str(team_id)
            for item in result
        )
    ):
        row.update(outcome="error", reason="端点、请求球队或第一页响应结构待核")
        return
    row["details"] = _dump(_details(row["endpoint"], result, team_id))
    if not result:
        row.update(outcome="empty", reason="响应为空，不能据此判断权限")


def _quota_observation(meta):
    daily = meta["quota_headers"]
    try:
        limit = int(daily["x-ratelimit-requests-limit"])
        remaining = int(daily["x-ratelimit-requests-remaining"])
    except (ValueError, KeyError):
        return None
    if 0 <= remaining <= limit:
        return instant(meta["fetched_at_utc"]).date(), limit, remaining
    return None


def _charge(before, after):
    if before and after and before[:2] == after[:2] and before[2] - after[2] in (0, 1):
        return before[2] - after[2]
    return ""


def _request_observation(client, run_id, endpoint, *, sample=None, phase="sample"):
    row = dict.fromkeys(AUDIT_FIELDS, "")
    team_id = sample.team_id if sample else None
    row.update(
        run_id=run_id,
        observed_utc=client.now().isoformat(),
        endpoint=endpoint,
        phase=phase,
        category=sample.category if sample else "",
        team_id=team_id or "",
        match_id=sample.match_id if sample else "",
        parameters=_dump(dict(team=str(team_id)) if sample else {}),
        outcome="ok",
    )
    client.last_http = None
    client.pages = []
    before, started = client.request_count, time.monotonic()
    status, raw_quota, error, stop = None, None, None, False
    try:
        if sample is None:
            status = client.status()
            row["details"] = _dump(status)
        else:
            client.fetch_people(endpoint, team_id=team_id)
    except Exception as exc:
        error = client.stopped or failure_reason(exc)
        stop = (
            sample is None or bool(client.stopped) or isinstance(exc, (QuotaExceeded, StatsStopped))
        )
    row.update(
        http=client.last_http or "",
        elapsed_ms=round((time.monotonic() - started) * 1000, 3),
        requests=client.request_count - before,
    )
    if client.pages:
        try:
            path = client.pages[-1]
            meta = client.store.load_metadata(path)
            row.update(
                http=meta["status_code"],
                observed_utc=meta["fetched_at_utc"],
                raw_sha256=meta["sha256"],
                raw_path=path.relative_to(client.store.root).as_posix(),
                daily_headers=_dump(meta["quota_headers"]),
            )
            raw_quota = _quota_observation(meta)
            _inspect(row, json.loads(path.read_bytes()), team_id)
        except (OSError, ValueError, TypeError, KeyError):
            error, stop = "安全原件或 sidecar 读取失败", True
    elif row["requests"]:
        error, stop = error or "响应未能安全归档", True
    try:
        row["remaining_quota"] = client.quota.describe()["remaining_quota"]
    except ValueError as exc:
        error, stop = failure_reason(exc), True
    if error or client.stopped:
        row.update(outcome="error", reason=client.stopped or error)
        stop |= bool(client.stopped)
    return row, status, raw_quota, stop


def _save_row(audit, report, row):
    token = os.environ.get("API_FOOTBALL_KEY", "").strip()
    if token:
        row = {
            key: value.replace(token, "[redacted]") if isinstance(value, str) else value
            for key, value in row.items()
        }
    append_unique(
        audit,
        AUDIT_FIELDS,
        [row],
        lambda r: (r["run_id"], r["category"], r["endpoint"], r["phase"]),
    )
    report["probes"].append(row)
    if row["outcome"] != "ok":
        report["status"] = "partial"


def _billing(report, first, last, first_quota, last_quota):
    rows = [
        row for row in report["probes"] if row["endpoint"] in PEOPLE_ENDPOINTS and row["requests"]
    ]
    if (
        not first
        or not last
        or not first_quota
        or not last_quota
        or first_quota[:2] != last_quota[:2]
    ):
        return
    status_change = last["current"] - first["current"]
    if (
        any(row["charged"] == "" for row in rows)
        or first["limit_day"] != first_quota[1]
        or last["limit_day"] != last_quota[1]
        or first["current"] != first_quota[1] - first_quota[2]
        or last["current"] != last_quota[1] - last_quota[2]
        or first["plan"] != last["plan"]
        or status_change - sum(row["charged"] for row in rows) not in (0, 1)
    ):
        return
    report["billing"] = {
        endpoint: dict(requests=len(counts), counted=sum(counts))
        for endpoint in PEOPLE_ENDPOINTS
        if (counts := [row["charged"] for row in rows if row["endpoint"] == endpoint])
    }


def _probe_report():
    return dict(
        status="complete", probes=[], requests=0, status_requests=0, billing={}, stopped_reason=""
    )


def collect_people_probe(database, run_id, *, now=None):
    require_probe_actions()
    validate_name(run_id)
    root = Path(database).parent
    audit = root / AUDIT_FILE
    report = _probe_report()
    clock = None if now is None else lambda: now
    samples = sample_teams(database, now or datetime.now(UTC))
    categories_by_team = defaultdict(list)
    for sample in samples:
        if sample.team_id is not None:
            categories_by_team[sample.team_id].append(sample)
    client = StatsClient(
        people_probe=True,
        max_requests=PEOPLE_PROBE_LIMIT,
        now=clock,
        store=RawStore(root / "raw"),
        quota_path=root / QUOTA_FILE,
    )
    try:
        row, first, first_quota, stop = _request_observation(
            client, run_id, "status", phase="before"
        )
        _save_row(audit, report, row)
        if stop:
            report["stopped_reason"] = report["probes"][-1]["reason"]
            return report
        previous = first_quota
        for sample in samples:
            if sample.team_id is None:
                row = dict.fromkeys(AUDIT_FIELDS, "")
                row.update(
                    run_id=run_id,
                    observed_utc=client.now().isoformat(),
                    category=sample.category,
                    phase="sample",
                    outcome="skipped",
                    reason="取不到具备可核实 API 编号的已完场主队",
                    requests=0,
                )
                _save_row(audit, report, row)
                continue
            same_team = categories_by_team.pop(sample.team_id, None)
            if same_team is None:
                continue
            sample = TeamSample(
                "、".join(selected.category for selected in same_team),
                sample.team_id,
                ",".join(selected.match_id for selected in same_team),
            )
            for endpoint in PEOPLE_ENDPOINTS:
                row, _, raw_quota, stop = _request_observation(
                    client, run_id, endpoint, sample=sample
                )
                row["charged"] = _charge(previous, raw_quota)
                previous = raw_quota
                _save_row(audit, report, row)
                if stop:
                    report["stopped_reason"] = report["probes"][-1]["reason"]
                    return report
        row, last, last_quota, stop = _request_observation(client, run_id, "status", phase="after")
        row["charged"] = _charge(previous, last_quota)
        _save_row(audit, report, row)
        if stop:
            report["stopped_reason"] = report["probes"][-1]["reason"]
        _billing(report, first, last, first_quota, last_quota)
    finally:
        report["requests"] = client.request_count
        report["status_requests"] = sum(
            row["requests"] for row in report["probes"] if row["endpoint"] == "status"
        )
        client.session.close()
    return report


def write_summary(report):
    if not (path := os.environ.get("GITHUB_STEP_SUMMARY")):
        return
    with Path(path).open("a", encoding="utf-8") as out:
        out.write(f"### API-Football 教练、转会和名单探测（{report['status']}）\n\n")
        out.write(f"发送 {report['requests']} 次，含 /status {report['status_requests']} 次。\n\n")
        for endpoint, counts in report["billing"].items():
            out.write(
                f"- {endpoint}：本次 {counts['requests']} 次中额度计数增加 {counts['counted']}。\n"
            )
        if not report["billing"]:
            out.write("- 计费待核。前后 /status 与逐次额度头须一致才报告计数。\n")
        if report["stopped_reason"]:
            reason = report["stopped_reason"].replace("\n", " ").replace("\r", " ")
            out.write(f"- 停止原因：{reason}\n")
        if report.get("archive_error"):
            recovery = (
                "原件保存在运行附件。" if any(row["raw_path"] for row in report["probes"]) else ""
            )
            out.write(f"- Release 存档未完成：{report['archive_error']}。{recovery}\n")
        for row in report["probes"]:
            if row["outcome"] == "skipped":
                out.write(f"- {row['category']}：取不到。\n")
        out.write(f"\n审计 `{AUDIT_FILE}`，Release 清单 `{ASSET_FILE}`。\n")
    if "release_usage" in report:
        write_release_summary(report["release_usage"])


def archive_people_probe(archive, target, run_id):
    """Publish only append-only audit, asset receipt and shared quota state."""
    from zucai.cloud_feeds import MANIFEST, archive_info, restore_feeds

    require_probe_actions()
    validate_name(run_id)
    base = archive_info(archive)
    manifest_before = (archive / MANIFEST).read_bytes()
    for key in (AUDIT_FILE, ASSET_FILE, QUOTA_FILE):
        path = archive / key
        if path.is_symlink() or not path.resolve().is_relative_to(archive.resolve()):
            raise ValueError("people probe 审计路径越界")
        if path.exists() and key not in base["files"]:
            raise ValueError("people probe 遇到未在清单登记的旧文件")
    if AUDIT_FILE in base["files"]:
        with (archive / AUDIT_FILE).open(encoding="utf-8", newline="") as stream:
            if any(row["run_id"] == run_id for row in csv.DictReader(stream, strict=True)):
                raise ValueError("people probe 运行编号已有审计，须使用新运行编号")
    restore_feeds(archive, target)
    root = target.parent
    raw = root / "raw"
    release = None
    try:
        try:
            release = ReleaseStore()
            selection = release.select_monthly_release(f"stats-raw-{datetime.now(UTC):%Y%m}")
        except (GitHubRateLimited, OSError, RuntimeError, ValueError) as exc:
            report = dict(_probe_report(), status="partial", archive_error=failure_reason(exc))
            write_summary(report)
            return report
        report = collect_people_probe(target, run_id)
        if raw.exists() and any(raw.rglob("*.json")):
            try:
                asset = publish_raw(
                    raw, root / "stats_assets", release=release, tag=selection.tag, run_id=run_id
                )
            except ReleaseRejectedError:
                report.update(
                    status="partial",
                    archive_error="release_rejected",
                    release_usage=selection.usage(),
                )
                write_summary(report)
                return report
            except (GitHubRateLimited, OSError, ValueError) as exc:
                report.update(status="partial", archive_error=failure_reason(exc))
            else:
                check = asset["checksum_asset"]
                receipt = dict(
                    run_id=run_id,
                    **{name: asset[name] for name in ("tag", "name", "sha256", "size")},
                    checksums_name=check["name"],
                    checksums_sha256=check["sha256"],
                )
                append_unique(
                    root / ASSET_FILE, ASSET_FIELDS, [receipt], lambda row: (row["run_id"],)
                )
        report["release_usage"] = selection.usage()
    finally:
        if release is not None:
            release.session.close()
    paths, previous = {}, {}
    for key in (AUDIT_FILE, ASSET_FILE, QUOTA_FILE):
        if not (root / key).is_file():
            continue
        path = archive / key
        paths[key] = (root / key).read_bytes()
        previous[key] = path.read_bytes() if key in base["files"] else None
        if (
            key in (AUDIT_FILE, ASSET_FILE)
            and previous[key] is not None
            and not paths[key].startswith(previous[key])
        ):
            raise ValueError("people probe 不能覆盖既有审计或清单")
    if (archive / MANIFEST).read_bytes() != manifest_before:
        raise ValueError("people probe 期间归档清单被改动")
    try:
        for key, content in paths.items():
            path = archive / key
            path.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write(path, content)
            base["files"][key] = sha256(content).hexdigest()
        base["files"] = dict(sorted(base["files"].items()))
        _atomic_write(
            archive / MANIFEST, (json.dumps(base, ensure_ascii=False, indent=2) + "\n").encode()
        )
    except (OSError, ValueError):
        for key, content in previous.items():
            if content is None:
                (archive / key).unlink(missing_ok=True)
            else:
                _atomic_write(archive / key, content)
        raise
    write_summary(report)
    return report
