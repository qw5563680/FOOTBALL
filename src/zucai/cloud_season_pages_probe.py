"""Manual season-page probe. Only Release holds originals, never import fixtures."""

import csv
import json
import logging
import os
import re
from collections import Counter, defaultdict
from datetime import UTC, date, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from zipfile import ZipFile

from zucai.cloud_apis import failure_reason
from zucai.cloud_catalogue import parse_apif_catalogue
from zucai.cloud_probe import require_probe_actions
from zucai.fixture_batch import MAX_FIXTURES, batch_parameters, split_block, unpack_batch
from zucai.github_api import GitHubRateLimited
from zucai.league_registry import load_registry
from zucai.sources.api_football import API, ApiFootball
from zucai.sources.apif_quota import QuotaExceeded
from zucai.sources.apif_stats import envelope, identifier, instant
from zucai.sources.base import RawStore, _atomic_write
from zucai.sources.fd_audit import append_unique
from zucai.sources.football_data import CONFIG_ROOT, read_json
from zucai.stats_release import ReleaseStore, publish_raw, write_release_summary
from zucai.stats_release import sha256 as file_sha256

HISTORY_START = 2023
FIRST_SEASON = 2025
RESERVE = 1000
QUOTA = "state/api_football_quota.json"
ASSETS = "state/audit/apif_season_pages_assets.csv"
ASSET_FIELDS = ("run_id", "tag", "name", "sha256", "size", "checksums_name", "checksums_sha256")
LATEST = "state/catalogue/latest.json"
QUESTIONS = CONFIG_ROOT / "api_football/fixture_questions.json"
WORLD_PAGES = CONFIG_ROOT / "api_football/world_season_pages.json"
MAX_WORLD_PAGES = 150
LOG = logging.getLogger(__name__)


def _skip(code, country, year, registered):
    if code in registered:
        return "已登记"
    if country == "World":
        return "World"
    if year is None:
        return "没有当季"
    if year < FIRST_SEASON:
        return "当季太老"
    return None


def _pick_season(seasons, current, catalogue_day):
    if not current:
        return None
    # Duplicate rows may supply the current flag and the start date separately.
    started = set()
    for season in seasons:
        if season["year"] not in current:
            continue
        try:
            start = date.fromisoformat(season["start"])
        except (TypeError, ValueError):
            continue
        if start <= catalogue_day:
            started.add(season["year"])
    if started:
        return max(started)
    earliest = min(current)
    return max((s["year"] for s in seasons if s["year"] < earliest), default=earliest)


def _listed_pages(plan, originals, registered):
    """Validate the entire World list before any question or season request."""
    entries = read_json(WORLD_PAGES)
    if not isinstance(entries, list):
        raise ValueError("世界赛事清单须为列表")
    catalogue = {row["league_id"]: row for row in plan}
    seen = set()
    pages = []
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"league_id", "name", "seasons"}:
            raise ValueError("世界赛事清单字段无效")
        code = entry["league_id"]
        if type(code) is not int or code <= 0:
            raise ValueError("世界赛事编号须为正整数")
        if code in seen:
            raise ValueError(f"世界赛事编号 {code} 重复")
        seen.add(code)
        if not isinstance(entry["name"], str) or not entry["name"].strip():
            raise ValueError(f"世界赛事 {code} 名称无效")
        if code not in catalogue:
            raise ValueError(f"目录中没有赛事 {code}")
        row = catalogue[code]
        if row["country"] != "World" or str(code) in registered:
            raise ValueError(f"赛事 {code} 不属于 World 或已登记")
        years = entry["seasons"]
        if (
            not isinstance(years, list)
            or not years
            or any(type(year) is not int for year in years)
            or years != sorted(set(years))
        ):
            raise ValueError(f"赛事 {code} 的赛季须为升序且不重复的整数列表")
        if len(pages) + len(years) > MAX_WORLD_PAGES:
            raise ValueError(f"世界赛事清单超过 {MAX_WORLD_PAGES} 页")
        # Listed seasons need only exist, even when the catalogue dates are unusable.
        available = {s["year"] for s in originals[str(code)]}
        for year in years:
            if year not in available:
                raise ValueError(f"目录中没有赛事 {code} 的 {year} 赛季")
            pages.append(dict(row, season=year, skip_reason=None, outcome="pending", listed=True))
    return pages


