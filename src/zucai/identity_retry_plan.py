"""Read-only inventory and identity dependencies of stored APIF seasons."""

import csv
import hashlib
import json
import sqlite3
from bisect import bisect_left, bisect_right
from collections import defaultdict
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from zucai.kickoff_moves import TEAM_CHANGED
from zucai.league_registry import provider_config
from zucai.season_refresh import BEIJING, PROGRESS, _evidence, _safe_path
from zucai.sources.api_football import ApiFootball
from zucai.sources.fdorg_command import _capture_time, _url_identity
from zucai.sources.football_data import CONFIG_ROOT

AUDITS = ("rejected_rows", "suspected_duplicates", "held_unbound")
PAGES = "state/audit/apif_identity_retry.csv"
TARGETS = "state/audit/apif_identity_retry_targets.csv"
REASONS = (
    "在本联赛已有独立球队身份，须先核对存量比赛",
    "已有生效的球队ID关联，新别名未获核准",
    "候选身份不全、主客冲突或存在重复比赛",
    "多来源赛果关系有身份冲突或多候选",
    "来源比赛ID已有另一关联，当前身份或开球无法复核",
    "球队未绑定，三小时竞彩窗口暂缓入库",
    "既有比赛的来源、联赛或主客身份冲突，须人工复核",
    "既有付费行的身份或开球与观察不符",
    TEAM_CHANGED,
)
# Bump when an import can resolve identities differently with unchanged evidence.
RULE_VERSION = 1
IDENTITY_FILES = (
    "team_aliases/api_football.json",
    "team_aliases/football_data_co_uk.json",
    "team_aliases/football_data_org.json",
    "team_aliases/sporttery.json",
    "api_football/identity_exclusions.json",
    "api_football/nations.json",
    "api_football/nations_senior_approvals.json",
    "football_confederations.json",
)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def global_version():
    files = [hashlib.sha256((CONFIG_ROOT / p).read_bytes()).hexdigest() for p in IDENTITY_FILES]
    return digest([RULE_VERSION, *files])


def rows(root, relative):
    path = _safe_path(root, relative)
    if path.is_file():
        with path.open(encoding="utf-8-sig", newline="") as stream:
            yield from csv.DictReader(stream, strict=True)


def audit(root, name):
    return rows(root, f"state/audit/apif_{name}.csv")


def connect(database):
    return closing(sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True))


def targets(database, root):
    with connect(database) as db:
        solved = {
            key
            for (key,) in db.execute("""
            SELECT match_id FROM results WHERE match_id LIKE 'apif:%'
            UNION SELECT counterpart_id FROM matches WHERE counterpart_id LIKE 'apif:%'
            UNION SELECT provider_match_id FROM result_source_links
            UNION SELECT counterpart_id FROM result_source_links
        """)
        }
        existing = {k for (k,) in db.execute("SELECT match_id FROM matches WHERE source='apif'")}
    picked = {}
    for name in AUDITS:
        for row in audit(root, name):
            fid = row["provider_match_id"]
            if (
                fid.isdecimal()
                and f"apif:{fid}" not in solved
                and any(r in row["reason"] for r in REASONS)
            ):
                target = picked.setdefault(
                    fid, dict(row, outside=f"apif:{fid}" not in existing, hashes=set())
                )
                target["hashes"].add(row["raw_sha256"])
    return picked


def _proofs(root, errors):
    for report in sorted((root / "state/catalogue").glob("*/backfill.json")):
        relative = report.relative_to(root).as_posix()
        try:
            items = json.loads(_safe_path(root, relative).read_bytes())["scopes"]
            for item in items:
                raw = item.get("raw")
                scope = item.get("scope", f"{item.get('code')}/{item.get('season')}")
                if raw and scope.split("/")[0].isdigit():
                    yield (
                        scope,
                        f"{relative.removesuffix('.json')}/{raw.get('path', '')}",
                        raw.get("sha256", ""),
                    )
        except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
            errors.append(dict(raw_path=relative, scope="", reason=str(exc)))
    for row in rows(root, PROGRESS):
        if row["raw_path"]:
            yield row["scope"], row["raw_path"], row["raw_sha256"]


