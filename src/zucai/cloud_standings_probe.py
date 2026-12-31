"""Verified API standings samples and weekly reads. No standings enter a match database."""

import html
import json
import os
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.parse import urlencode
from zipfile import BadZipFile, ZipFile

from zucai.cloud_apis import failure_reason
from zucai.cloud_probe import require_probe_actions
from zucai.cloud_season_pages_probe import QUOTA, RESERVE, _publish
from zucai.github_api import GitHubRateLimited
from zucai.predict.seasons import season_bounds
from zucai.sources.api_football import API, ApiFootball
from zucai.sources.apif_quota import QuotaExceeded
from zucai.sources.apif_stats import envelope, identifier
from zucai.sources.base import RawStore, _atomic_write
from zucai.stats_link import provider_season
from zucai.stats_release import ReleaseStore, publish_raw, write_release_summary
from zucai.stats_release import sha256 as file_sha256

REPORT = "state/audit/standings_probe.json"
ZONES = Path(__file__).resolve().parents[2] / "data/model/league_zones.json"
# T225 and the archived catalogue state/catalogue/43562856462-1/apif.json.
LEAGUES = {
    "英超": (39, "England", "Premier League"),
    "西甲": (140, "Spain", "La Liga"),
    "意甲": (135, "Italy", "Serie A"),
    "德甲": (78, "Germany", "Bundesliga"),
    "法甲": (61, "France", "Ligue 1"),
    "英冠": (40, "England", "Championship"),
    "英甲": (41, "England", "League One"),
    "德乙": (79, "Germany", "2. Bundesliga"),
    "德丙": (80, "Germany", "3. Liga"),
    "法乙": (62, "France", "Ligue 2"),
    "荷甲": (88, "Netherlands", "Eredivisie"),
    "荷乙": (89, "Netherlands", "Eerste Divisie"),
    "葡超": (94, "Portugal", "Primeira Liga"),
    "葡甲": (95, "Portugal", "Segunda Liga"),
    "俄超": (235, "Russia", "Premier League"),
    "沙职": (307, "Saudi-Arabia", "Pro League"),
    "中超": (169, "China", "Super League"),
    "日职": (98, "Japan", "J1 League"),
    "日乙": (99, "Japan", "J2 League"),
    "挪超": (103, "Norway", "Eliteserien"),
    "瑞超": (113, "Sweden", "Allsvenskan"),
    "挪甲": (104, "Norway", "1. Division"),
    "瑞典超甲": (114, "Sweden", "Superettan"),
    "巴甲": (71, "Brazil", "Serie A"),
    "韩职": (292, "South-Korea", "K League 1"),
    "芬超": (244, "Finland", "Veikkausliiga"),
    "丹超": (119, "Denmark", "Superliga"),
    "韩职K2": (293, "South-Korea", "K League 2"),
    "澳超": (188, "Australia", "A-League"),
    "美职": (253, "USA", "Major League Soccer"),
}


def season_plan():
    zones = json.loads(ZONES.read_bytes())["leagues"]
    if zones.keys() != LEAGUES.keys():
        raise ValueError("积分表配置与探路联赛清单不符")
    rows = []
    for league, seasons in zones.items():
        code, _, _ = LEAGUES[league]
        for season in seasons:
            start, _ = season_bounds(season, league)
            # After the 2026 transition APIF labels J1 by its ending year, but not J2.
            year = provider_season(start, code) if code == 98 else start.year
            if year < 2021:
                raise ValueError("探路只取 2021 年起的赛季")
            rows.append(
                dict(
                    league=league,
                    season=season,
                    league_id=code,
                    year=year,
                    country=None,
                    name=None,
                    http=None,
                    raw_sha256=None,
                    asset=None,
                    outcome="pending",
                    reason=None,
                    table_count=0,
                    tables=[],
                )
            )
    return rows


def _scope(row):
    return {"league": row["league_id"], "season": row["year"]}


def _url(row):
    return API + "/standings?" + urlencode(_scope(row))