def season_plan(archive, files):
    """Validate the archived original before looking at any current flags."""
    from zucai.cloud_feeds import CATALOGUE_RUN_ID

    if LATEST not in files:
        raise ValueError("归档缺少最新赛事目录")
    latest = json.loads((archive / LATEST).read_bytes())
    pointer = latest["providers"]["apif"]
    if latest.get("version") != 1 or not re.fullmatch(
        rf"state/catalogue/{CATALOGUE_RUN_ID}/apif\.json", pointer["path"]
    ):
        raise ValueError("接口赛事目录路径无效")
    key = Path(pointer["path"]).with_name("apif-raw.json").as_posix()
    if key not in files:
        raise ValueError("清单缺少接口目录原件")
    raw = (archive / key).read_bytes()
    digest = sha256(raw).hexdigest()
    if digest != pointer["raw_sha256"]:
        raise ValueError("接口赛事目录原件 SHA256 不符")
    meta_key = Path(key).with_name("apif-meta.json").as_posix()
    if meta_key not in files or not (archive / meta_key).is_file():
        raise ValueError("归档缺少接口目录原件元数据")
    meta = json.loads((archive / meta_key).read_bytes())
    if not isinstance(meta, dict) or meta.get("sha256") != digest:
        raise ValueError("接口赛事目录元数据与原件 SHA256 不符")
    try:
        catalogue_day = instant(meta.get("fetched_at_utc")).date()
    except (ValueError, OverflowError) as exc:
        raise ValueError("接口赛事目录采集时间无效") from exc
    # The catalogue parser checks duplicate IDs and completeness. Only the
    # original retains the provider's current flag, including future seasons.
    leagues = parse_apif_catalogue(raw)["leagues"]
    originals = {str(r["league"]["id"]): r["seasons"] for r in json.loads(raw)["response"]}
    registered = load_registry()["providers"]["apif"]
    plan = []
    previous = multiple = 0
    for league in leagues:
        code = league["id"]
        seasons = originals[code]
        entry = registered.get(code)
        if entry and entry.get("history_only") and entry["status"] == "verified":
            years = sorted({s["year"] for s in seasons if s["year"] >= HISTORY_START})
            for year in years:
                plan.append(_planned_page(league, year, None))
            continue
        # Keep the prior catalogue diagnostics. An unregistered route no longer grants a request.
        current = {s["year"] for s in seasons if s.get("current") is True}
        year = _pick_season(seasons, current, catalogue_day)
        skip = _skip(code, league["country"], year, registered)
        if not skip:
            previous += year not in current
            multiple += len(current) > 1
        plan.append(_planned_page(league, year, skip or "未登记"))
    plan.extend(_listed_pages(plan, originals, registered))
    LOG.info("取上一季的 %d 个、几季都标当季的 %d 个", previous, multiple)
    return dict(catalogue=key, raw_sha256=pointer["raw_sha256"], leagues=plan)


def _planned_page(league, year, skip):
    return dict(
        league_id=int(league["id"]),
        name=league["name"],
        country=league["country"],
        type=league["type"],
        season=year,
        skip_reason=skip,
        outcome="skipped" if skip else "pending",
        reason=None,
        http=None,
        api_errors=None,
        results=None,
        raw_sha256=None,
        fixtures=None,
        finished=None,
        teams=None,
        first_date=None,
        last_date=None,
    )


def _question_plan():
    ids = read_json(QUESTIONS)
    if not isinstance(ids, list) or any(type(i) is not int or i <= 0 for i in ids):
        raise ValueError("fixture_questions.json 须为正整数比赛编号列表")
    if len(set(ids)) != len(ids):
        raise ValueError("fixture_questions.json 比赛编号重复")
    ids.sort()
    return [
        dict(
            fixture_ids=ids[start : start + MAX_FIXTURES],
            outcome="pending",
            reason=None,
            http=None,
            raw_sha256=None,
        )
        for start in range(0, len(ids), MAX_FIXTURES)
    ]


def _scope(row):
    if "fixture_ids" in row:
        return batch_parameters(row["fixture_ids"])
    return {"league": str(row["league_id"]), "season": str(row["season"])}


