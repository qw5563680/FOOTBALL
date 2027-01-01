"""Read-only catalogue planning and the first checkpoint of a technical tail."""

import csv
import io
import json
import logging
import os
import re
import shutil
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from zucai import stats_scope
from zucai.cloud_api_backfill import collect_planned_api_backfill
from zucai.cloud_apis import failure_reason
from zucai.cloud_catalogue import _CatalogueRawStore
from zucai.cloud_catalogue_backfill import (
    _bytes,
    _catalogue,
    _checkpoint_key,
    _safe_path,
    _sha,
    catalogue_scopes,
)
from zucai.cloud_feeds import archive_info, daily_collection, export_feeds
from zucai.league_registry import load_registry, provider_config
from zucai.sources.api_football import ApiFootball
from zucai.sources.apif_ingest import COUNT_KEYS, LIVE, TBD
from zucai.sources.base import _atomic_write
from zucai.stats_batch import _adopt
from zucai.stats_tail import STOP_LABELS

LOG = logging.getLogger(__name__)
BEIJING = ZoneInfo("Asia/Shanghai")
PROGRESS = "state/audit/apif_season_refresh.csv"
CHECKPOINT = "state/catalogue/backfill-checkpoint.json"
FIELDS = (
    "scope",
    "run_id",
    "day",
    "fetched_at_utc",
    "raw_path",
    "raw_sha256",
    "outcome",
    "attempts",
    "unfinished",
    "last_date",
)
LIMIT = 220
UNFINISHED = LIVE | TBD | {"PST"}
METRICS = (
    *COUNT_KEYS,
    "new_linked_jc",
    "new_results",
    "score_corrections",
    "kickoff_changed",
    "new_cancelled",
    "new_fixtures",
)


def active_reason(season, latest, day, evidence=None):
    """Use the directory's latest year even for a manual one-year request."""
    proof = evidence or {}
    start = season.get("start_date")
    last = max(season.get("end_date") or "", proof.get("last_date") or "")
    if not start or not last:
        return "missing_dates"
    if date.fromisoformat(start) > day + timedelta(days=30):
        return "too_early"
    if day > date.fromisoformat(last) + timedelta(days=120):
        return "expired"
    if season["year"] == latest:
        return "latest"
    return "unfinished" if proof.get("unfinished") else "older_finished"


def progress(root):
    path = _safe_path(root, PROGRESS)
    if not path.exists():
        return {}
    rows = {}
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != list(FIELDS):
            raise ValueError("整季刷新进度字段不符")
        for row in reader:
            key = row["scope"]
            row["attempts"] = int(row["attempts"])
            if (
                key in rows
                or row["outcome"] not in {"saved", "unchanged", "failed"}
                or not 1 <= row["attempts"] <= 3
            ):
                raise ValueError("整季刷新进度无效")
            date.fromisoformat(row["day"])
            rows[key] = row
    return rows


def _save_progress(root, rows):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=FIELDS)
    writer.writeheader()
    writer.writerows(rows[k] for k in sorted(rows))
    path = _safe_path(root, PROGRESS)
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, out.getvalue().encode())


def _evidence(root, proof):
    relative = proof["raw_path"]
    if not re.fullmatch(
        r"state/catalogue/[A-Za-z0-9_-]+/backfill/api-football/[\d-]+/[\w.-]+\.json",
        relative,
    ):
        raise ValueError("整季原件路径无效")
    path = _safe_path(root, relative)
    meta = json.loads(_safe_path(root, relative + ".meta.json").read_bytes())
    raw = path.read_bytes()
    if _sha(raw) != proof["raw_sha256"] or meta["sha256"] != proof["raw_sha256"]:
        raise ValueError("整季原件 SHA 不符")
    doc = json.loads(raw)
    params, games = doc["parameters"], doc["response"]
    scope = proof["scope"]
    if (
        doc["get"] != "fixtures"
        or f"{params['league']}/{params['season']}" != scope
        or not isinstance(games, list)
        or any(f"{g['league']['id']}/{g['league']['season']}" != scope for g in games)
    ):
        raise ValueError("整季原件赛事或赛季不符")
    fetched = datetime.fromisoformat(meta["fetched_at_utc"])
    if fetched.tzinfo is None:
        raise ValueError("原件缺少采集时区")
    fixtures = [g["fixture"] for g in games]
    return dict(
        raw_path=relative,
        raw_sha256=meta["sha256"],
        original_utc=fetched.astimezone(UTC).isoformat(),
        unfinished=sum(f["status"]["short"] in UNFINISHED for f in fixtures),
        last_date=max((f["date"][:10] for f in fixtures), default=""),
    )