def _team(entry):
    team = entry["team"]
    overall = entry["all"]
    goals = overall["goals"]
    result = dict(
        team_id=identifier(team["id"]),
        name=team["name"],
        rank=entry["rank"],
        played=overall["played"],
        win=overall["win"],
        draw=overall["draw"],
        lose=overall["lose"],
        goals_for=goals["for"],
        goals_against=goals["against"],
        points=entry["points"],
        description=entry.get("description"),
        status=entry.get("status"),
        update=entry.get("update"),
    )
    if not isinstance(result["name"], str) or not result["name"].strip():
        raise ValueError("积分榜缺少队名")
    return result


def _table(entries):
    if not isinstance(entries, list) or not entries:
        raise ValueError("积分榜分组为空或格式有误")
    group = entries[0]["group"]
    if any(entry["group"] != group for entry in entries):
        raise ValueError("同一张表的分组名不一致")
    return dict(group=group, team_count=len(entries), teams=[_team(entry) for entry in entries])


def _retry_on_resume(status, doc):
    errors = doc.get("errors") if isinstance(doc, dict) else None
    if status == 403 or (isinstance(errors, dict) and ("plan" in errors or "access" in errors)):
        return False
    return status == 429 or 500 <= status < 600 or bool(errors)


def _describe(row, doc, *, allow_empty=False):
    if not isinstance(doc, dict):
        raise ValueError("积分榜回答格式有误")
    if doc.get("errors"):
        raise ValueError("接口报错 " + json.dumps(doc["errors"], ensure_ascii=False))
    if row["http"] != 200:
        raise ValueError(f"HTTP {row['http']}")
    response = envelope(doc, "standings", _scope(row))
    if not response:
        if allow_empty and set(doc["parameters"]) == set(_scope(row)):
            return []
        raise ValueError("回答为空")
    if len(response) != 1 or set(doc["parameters"]) != set(_scope(row)):
        raise ValueError("积分榜返回的赛事数或请求范围不符")
    league = response[0]["league"]
    row.update(
        country=league.get("country"),
        name=league.get("name"),
        returned_id=league.get("id"),
        returned_year=league.get("season"),
    )
    actual = (league.get("id"), row["country"], row["name"])
    if actual != LEAGUES[row["league"]] or row["returned_year"] != row["year"]:
        raise ValueError("积分榜赛事编号、国家、名字或赛季不符")
    standings = league["standings"]
    if allow_empty and standings == []:
        return []
    if not isinstance(standings, list) or not standings:
        raise ValueError("没有积分榜")
    return [_table(entries) for entries in standings]


def _verify(release, asset, pages, directory, *, reuse=False, weekly=False):
    """Only credit rows read from a downloaded ZIP, on both first use and resume."""
    path = directory / "readback.zip"
    release.download(asset["tag"], asset["name"], path)
    if file_sha256(path) != asset["sha256"]:
        raise ValueError("积分榜附件 SHA256 不符")
    with ZipFile(path) as bundle:
        for row, page in pages:
            # One bad receipt must not invalidate other seasons in the same ZIP.
            try:
                member = page["member"]
                raw = bundle.read(member)
                meta = json.loads(bundle.read(member + ".meta.json"))
                if (
                    sha256(raw).hexdigest() != page["raw_sha256"]
                    or meta["sha256"] != page["raw_sha256"]
                    or meta["url"] != _url(row)
                ):
                    raise ValueError("积分榜原件 SHA256 或请求地址不符")
                doc = json.loads(raw)
            except (KeyError, ValueError, BadZipFile):
                if reuse:
                    continue
                raise
            # Leave transient failures in the normal, budgeted request queue.
            # The original remains in its source run's immutable ZIP.
            if reuse and _retry_on_resume(meta["status_code"], doc):
                continue
            row.update(
                member=member,
                asset=asset,
                http=meta["status_code"],
                raw_sha256=meta["sha256"],
                source_run=page["source_run"],
            )
            try:
                if not meta["quota_headers_valid"]:
                    raise ValueError("额度响应头无效")
                tables = _describe(row, doc, allow_empty=weekly)
            except ValueError as exc:
                row.update(outcome="failed", reason=str(exc))
            except (KeyError, AttributeError, TypeError):
                row.update(outcome="failed", reason="积分榜字段缺失或格式有误")
            else:
                if weekly:
                    row["fetched_utc"] = meta["fetched_at_utc"]
                if not tables:
                    row.update(outcome="empty", reason="空表")
                    continue
                row.update(
                    outcome="reused" if reuse else "complete",
                    tables=tables,
                    table_count=len(tables),
                )