def _summarize_answers(row, doc):
    ids = row["fixture_ids"]
    members, problems, unexpected = unpack_batch(doc, ids)
    if set(doc["parameters"]) != {"ids"}:
        raise ValueError("比赛编号请求范围不符")
    # A verified reply can lack games or event blocks. Preserve those observations
    # separately from the request outcome, without adding teams to the season index.
    events = {}
    for key, member in members.items():
        status, _, count = split_block(member, key, "events")
        events[key] = dict(outcome=status, rows=count)
    answer = "partial" if problems or unexpected else "complete"
    row.update(
        answer=answer if doc["results"] else "empty",
        answered=[i for i in ids if str(i) in members],
        unanswered=[i for i in ids if str(i) in problems],
        unexpected=[int(key) if key is not None else None for key in unexpected],
        problems=problems,
        events=events,
    )


def _summarize(row, doc, teams):
    if "fixture_ids" in row:
        return _summarize_answers(row, doc)
    scope = _scope(row)
    games = envelope(doc, "fixtures", scope)
    if set(doc["parameters"]) != set(scope):
        raise ValueError("赛程请求范围不符")
    seen = set()
    counts = Counter()
    dates = []
    finished = 0
    for game in games:
        fixture = game["fixture"]
        key = identifier(fixture["id"])
        if key in seen or (game["league"]["id"], game["league"]["season"]) != (
            row["league_id"],
            row["season"],
        ):
            raise ValueError("赛程中有重复场号或赛事、赛季不符")
        seen.add(key)
        dates.append(instant(fixture["date"]).date().isoformat())
        finished += fixture["status"]["short"] in {"FT", "AET", "PEN"}
        sides = {identifier(game["teams"][side]["id"], nullable=True) for side in ("home", "away")}
        counts.update(sides - {None})
    row.update(
        fixtures=len(games),
        finished=finished,
        teams=len(counts),
        first_date=min(dates, default=None),
        last_date=max(dates, default=None),
    )
    for team, count in counts.items():
        teams[str(team)].append(
            dict(league_id=row["league_id"], season=row["season"], matches=count)
        )


def _page_key(row):
    if "fixture_ids" in row:
        return ("ids", *row["fixture_ids"])
    return row["league_id"], row["season"]


def _planned(report):
    return [*report.get("questions", ()), *report["leagues"]]


def _resume(archive, files, release, rows, teams):
    """Verify each old ZIP once, and recompute the index from verified member bytes."""
    if ASSETS not in files:
        return
    with (archive / ASSETS).open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != list(ASSET_FIELDS):
            raise ValueError("赛程探测回执字段不符")
        receipts = list(reader)
    wanted = {_page_key(r): r for r in rows if r["outcome"] == "pending"}
    for asset in reversed(receipts):
        run = asset["run_id"]
        key = f"state/catalogue/{run}/season-pages/manifest.json"
        if key not in files:
            raise ValueError("赛程探测附件缺少对应的原件清单")
        manifest = json.loads((archive / key).read_bytes())
        pages = [*manifest.get("questions", ()), *manifest["pages"]]
        candidates = [p for p in pages if p["complete"] and _page_key(p) in wanted]
        if not candidates:
            continue
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "raw.zip"
            release.download(asset["tag"], asset["name"], path)
            if file_sha256(path) != asset["sha256"]:
                continue
            with ZipFile(path) as bundle:
                for page in candidates:
                    pair = _page_key(page)
                    if pair not in wanted or page["name"] != asset["name"]:
                        continue
                    try:
                        raw = bundle.read(page["member"])
                    except KeyError:
                        continue
                    if sha256(raw).hexdigest() != page["raw_sha256"]:
                        continue
                    row = wanted[pair]
                    doc = json.loads(raw)
                    try:
                        _summarize(row, doc, teams)
                    except ValueError:
                        if "fixture_ids" in row:
                            # A manifest entry alone cannot prove which IDs the reply covers.
                            continue
                        raise
                    del wanted[pair]
                    row.update(
                        outcome="reused",
                        source_run=run,
                        http=200,
                        api_errors=doc["errors"],
                        results=doc["results"],
                        raw_sha256=page["raw_sha256"],
                    )