def _originals(root, registry, checkpoint, rows):
    """Do not re-key a v2 completion on mapping changes, even in a filtered run."""
    if checkpoint.get("version") != 1 or not isinstance(checkpoint.get("completed"), dict):
        raise ValueError("回填游标损坏，不能假定空进度")
    completed, latest, keys = {}, {}, {}
    for old, proof in checkpoint["completed"].items():
        if proof.get("provider") != "apif":
            completed[old] = proof
            continue
        scope = proof["scope"]
        code, year = scope.split("/")
        evidence = _evidence(root, proof)
        if scope in latest and latest[scope]["original_utc"] >= evidence["original_utc"]:
            continue
        key = old
        if "apif_key_version" not in proof and code in registry["providers"]["apif"]:
            params = dict(league_id=code, season=int(year))
            key = _checkpoint_key("apif", code, params, registry)
            proof = dict(proof, apif_key_version=2)
        if scope in keys:
            del completed[keys[scope]]
        completed[key], keys[scope], latest[scope] = proof, key, evidence
    for scope, row in rows.items():
        if row["raw_path"]:
            evidence = _evidence(root, row)
            if scope not in latest or latest[scope]["original_utc"] < evidence["original_utc"]:
                latest[scope] = evidence
    return completed, latest


def _weekly_cutoff(stamp):
    local = stamp.astimezone(BEIJING)
    monday = local.replace(hour=20, minute=0, second=0, microsecond=0) - timedelta(
        days=local.weekday()
    )
    return monday if local >= monday else monday - timedelta(days=7)


def _last_success(evidence, row):
    # An unchanged response advances the weekly clock without replacing the raw page.
    last = datetime.fromisoformat(evidence["original_utc"])
    if row and row["outcome"] != "failed":
        last = max(last, datetime.fromisoformat(row["fetched_at_utc"]))
    return last


def _queue(candidates, rows, day, *, weekly=None):
    """Charge failures too. An untouched overflow season goes first tomorrow."""
    today = {k: r for k, r in rows.items() if k != "leagues" and r["day"] == day.isoformat()}
    left = max(0, LIMIT - sum(r["attempts"] for r in today.values()))
    skipped = {}
    ready = []
    weekly = weekly or {}

    def priority(scope):
        if scope in weekly:
            return 1, weekly[scope], scope
        return 0, rows.get(scope, {}).get("fetched_at_utc", ""), scope

    for scope in sorted(candidates, key=priority):
        row = today.get(scope)
        if row and row["outcome"] != "failed" and scope not in weekly:
            skipped[scope] = "today"
        elif row and row["attempts"] >= 3:
            skipped[scope] = "attempts"
        elif len(ready) >= left:
            skipped[scope] = "limit"
        else:
            ready.append(scope)
    return ready, skipped