def verify(root, source, scope, path, sha):
    proof = dict(scope=scope, raw_path=path, raw_sha256=sha)
    evidence = _evidence(root, proof)
    league_id, season = map(int, scope.split("/"))
    params = dict(league_id=league_id, season=season)
    raw = _safe_path(root, path).read_bytes()
    meta = json.loads(_safe_path(root, path + ".meta.json").read_bytes())
    doc = source._document(raw, source._scope(**params))
    if doc["paging"] != {"current": 1, "total": 1}:
        raise ValueError("整季原件有分页")
    if meta.get("status_code") != 200 or _url_identity(meta["url"]) != _url_identity(
        source.request_url(**params)
    ):
        raise ValueError("整季原件 HTTP 状态或请求地址不符")
    _capture_time(meta)
    return dict(scope=scope, **evidence, raw_rows=len(doc["response"])), doc["response"]


def inventory(root, picked):
    errors, pages, origins = [], {}, {}
    source = ApiFootball(leagues=provider_config("apif"))
    proofs = sorted(set(_proofs(root, errors)))
    wanted = {h for target in picked.values() for h in target["hashes"]}
    try:
        for scope, path, sha in proofs:
            try:
                page, games = verify(root, source, scope, path, sha)
                if sha in wanted:
                    for game in games:
                        fid = str(game["fixture"].get("id"))
                        if fid in picked and sha in picked[fid]["hashes"]:
                            origins[fid] = scope
                if scope not in pages or page["original_utc"] > pages[scope]["original_utc"]:
                    pages[scope] = page
            except (ValueError, KeyError, TypeError, OSError, AttributeError, OverflowError) as exc:
                errors.append(dict(raw_path=path, scope=scope, reason=str(exc)))
    finally:
        source.session.close()
    return pages, origins, errors, len(proofs)


def group_targets(root, picked, origins):
    for row in audit(root, "identity_matches"):
        fid = row["provider_match_id"]
        if fid in picked and fid not in origins:
            origins[fid] = f"{row['league_id']}/{row['season']}"
            picked[fid].update(row)
    groups = defaultdict(dict)
    for fid, target in picked.items():
        scope = origins.get(fid, "")
        target.pop("hashes")
        groups[scope][fid] = target
    return groups


def describe(root, page, members, latest):
    league_id, season = map(int, page["scope"].split("/"))
    raw = _safe_path(root, page["raw_path"]).read_bytes()
    source = ApiFootball(leagues=provider_config("apif"))
    try:
        games = source.parse(raw, league_id=league_id, season=season)
    finally:
        source.session.close()
    for game in games:
        fid = str(game.provider_match_id)
        if fid in members:
            members[fid].update(
                league=game.league,
                kickoff_utc=game.kickoff_utc.isoformat(),
                home_provider_id=str(game.home_provider_id),
                away_provider_id=str(game.away_provider_id),
            )
    statuses = {
        str(g["fixture"].get("id")): g["fixture"]["status"]["short"]
        for g in json.loads(raw)["response"]
    }
    outside = [fid for fid, t in members.items() if t["outside"]]
    return dict(
        page,
        league=next(iter(members.values()))["league"],
        parsed_matches=len(games),
        latest=not latest or latest == page["raw_sha256"],
        targets=len(members),
        outside=len(outside),
        no_score=len(members) - len(outside),
        finished=sum(statuses.get(f) in {"FT", "AET", "PEN"} for f in outside),
    )