def _resume(previous, rows, release, directory, *, weekly=False):
    wanted = {(r["league_id"], r["year"]): r for r in rows}
    groups = defaultdict(list)
    for page in previous["seasons"]:
        row = wanted.get((page["league_id"], page["year"]))
        asset = page["asset"]
        if weekly and page["outcome"] not in ("complete", "reused", "empty"):
            continue
        if row and asset:
            groups[asset["tag"], asset["name"], asset["sha256"]].append((row, page))
    for pages in groups.values():
        asset = pages[0][1]["asset"]
        try:
            _verify(release, asset, pages, directory, reuse=True, weekly=weekly)
        except (FileNotFoundError, BadZipFile, ValueError):
            # No matching ZIP. Leave those seasons in the request plan.
            continue


def _collect(report, root, release, directory, *, deadline=None):
    raw = directory / "raw"
    client = ApiFootball(store=RawStore(raw), quota_path=root / QUOTA)
    selection = None
    pages = []
    with client.session:
        for row in report["seasons"]:
            if row["outcome"] != "pending":
                continue
            if client.request_count >= report["max_requests"]:
                report["stopped_reason"] = "达到 max_requests 上限"
                break
            if client.quota.describe()["remaining_quota"] <= RESERVE:
                report["stopped_reason"] = "保留每天采集额度"
                break
            if selection is None:
                if deadline is not None and monotonic() >= deadline:
                    report["stopped_reason"] = "积分榜采集达到时限"
                    break
                selection = release.select_monthly_release(f"stats-raw-{datetime.now(UTC):%Y%m}")
            if deadline is not None and monotonic() >= deadline:
                report["stopped_reason"] = "积分榜采集达到时限"
                break
            client.pages.clear()
            try:
                client._request(_url(row), name="standings", remaining_after=RESERVE)
            except QuotaExceeded:
                report["stopped_reason"] = "共用额度不足或已暂停"
                break
            except (OSError, ValueError) as exc:
                if not client.pages:
                    row.update(outcome="failed", reason=failure_reason(exc))
                    continue
            path = client.pages[-1]
            meta = client.store.load_metadata(path)
            row.update(http=meta["status_code"], raw_sha256=meta["sha256"])
            pages.append(
                (
                    row,
                    dict(
                        member=path.relative_to(raw).as_posix(),
                        raw_sha256=meta["sha256"],
                        source_run=report["run_id"],
                    ),
                )
            )
            if not meta["quota_headers_valid"]:
                report["stopped_reason"] = "额度响应头无效"
                break
            if row["http"] in (401, 429):
                report["stopped_reason"] = f"HTTP {row['http']}"
                break
    report.update(
        requests=client.request_count, remaining_quota=client.quota.describe()["remaining_quota"]
    )
    if not pages:
        return
    try:
        asset = publish_raw(
            raw, directory / "assets", release=release, tag=selection.tag, run_id=report["run_id"]
        )
        _verify(release, asset, pages, directory, weekly=deadline is not None)
    except (GitHubRateLimited, OSError, BadZipFile, KeyError, ValueError) as exc:
        report["archive_error"] = failure_reason(exc)
        for row, _ in pages:
            if not row["asset"]:
                row.update(outcome="failed", reason="附件未核验，留待下次采集")
    else:
        write_release_summary(selection.usage())