def preview(
    root, day, *, registry=None, checkpoint=None, rows=None, plan=None, directory_root=None
):
    """Read a restored data root or a feed checkout. No DB, network or writes."""
    root = Path(root)
    stamp = (
        day if isinstance(day, datetime) else datetime.combine(day, datetime.min.time(), BEIJING)
    )
    if stamp.tzinfo is None:
        raise ValueError("刷新预演时刻须带时区")
    day = stamp.astimezone(BEIJING).date()
    cutoff = _weekly_cutoff(stamp)
    registry = registry if registry is not None else load_registry()
    if checkpoint is None:
        path = _safe_path(root, CHECKPOINT)
        checkpoint = (
            json.loads(path.read_bytes()) if path.exists() else dict(version=1, completed={})
        )
    rows = progress(root) if rows is None else rows
    directory_root = directory_root or root
    plan = plan or catalogue_scopes(directory_root, "apif", registry=registry)
    catalogue, _ = _catalogue(directory_root, "apif")
    completed, originals = _originals(root, registry, checkpoint, rows)
    active, skip, request, candidates, inactive, reprobe = [], [], [], {}, {}, set()
    weekly, deferred = {}, {}
    for code, params in plan["scopes"]:
        seasons = {s["year"]: s for s in catalogue[code]["seasons"]}
        year, latest = params["season"], max(seasons)
        scope = f"{code}/{year}"
        key = _checkpoint_key("apif", code, params, registry)
        reason = active_reason(seasons[year], latest, day, originals.get(scope))
        if reason in {"latest", "unfinished"}:
            active.append(key)
        (skip if key in completed and key not in active else request).append(scope)
        route = registry["providers"]["apif"][code]
        if route["daily"]:
            continue
        if route.get("history_only"):
            if scope not in originals:
                deferred[scope] = "not_backfilled"
                continue
            if key in active:
                last = _last_success(originals[scope], rows.get(scope))
                if last >= cutoff:
                    deferred[scope] = "this_week"
                    continue
                weekly[scope] = last
        end = seasons[latest].get("end_date")
        if end and day >= date.fromisoformat(end) + timedelta(days=30):
            reprobe.add(code)
        if key in active:
            candidates[scope] = reason
        else:
            inactive[scope] = reason
    ready, skipped = _queue(candidates, rows, day, weekly=weekly)
    skipped.update(deferred)
    return dict(
        refresh={scope: candidates[scope] for scope in ready},
        skipped=skipped,
        inactive=inactive,
        reprobe=sorted(reprobe),
        manual_skip=skip,
        manual_request=request,
        completed=completed,
        originals=originals,
        active=active,
        missing=plan["missing"],
    )


def _response(raw):
    """Compare original array bytes, ignoring changing envelope and HTTP metadata."""
    text = raw.decode("utf-8")
    start = re.search(r'"response"\s*:\s*(?=\[)', text)
    if not start:
        raise ValueError("整季响应缺少数组")
    _, end = json.JSONDecoder().raw_decode(text, start.end())
    return text[start.end() : end]


class _Downloaded:
    """Only return a file that was checked against this exact season request."""

    def __init__(self, source, paths):
        self.source = source
        self.paths = paths

    def fetch_raw(self, *, league_id, season):
        return self.paths[f"{league_id}/{season}"]

    def __getattr__(self, name):
        return getattr(self.source, name)


def _audit_rows(root):
    counts = {}
    for name in ("matches", "scopes"):
        path = root / f"state/audit/apif_identity_{name}.csv"
        counts[name] = 0
        if path.exists():
            with path.open(encoding="utf-8", newline="") as stream:
                counts[name] = sum(1 for _ in csv.DictReader(stream))
    return counts


def _snapshot(database):
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return {
            key: (kickoff, status, (home, away) if home is not None else None)
            for key, kickoff, status, home, away in db.execute(
                """
                SELECT m.match_id, m.kickoff_utc, m.status, r.home_goals, r.away_goals
                FROM matches m LEFT JOIN results r USING(match_id)
                WHERE m.source IN ('apif','jc')
                """
            )
        }


def _changes(database, before, paths, report):
    after = _snapshot(database)
    empty = (None, None, None)
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        linked = dict(
            db.execute(
                "SELECT counterpart_id, match_id FROM matches "
                "WHERE source='jc' AND counterpart_id LIKE 'apif:%'"
            )
        )
    counted = set()
    for item in report["scopes"]:
        totals = report["leagues"][item["code"]]
        for key in (*COUNT_KEYS, "new_linked_jc"):
            totals[key] += item.get(key, 0)
        games = json.loads(paths[item["scope"]].read_bytes())["response"]
        for game in games:
            key = f"apif:{game['fixture'].get('id')}"
            if key in counted:
                continue
            counted.add(key)
            if key in linked and after[linked[key]][2] is not None:
                key = linked[key]
            kickoff, status, old = before.get(key, empty)
            current, state, score = after.get(key, empty)
            totals["new_fixtures"] += int(key not in before and key in after)
            totals["new_results"] += int(old is None and score is not None)
            totals["score_corrections"] += int(old is not None and score not in (None, old))
            totals["kickoff_changed"] += int(kickoff is not None and current not in (None, kickoff))
            totals["new_cancelled"] += int(state == "cancelled" and status != state)