def _request(client, row, teams, raw_root):
    client.pages.clear()
    url = API + "/fixtures?" + urlencode(_scope(row))
    try:
        client._request(url, remaining_after=RESERVE)
    except QuotaExceeded:
        raise
    except (ValueError, OSError) as exc:
        row.update(outcome="failed", reason=failure_reason(exc))
    if not client.pages:
        return None
    path = client.pages[-1]
    meta = client.store.load_metadata(path)
    doc = json.loads(path.read_bytes())
    row.update(http=meta["status_code"], raw_sha256=meta["sha256"])
    if isinstance(doc, dict):
        row.update(results=doc.get("results"), api_errors=doc.get("errors"))
    if row["outcome"] != "failed":
        try:
            _summarize(row, doc, teams)
        except (ValueError, KeyError, TypeError) as exc:
            reason = str(exc) if isinstance(exc, ValueError) else "赛程字段缺失或格式不符"
            row.update(outcome="failed", reason=reason)
        else:
            row["outcome"] = "complete"
    identity = (
        dict(fixture_ids=row["fixture_ids"])
        if "fixture_ids" in row
        else dict(league_id=row["league_id"], season=row["season"])
    )
    return dict(
        **identity,
        raw_sha256=meta["sha256"],
        member=path.relative_to(raw_root).as_posix(),
        complete=row["outcome"] == "complete",
    )


def _collect(root, run_id, report, teams, release, limit):
    pages = []
    pending_teams = defaultdict(list)
    raw = root / "raw"
    client = ApiFootball(store=RawStore(raw), quota_path=root / QUOTA)
    selection = None
    report.update(max_requests=limit, stopped_reason=None)
    with client.session:
        for row in _planned(report):
            if row["outcome"] != "pending":
                continue
            if client.request_count >= limit:
                report["stopped_reason"] = "max_requests"
                break
            if client.quota.describe()["remaining_quota"] <= RESERVE:
                report["stopped_reason"] = "quota"
                break
            if selection is None:
                selection = release.select_monthly_release(f"stats-raw-{datetime.now(UTC):%Y%m}")
            try:
                entry = _request(client, row, pending_teams, raw)
            except QuotaExceeded:
                report["stopped_reason"] = "quota"
                break
            if entry:
                pages.append(entry)
            if row["http"] in (401, 429):
                report["stopped_reason"] = f"HTTP {row['http']}"
                break
    report.update(
        requests=client.request_count, remaining_quota=client.quota.describe()["remaining_quota"]
    )
    if not pages:
        return []
    try:
        asset = publish_raw(
            raw, root / "stats_assets", release=release, tag=selection.tag, run_id=run_id
        )
    except (GitHubRateLimited, OSError, ValueError) as exc:
        # Keep spent quota, but never credit an upload without a verified receipt.
        report["archive_error"] = failure_reason(exc)
        for row in _planned(report):
            if row["outcome"] == "complete":
                row.update(outcome="failed", reason="附件未核验，需重试")
        return []
    checksum = asset["checksum_asset"]
    receipt = dict(
        run_id=run_id, **asset, checksums_name=checksum["name"], checksums_sha256=checksum["sha256"]
    )
    append_unique(root / ASSETS, ASSET_FIELDS, [receipt], lambda r: (r["run_id"],))
    for team, appearances in pending_teams.items():
        teams[team].extend(appearances)
    write_release_summary(selection.usage())
    return [dict(page, name=asset["name"]) for page in pages]


def _publish(archive, root, meta, before, keys):
    from zucai.cloud_feeds import MANIFEST

    if (archive / MANIFEST).read_bytes() != before:
        raise ValueError("探测期间归档清单已变动")
    previous = {}
    try:
        for key in keys:
            if not (root / key).exists():
                continue
            path = archive / key
            raw = (root / key).read_bytes()
            previous[path] = path.read_bytes() if path.exists() else None
            path.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write(path, raw)
            meta["files"][key] = sha256(raw).hexdigest()
        meta["files"] = dict(sorted(meta["files"].items()))
        _atomic_write(
            archive / MANIFEST, (json.dumps(meta, ensure_ascii=False, indent=2) + "\n").encode()
        )
    except (ValueError, OSError):
        for path, content in previous.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                _atomic_write(path, content)
        raise


def _listed_counts(rows):
    counts = dict(complete=0, empty=0, failed=0, pending=0)
    for row in rows:
        if row.get("listed"):
            outcome = row["outcome"]
            if outcome in ("complete", "reused"):
                outcome = "complete" if row["fixtures"] else "empty"
            counts[outcome] += 1
    return counts