def _summary(report):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    counts = report["counts"]
    lines = [
        f"### 接口积分榜探路（共 {len(report['seasons'])} 季）",
        f"请求 {report['requests']} 次，剩余 {report['remaining_quota']} 次。"
        f"成功 {counts['complete']}，复用 {counts['reused']}，"
        f"失败 {counts['failed']}，待采 {counts['pending']}。详见 `{REPORT}`。",
        "球队按编号、名字、排名、场次、胜、平、负、进球、失球、积分、"
        "description、status、update 排列。",
    ]
    if report.get("archive_error"):
        lines.append("附件未核验，已保留本次额度消耗。")
    for row in report["seasons"]:
        asset = row["asset"] or {}
        parts = [
            row["league"],
            row["season"],
            row["league_id"],
            row["country"],
            row["name"],
            row["http"],
            row["outcome"],
            row["reason"],
            row["raw_sha256"],
            asset.get("name"),
            f"{row['table_count']} 张表",
        ]
        if row.get("returned_id") is not None and row["outcome"] == "failed":
            parts.append(f"返回编号 {row['returned_id']} 接口年份 {row['returned_year']}")
        for table in row["tables"]:
            parts.append(f"{table['group']}（{table['team_count']} 支队）")
            parts.extend(
                json.dumps(list(team.values()), ensure_ascii=False, separators=(",", ":"))
                for team in table["teams"]
            )
        lines.append(" ".join(str(p) for p in parts if p is not None).replace("\n", " "))
    with Path(path).open("a", encoding="utf-8") as output:
        output.write("\n\n".join(lines[:3]) + "\n\n<pre>\n")
        output.write(html.escape("\n".join(lines[3:]), quote=False) + "\n</pre>\n")


def archive_standings_probe(archive, target, run_id, *, max_requests=200):
    from zucai.cloud_feeds import CATALOGUE_RUN_ID, MANIFEST, archive_info

    require_probe_actions()
    if (
        os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
        or os.environ.get("ZUCAI_OPERATION") != "probe"
        or os.environ.get("GITHUB_REF") != "refs/heads/main"
        or os.environ.get("GITHUB_REF_NAME") != "main"
    ):
        raise ValueError("standings 仅允许主干 github-hosted Actions 手动 operation=probe")
    if type(max_requests) is not int or not 1 <= max_requests <= 200:
        raise ValueError("standings max_requests 须为 1–200")
    if not re.fullmatch(CATALOGUE_RUN_ID, run_id):
        raise ValueError("积分榜探路的运行编号无效")
    root = target.resolve().parent
    if target.exists() or (root / "state").exists():
        raise ValueError("积分榜探路须在新的隔离目录中运行")
    before = (archive / MANIFEST).read_bytes()
    meta = archive_info(archive)
    for key in (REPORT, QUOTA):
        path = archive / key
        if path.is_symlink() or not path.resolve().is_relative_to(archive.resolve()):
            raise ValueError("积分榜探路审计路径越界")
        if path.exists() and key not in meta["files"]:
            raise ValueError("积分榜探路遇到未登记的状态文件")
    (root / REPORT).parent.mkdir(parents=True)
    if QUOTA in meta["files"]:
        _atomic_write(root / QUOTA, (archive / QUOTA).read_bytes())
    report = dict(
        run_id=run_id, max_requests=max_requests, seasons=season_plan(), stopped_reason=None
    )
    release = ReleaseStore()
    try:
        # Raw files and ZIPs stay outside the workflow's temporary artifacts.
        with TemporaryDirectory() as tmp:
            if REPORT in meta["files"]:
                previous = json.loads((archive / REPORT).read_bytes())
                _resume(previous, report["seasons"], release, Path(tmp))
            _collect(report, root, release, Path(tmp))
    finally:
        release.session.close()
    for row in report["seasons"]:
        if row["outcome"] == "pending":
            row["reason"] = report["stopped_reason"]
    report["counts"] = Counter(row["outcome"] for row in report["seasons"])
    # Keep one season per line, including all groups and teams.
    header = {k: v for k, v in report.items() if k != "seasons"}
    content = json.dumps(header, ensure_ascii=False)[:-1] + ', "seasons": [\n'
    content += ",\n".join(json.dumps(row, ensure_ascii=False) for row in report["seasons"])
    _atomic_write(root / REPORT, (content + "\n]}\n").encode())
    _publish(archive, root, meta, before, [QUOTA, REPORT])
    _summary(report)
    return report