def _import(database, folder, report, source, paths, rows):
    scopes = []
    for scope in paths:
        code, year = scope.split("/")
        scopes.append((code, dict(league_id=code, season=int(year))))
    before = _snapshot(database)
    audit = _audit_rows(database.parent)
    result = collect_planned_api_backfill(
        database,
        report["run_id"],
        provider="apif",
        scopes=scopes,
        source=_Downloaded(source, paths),
        raw_root=source.store.root,
        status_probe=False,
    )
    report["scopes"] = result["scopes"]
    report["errors"].extend(result["errors"])
    _changes(database, before, paths, report)
    for name, count in _audit_rows(database.parent).items():
        report["audit_added"][name] = count - audit[name]
    for item in result["scopes"]:
        scope = item["scope"]
        path = paths[scope]
        target = folder / "backfill" / path.relative_to(source.store.root)
        target.parent.mkdir(parents=True, exist_ok=True)
        for suffix in ("", ".meta.json"):
            src = path.with_name(path.name + suffix)
            shutil.copyfile(src, target.with_name(target.name + suffix))
            report["raw_bytes"] += src.stat().st_size
        # Held and individually rejected rows retain their importer verdict. A failed
        # import, unlike a successfully processed page, is not a comparison baseline.
        if "error" in item or "inserted" not in item:
            continue
        row = rows[scope]
        row.update(
            outcome="saved",
            raw_path=target.relative_to(database.parent).as_posix(),
            raw_sha256=item["raw"]["sha256"],
        )
        evidence = _evidence(database.parent, row)
        row.update(unfinished=evidence["unfinished"], last_date=evidence["last_date"])


def _quota(source):
    return source.quota.describe()["remaining_quota"]


def _download(database, report, source, rows, plan, budget, now):
    day = report["day"]
    paths = {}
    ready = list(plan["refresh"])
    for index, scope in enumerate(ready):
        stamp = now()
        reason = budget.check(stamp, source.request_count, _quota(source))
        if stamp.astimezone(BEIJING).date().isoformat() != day:
            reason = "day_changed"
        if reason:
            report["skipped"][reason] += len(ready) - index
            break
        code, year = scope.split("/")
        report["leagues"].setdefault(code, dict.fromkeys(METRICS, 0))
        previous = plan["originals"].get(scope, {})
        last = rows.get(scope, {})
        row = dict(
            scope=scope,
            run_id=report["run_id"],
            day=day,
            fetched_at_utc=stamp.isoformat(),
            outcome="failed",
            attempts=1 + (last["attempts"] if last.get("day") == day else 0),
            raw_path=previous.get("raw_path", ""),
            raw_sha256=previous.get("raw_sha256", ""),
            unfinished=previous.get("unfinished", 0),
            last_date=previous.get("last_date", ""),
        )
        count = source.request_count
        try:
            # One paid request only. No status probes or unbudgeted pagination.
            params = dict(league_id=code, season=int(year))
            path = source._request(source.request_url(**params), remaining_after=999)
            raw = path.read_bytes()
            doc = source._document(raw, source._scope(**params))
            if doc["paging"]["total"] != 1:
                raise ValueError("整季响应分页，未入库")
            if any(
                f"{g['league']['id']}/{g['league']['season']}" != scope for g in doc["response"]
            ):
                raise ValueError("整季响应混入其他赛事或赛季")
            row["fetched_at_utc"] = source.store.load_metadata(path)["fetched_at_utc"]
            prior = database.parent / previous["raw_path"] if previous else None
            if prior and _response(raw) == _response(prior.read_bytes()):
                row["outcome"] = "unchanged"
                report["unchanged"] += 1
            else:
                paths[scope] = path
        except Exception as exc:
            message = failure_reason(exc)
            report["errors"].append(f"{scope}: {message}")
            if count == source.request_count:
                reason = "quota" if "配额" in message else "collection_failed"
                report["skipped"][reason] += len(ready) - index
                break
            if message == "HTTP 429":
                rows[scope] = row
                report["skipped"]["rate_limited"] += len(ready) - index - 1
                break
        rows[scope] = row
    report["changed"] = len(paths)
    return paths