def archive_season_pages_probe(archive, target, run_id, *, max_requests=300):
    from zucai.cloud_feeds import CATALOGUE_RUN_ID, MANIFEST, archive_info

    require_probe_actions()
    if (
        os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
        or os.environ.get("ZUCAI_OPERATION") != "probe"
        or os.environ.get("GITHUB_REF_NAME") != "main"
        or os.environ.get("GITHUB_REF", "refs/heads/main") != "refs/heads/main"
    ):
        raise ValueError("season-pages 仅允许主干 github-hosted Actions 手动 operation=probe")
    if type(max_requests) is not int or not 1 <= max_requests <= 1000:
        raise ValueError("season-pages max_requests 须为 1–1000")
    if not re.fullmatch(CATALOGUE_RUN_ID, run_id):
        raise ValueError("赛程探测的运行编号无效")
    root = target.resolve().parent
    prefix = f"state/catalogue/{run_id}/season-pages"
    if (archive / prefix).exists() or (root / "raw").exists() or (root / "state").exists():
        raise ValueError("赛程探测须使用新的运行编号和隔离目录")
    before = (archive / MANIFEST).read_bytes()
    meta = archive_info(archive)
    files = meta["files"]
    report = season_plan(archive, files)
    questions = _question_plan()
    if questions:
        report["questions"] = questions
    for key in (QUOTA, ASSETS):
        path = archive / key
        if path.is_symlink() or not path.resolve().is_relative_to(archive.resolve()):
            raise ValueError("赛程探测审计路径越界")
        if path.exists() and key not in files:
            raise ValueError("赛程探测遇到未登记的状态文件")
        if key in files:
            (root / key).parent.mkdir(parents=True, exist_ok=True)
            _atomic_write(root / key, path.read_bytes())
    teams = defaultdict(list)
    release = ReleaseStore()
    try:
        _resume(archive, files, release, _planned(report), teams)
        pages = _collect(root, run_id, report, teams, release, max_requests)
    finally:
        release.session.close()

    for appearances in teams.values():
        appearances.sort(key=lambda r: (r["league_id"], r["season"]))
    counts = Counter(r["outcome"] for r in report["leagues"])
    report["counts"] = dict(counts)
    listed = _listed_counts(report["leagues"])
    if any(listed.values()):
        report["counts"]["listed"] = listed
    # Old season readers expect every entry in pages to have a league and a season.
    manifest = dict(run_id=run_id, pages=[p for p in pages if "fixture_ids" not in p])
    if questions:
        manifest["questions"] = [p for p in pages if "fixture_ids" in p]
    artifacts = {"manifest": manifest, "summary": report, "teams": teams}
    (root / prefix).mkdir(parents=True)
    keys = [QUOTA, ASSETS]
    for name, data in artifacts.items():
        key = f"{prefix}/{name}.json"
        _atomic_write(
            root / key, (json.dumps(data, ensure_ascii=False, sort_keys=True) + "\n").encode()
        )
        keys.append(key)
    _publish(archive, root, meta, before, keys)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as output:
            output.write(
                f"### 整季赛程探测与按编号提问\n\n请求 {report['requests']} 次，"
                f"剩余额度 {report['remaining_quota']} 次。\n\n"
            )
            if questions:
                batches = Counter(q["outcome"] for q in questions)
                output.write(
                    f"按编号问 {sum(len(q['fixture_ids']) for q in questions)} 场，"
                    f"本次取得 {batches['complete']} 批，复用 {batches['reused']} 批，"
                    f"失败 {batches['failed']} 批，待问 {batches['pending']} 批。"
                    f"有效回答中未答 {sum(len(q.get('unanswered', ())) for q in questions)} 场，"
                    f"多出 {sum(len(q.get('unexpected', ())) for q in questions)} 场。\n\n"
                )
            output.write(
                f"成功 {counts['complete']} 个，复用 {counts['reused']} 个，"
                f"失败 {counts['failed']} 个，"
                f"待采 {counts['pending']} 个，排除 {counts['skipped']} 个。"
                f"详见 `{prefix}/summary.json`。\n"
            )
            if report["stopped_reason"]:
                output.write(f"停止原因 {report['stopped_reason']}。\n")
            if report.get("archive_error"):
                output.write("附件未核验，保留本次额度消耗，下次重试。\n")
    return report