class Neighborhood:
    """One ordered time index per league, shared by all targets of a pass."""

    def __init__(self, database):
        self.bindings = defaultdict(list)
        self.teams = {}
        self.matches = defaultdict(list)
        self.links = defaultdict(list)
        self.sides = {}
        with connect(database) as db:
            for key, name, aliases in db.execute("SELECT id,name,aliases FROM teams ORDER BY id"):
                names = sorted(json.loads(aliases))
                self.teams[key] = name, names
                for alias in names:
                    if alias.startswith("apif:"):
                        self.bindings[alias].append(key)
            for league, at, *match in db.execute("""SELECT league,kickoff_utc,match_id,source,
                home_team_id,away_team_id,counterpart_id FROM matches"""):
                self.matches[league].append((datetime.fromisoformat(at).timestamp(), *match))
                self.sides[match[0]] = match[2:4]
            for fixtures in self.matches.values():
                fixtures.sort()
            for link in db.execute(
                "SELECT * FROM result_source_links ORDER BY provider_match_id,counterpart_id"
            ):
                for key in link[:2]:
                    self.links[key].append(link)

    def version(self, members):
        identities = {}
        teams = set()
        for fid, t in members.items():
            league = t["league"]
            bindings = [
                self.bindings[f"apif:{league}:team:{t[side + '_provider_id']}"]
                for side in ("home", "away")
            ]
            for ids in bindings:
                teams.update(ids)
            fixtures = self.matches[league]
            at = datetime.fromisoformat(t["kickoff_utc"]).timestamp()
            start = bisect_left(fixtures, (at - 10800,))
            end = bisect_right(fixtures, (at + 10800, chr(0x10FFFF)))
            neighbors = []
            for _, key, source, home, away, other in fixtures[start:end]:
                if key != f"apif:{fid}":
                    teams.update((home, away))
                    neighbors.append((key, source, home, away, other, self.links[key]))
            identities[fid] = bindings, sorted(neighbors), self.sides.get(f"apif:{fid}")
        return digest([identities, [(key, self.teams[key]) for key in sorted(teams)]])


def plan(database, root, day):
    picked = targets(database, root)
    pages, origins, errors, total = inventory(root, picked)
    groups = group_targets(root, picked, origins)
    bad = {e["scope"] for e in errors if e["scope"]}
    latest = {
        f"{r['league_id']}/{r['season']}": r["raw_sha256"] for r in audit(root, "identity_scopes")
    }
    previous = {r["scope"]: r for r in rows(root, PAGES)}
    version = global_version()
    index = Neighborhood(database)
    result = dict(
        originals=total,
        invalid=errors,
        targets=len(picked),
        outside=sum(t["outside"] for t in picked.values()),
        pages=[],
        unavailable={},
        global_sha256=version,
        global_changed=any(r["global_sha256"] != version for r in previous.values()),
        local_changed=0,
    )
    for scope, members in groups.items():
        if scope not in pages:
            for fid in members:
                result["unavailable"][fid] = dict(
                    scope=scope, outcome="原件对不上" if scope in bad else "没有原件"
                )
            continue
        page = describe(root, pages[scope], members, latest.get(scope))
        old = previous.get(scope, {})
        local = index.version(members)
        page["local_sha256"] = local
        result["local_changed"] += bool(old and old["local_sha256"] != local)
        same = old and old["global_sha256"] == version and old["local_sha256"] == local
        attempts = int(old["attempts"]) if same else 0
        page["attempts"] = attempts
        if same and old["outcome"] == "做完":
            page["skip"] = "身份没变"
        elif attempts >= 3:
            page["skip"] = "失败已满三次"
        elif old.get("day") == day.isoformat():
            page["skip"] = "北京当天已试"
        else:
            page["skip"] = ""
        result["pages"].append(page)
    result["pages"].sort(key=lambda p: (-p["targets"], p["scope"]))
    result["pending"] = sum(not p["skip"] for p in result["pages"])
    return result, groups, previous


def preview(database, root, *, day=None):
    return plan(Path(database), Path(root), day or datetime.now(UTC).astimezone(BEIJING).date())[0]