def _last_read(directory, row):
    # An unchanged response advances the clock without replacing the pointer.
    stamps = [directory.fetched] if directory.fetched else []
    if row.get("fetched_at_utc"):
        stamps.append(datetime.fromisoformat(row["fetched_at_utc"]))
    return max(stamps, default=None)


def _registered(raw, entries):
    return {
        str(item["league"]["id"]): item
        for item in json.loads(raw)["response"]
        if str(item["league"]["id"]) in entries
    }


def _season_rows(item):
    return {
        s["year"]: s
        for s in sorted(
            (item or {}).get("seasons", []),
            key=lambda s: s.get("start") or "9999",
            reverse=True,
        )
    }


def _switch(season, key):
    coverage = season.get("coverage")
    if not isinstance(coverage, dict):
        return "未知"
    group = coverage if key == "injuries" else coverage.get("fixtures")
    value = group.get(key) if isinstance(group, dict) else None
    return "开" if value is True else "关" if value is False else "未知"


def _differences(before, after, entries):
    changes = []
    for code, entry in entries.items():
        label = entry["config"]["league"]
        old, new = before.get(code), after.get(code)
        if new is None:
            if old:
                changes.append(f"{label} 目录里没有")
            continue
        if old and old["league"]["name"] != new["league"]["name"]:
            changes.append(f"{label} 目录改名")

        prev, curr = _season_rows(old), _season_rows(new)
        for year in sorted(prev.keys() | curr.keys()):
            name = f"{label} {year}"
            if year not in curr:
                changes.append(f"{name} 目录里没有这一季")
            elif year not in prev:
                changes.append(f"{name} 新增")
            else:
                a, b = prev[year], curr[year]
                if (a["start"], a["end"]) != (b["start"], b["end"]):
                    changes.append(
                        f"{name} 日期 {a['start']} 至 {a['end']} → {b['start']} 至 {b['end']}"
                    )
                for key, title in (
                    ("statistics_fixtures", "统计"),
                    ("events", "事件"),
                    ("lineups", "首发"),
                    ("statistics_players", "球员"),
                    ("injuries", "伤停"),
                ):
                    prior, current = _switch(a, key), _switch(b, key)
                    if prior != current:
                        changes.append(f"{name} {title} {prior} → {current}")
    return changes


def _weekly_directory(root, scratch, report, source, rows, registry, budget, stamp, directory):
    """Use the manual probe's checks and format. Never change a live pointer here."""
    from zucai import cloud_catalogue as probe

    latest = _safe_path(root, stats_scope.LATEST)
    row = rows.get("leagues", {})
    last = _last_read(directory, row)
    attempts = row["attempts"] if row.get("day") == report["day"] else 0
    if not last or stamp - last < timedelta(days=7) or attempts >= 3:
        return None
    reason = budget.check(stamp, source.request_count, _quota(source))
    if reason:
        report["directory"] = "本班未读，" + STOP_LABELS[reason]
        return None

    current = dict(
        scope="leagues",
        run_id=report["run_id"],
        day=report["day"],
        attempts=attempts + 1,
        raw_path="",
        raw_sha256="",
        outcome="failed",
        # On failure retain the last success for both the weekly and stale clocks.
        fetched_at_utc=last.isoformat(),
        unfinished=0,
        last_date="",
    )
    count = source.request_count
    try:
        path = source._request(probe.APIF_API + "/leagues", name="leagues", remaining_after=999)
        folder = scratch / "state/catalogue" / report["run_id"]
        folder.mkdir(parents=True)
        raw, metadata, proof = probe._archive_response(scratch, folder, "apif", path, source.store)
        parsed = probe.parse_apif_catalogue(raw, raw_path=proof["raw_path"])
        entries = registry["providers"]["apif"]
        pointers = json.loads(latest.read_bytes())
        previous = {}
        if directory.run:
            prior = _safe_path(root, f"state/catalogue/{directory.run}/apif-raw.json")
            previous = _registered(prior.read_bytes(), entries)
        registered = _registered(raw, entries)
        if directory.run and _bytes(previous) == _bytes(registered):
            current["outcome"] = "unchanged"
            report["directory"] = "没变"
            return None
        parsed["provenance"] = proof
        payload = probe._json_bytes(parsed)
        probe._write_new(folder / "apif.json", payload)
        pointers["providers"]["apif"] = dict(
            path=proof["raw_path"].replace("-raw.json", ".json"),
            sha256=_sha(payload),
            raw_sha256=proof["raw_sha256"],
            run_id=report["run_id"],
        )
        _atomic_write(scratch / stats_scope.LATEST, probe._json_bytes(pointers))
        report["directory_changes"] = _differences(previous, registered, entries)
        report["directory"] = "已存新目录"
        current["outcome"] = "saved"
        return scratch
    except Exception as exc:
        message = failure_reason(exc)
        report["errors"].append(f"leagues: {message}")
        report["directory"] = "没有读成，继续用原目录"
        return None
    finally:
        if source.request_count > count:
            if current["outcome"] != "failed":
                current.update(
                    fetched_at_utc=metadata["fetched_at_utc"], raw_sha256=proof["raw_sha256"]
                )
            rows["leagues"] = current


def _directory_notes(directory):
    notes = []
    for (code, year), reason in sorted(directory.bad_dates.items()):
        kept = year in directory.table["season_windows"][code]
        notes.append(f"{code}/{year} {reason}，" + ("沿用代码表日期" if kept else "日期留空"))
    for (code, year), (old, new) in sorted(directory.disjoint.items()):
        notes.append(
            f"{code}/{year} 日期不重叠，沿用 {old[0]} 至 {old[1]}，目录为 {new[0]} 至 {new[1]}"
        )
    for code, year in sorted(directory.duplicates):
        notes.append(f"{code}/{year} 同年重复，选开始日早的")
    return notes


def collect_refresh(database, run_id, budget, *, now, registry=None, quota_path=None, staged=None):
    """Read the current state, then stage writes only if a request was actually sent."""
    from zucai.cloud_stats import require_actions

    require_actions("tail")
    if os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise ValueError("整季刷新仅允许主干补采")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}", run_id):
        raise ValueError("整季刷新运行编号无效")
    root = database.parent
    stamp = now().astimezone(BEIJING)
    day = stamp.date()
    registry = registry if registry is not None else load_registry()
    rows = progress(root)
    relative = f"state/catalogue/{run_id}"
    if _safe_path(root, relative).exists():
        raise FileExistsError("整季刷新运行目录已存在")
    report = dict(
        operation="season-refresh",
        run_id=run_id,
        day=day.isoformat(),
        leagues={},
        scopes=[],
        raw_bytes=0,
        changed=0,
        unchanged=0,
        audit_added={"matches": 0, "scopes": 0},
        errors=[],
    )
    with TemporaryDirectory() as temp:
        source = ApiFootball(
            store=_CatalogueRawStore(temp),
            leagues=provider_config("apif"),
            quota_path=quota_path or root / "state/api_football_quota.json",
            reserve=registry["download_policy"]["daily_reserve"],
        )
        with closing(source.session):
            report["quota_before"] = _quota(source)
            directory = stats_scope.read_directory(root)
            updated = _weekly_directory(
                root, Path(temp) / "new", report, source, rows, registry, budget, stamp, directory
            )
            if updated:
                directory = stats_scope.read_directory(updated)
            plan = preview(root, stamp, registry=registry, rows=rows, directory_root=updated)
            skipped = Counter(plan["skipped"].values())
            skipped["inactive"] = len(plan["inactive"])
            report.update(skipped=skipped, reprobe=plan["reprobe"], missing=plan["missing"])
            report["directory_notes"] = _directory_notes(directory)
            if "leagues: HTTP 429" in report["errors"]:
                skipped["rate_limited"] += len(plan["refresh"])
                paths = {}
            else:
                paths = _download(database, report, source, rows, plan, budget, now)
            report["requests"] = source.request_count
            report["quota_after"] = _quota(source)
            if not report["requests"]:
                return _finish_report(report)

            # Copy only after all requests so the checkpoint includes the actual quota.
            if staged is not None:
                shutil.copytree(root, staged.parent)
                database, root = staged, staged.parent
            folder = _safe_path(root, relative)
            folder.mkdir(parents=True, exist_ok=False)
            if updated:
                for path in (updated / relative).iterdir():
                    shutil.copyfile(path, folder / path.name)
                    report["raw_bytes"] += path.stat().st_size
                _atomic_write(
                    root / stats_scope.LATEST, (updated / stats_scope.LATEST).read_bytes()
                )
            if paths:
                _import(database, folder, report, source, paths, rows)
    _save_progress(root, rows)
    _atomic_write(folder / "backfill.json", _bytes(_finish_report(report)))
    return report


def _finish_report(report):
    report["status"] = "partial" if report["errors"] or report["missing"] else "complete"
    return report


def _summary(report):
    lines = [
        "### 当季比分刷新",
        f"请求 {report['requests']}，额度 {report['quota_before']} → {report['quota_after']}。"
        f"变更 {report['changed']} 季，未变 {report['unchanged']} 季，"
        f"新原件及元数据 {report['raw_bytes']} 字节，"
        f"身份比赛审计净增 {report['audit_added']['matches']} 行，"
        f"范围审计新增 {report['audit_added']['scopes']} 行。",
        "",
        "| 赛事 | 新比分 | 更正比分 | 新入库 | 开球变化 | 取消 | 暂缓 | 疑似 | 拒绝 | 新关联竞彩 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for code, c in report["leagues"].items():
        lines.append(
            f"| {code} | {c['new_results']} | {c['score_corrections']} | {c['new_fixtures']} "
            f"| {c['kickoff_changed']} | {c['new_cancelled']} | {c['held_unbound']} "
            f"| {c['suspected_duplicates']} | {c['rejected_rows']} | {c['new_linked_jc']} |"
        )
    labels = {
        **STOP_LABELS,
        "inactive": "不在进行中",
        "today": "今天已刷",
        "attempts": "今天已试三次",
        "limit": f"每天 {LIMIT} 次上限",
        "not_backfilled": "还没补过",
        "this_week": "本周已采",
        "day_changed": "跨北京日",
    }
    lines.append("")
    for code, count in report["skipped"].items():
        lines.append(f"- {labels[code]}，跳过 {count} 季")
    if report.get("directory"):
        lines.append("- 每周读目录，" + report["directory"])
    for key in ("directory_changes", "directory_notes"):
        lines.extend("- " + note for note in report.get(key, []))
    if report["reprobe"]:
        lines.append(
            "- 目录里还没有新一季的赛事（最新一季结束 30 天以上）：" + "、".join(report["reprobe"])
        )
    for gap in report["missing"]:
        lines.append(f"- {gap['code']} 缺目录范围，{gap['reason']}")
    lines.extend("- " + error for error in report["errors"])
    return "\n".join(lines)


def refresh_before_stats(database, archive, run_id, budget, publish, *, now):
    """Use a checked staging copy so a failed refresh cannot poison the technical batch."""
    detail = ""
    try:
        original = archive_info(archive)
        with TemporaryDirectory(dir=database.parent.parent) as temp:
            root = Path(temp)
            staged = root / "data" / database.name
            report = collect_refresh(database, run_id, budget, now=now, staged=staged)
            detail = _summary(report)
            if not report["requests"]:
                detail += "\n\n本班无比分刷新请求，跳过刷新检查点，继续技术补采。"
                return
            feed = root / "feed"
            collection = original.get("collection", {})
            meta = export_feeds(
                staged,
                feed,
                date.fromisoformat(original["through_beijing"]),
                run_id,
                collection=collection,
                status_collection=daily_collection(collection),
            )
            _adopt(database, staged, archive, feed, meta, original, root / "backups")
        publish(archive)
        detail += "\n\n比分刷新检查点已发布。"
    except Exception as exc:
        detail += f"\n\n比分刷新检查点未确认（{type(exc).__name__}），继续技术补采。"
    finally:
        _write_summary(detail)


def _write_summary(detail):
    LOG.info("%s", detail)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        try:
            with Path(path).open("a", encoding="utf-8") as stream:
                stream.write(f"\n{detail}\n\n")
        except OSError:
            LOG.warning("无法写入比分刷新摘要")


def _already_reported(root, directory, today):
    # Daily Markdown versions are immutable. Do not introduce a second state cursor.
    first = directory.fetched.astimezone(BEIJING).date().isoformat()
    marker = f"目录 {directory.run} 日期不重叠"
    for path in (root / "daily").glob("????-??-??/*.md"):
        if first <= path.parent.name <= today and not path.is_symlink():
            if marker in path.read_text(encoding="utf-8"):
                return True
    return False


def directory_alerts(root, feed, at):
    """One optional digest line. A malformed directory never invalidates the daily report."""
    if stats_scope.LATEST not in feed["files"]:
        return []
    directory = stats_scope.read_directory(root, files=feed["files"])
    if not directory.fetched:
        return ["赛季目录：目录原件读不出来，沿用代码里那张表。"] if directory.stopped else []
    try:
        return _alerts(root, directory, progress(root).get("leagues", {}), at)
    except (OSError, ValueError, KeyError, TypeError):
        LOG.warning("无法核对赛季目录进度")
        return ["赛季目录：无法核对读取进度。"]


def _alerts(root, directory, row, at):
    from zucai.stats_schedule import injury_units, plan

    entries = provider_config("apif")
    today = at.astimezone(BEIJING).date().isoformat()
    notices = []
    if at - _last_read(directory, row) >= timedelta(days=14):
        notices.append("已满 14 天没有成功读取")
    for code, reason in sorted(directory.stopped.items()):
        notices.append(f"{entries[code]['league']} 停住，{reason}")
    for (code, year), reason in sorted(directory.bad_dates.items()):
        relevant = year >= today[:4] or (code, year) in directory.current
        if relevant and year not in directory.table["season_windows"][code]:
            notices.append(f"{entries[code]['league']} {year} {reason}，没有可用日期")
    if (
        directory.disjoint
        and row.get("outcome") == "saved"
        and row.get("run_id") == directory.run
        and not _already_reported(root, directory, today)
    ):
        for (code, year), (old, new) in sorted(directory.disjoint.items()):
            notices.append(
                f"目录 {directory.run} 日期不重叠，{entries[code]['league']} {year} "
                f"保留 {old[0]} 至 {old[1]}，新日期 {new[0]} 至 {new[1]}"
            )
    base = stats_scope._catalogue(stats_scope.CATALOGUE_PATH)
    previous = next(stats_scope._earlier(root, directory.fetched, base["source_sha256"]), {})
    for code, years in sorted(directory.present.items()):
        old = base["leagues"].get(code, {}).keys()
        if code in previous:
            old = old | previous[code][0].keys()
        for year in sorted(old - years):
            notices.append(f"{entries[code]['league']} {year} 目录里没有这一季")
    with stats_scope.use_directory(directory):
        for unit in injury_units(plan(None, None, "injuries", at), at):
            lid, year = unit["league_id"], str(unit["season"])
            if lid in stats_scope.ALWAYS_ASK_INJURIES or str(lid) in directory.stopped:
                continue
            switch = stats_scope.catalogue_supports(lid, year, "injuries")
            if switch is True:
                continue
            older = previous.get(str(lid), ({},))[0]
            flags = base["leagues"].get(str(lid), {}) | older
            if (
                flags.get(year, {}).get("injuries")
                or year not in flags
                and flags.get(str(int(year) - 1), {}).get("injuries")
            ):
                status = "关了" if switch is False else "未确认"
                notices.append(f"{unit['league']} {year} 伤停开关{status}")
    return ["赛季目录：" + "；".join(notices) + "。"] if notices else []
