# T218-2 试改（第三版）：在主干 18974cf1 的副本上改。用法：t2182_patch.py <副本根目录>
import sys
from pathlib import Path
base = Path(sys.argv[1])
root = base / "src/zucai"

def edit(name, *pairs, top=root):
    path = top / name
    text = path.read_text(encoding="utf-8")
    for old, new in pairs:
        assert text.count(old) == 1, (name, text.count(old), old[:90])
        text = text.replace(old, new)
    path.unlink()  # 副本里有的文件是硬链接，先断开
    path.write_text(text, encoding="utf-8")

# 一、赛季日期表：数据目录里有新目录就用新的；没有的赛季、改了名的赛事用代码里那张
edit("stats_scope.py",
('''import hashlib
import json
from datetime import date
from functools import cache
''', '''import hashlib
import json
import logging
import re
from datetime import date
from functools import cache
from pathlib import Path
'''),
('''CATALOGUE_PATH = CONFIG_ROOT / "api_football/season_coverage.json"
''', '''CATALOGUE_PATH = CONFIG_ROOT / "api_football/season_coverage.json"
LOG = logging.getLogger(__name__)
'''),
('''def catalogue_supports(league_id, season, endpoint):
    """True or false are claims for this exact season. None means it is unrecorded."""
    return (
        _catalogue(CATALOGUE_PATH)["leagues"]
''', '''def directory_original(root):
    """The /leagues answer behind the pointer of a restored data root, or None."""
    latest = Path(root) / "state/catalogue/latest.json"
    if not latest.is_file():
        return None
    entry = json.loads(latest.read_bytes())["providers"].get("apif")
    if entry is None:
        return None
    path = entry["path"]
    if not re.fullmatch(r"state/catalogue/[A-Za-z0-9][\\w-]{0,99}/apif\\.json", path):
        raise ValueError("接口目录指针路径无效")
    raw = (Path(root) / path).with_name("apif-raw.json")
    return (raw, entry["raw_sha256"]) if raw.is_file() else None


def approved_names(registry=None):
    """Reviewed directory names by competition id."""
    entries = provider_entries("apif") if registry is None else registry["providers"]["apif"]
    return {code: entry["config"]["api_name"] for code, entry in entries.items()}


def crop_each(raw, names):
    """Crop one answer competition by competition, so an odd row holds only its own.

    Returns flags and windows of the competitions this answer can serve, and why not
    for each of the others.
    """
    crop_catalogue(raw, ())  # refuses anything but a complete successful answer
    document = json.loads(raw)
    found = {}
    for route in document["response"]:
        found.setdefault(str(route["league"]["id"]), []).append(route)
    leagues, windows, held = {}, {}, {}
    for code, name in names.items():
        routes = found.get(code, [])
        if len(routes) != 1:
            held[code] = "目录里重复" if routes else "目录里没有"
        elif routes[0]["league"].get("name") != name:
            held[code] = "目录名称与已核准映射不符，须人工核对"
        else:
            one = json.dumps({**document, "response": routes, "results": 1}).encode()
            try:
                part = crop_catalogue(one, {code})
            except (ValueError, KeyError, TypeError):
                held[code] = "目录里这项赛事的赛季读不出来"
            else:
                leagues[code] = part["leagues"][code]
                windows[code] = part["season_windows"][code]
    return leagues, windows, held


def _stored(root, first):
    """Stored answers: the pointer's first, then the others, newest first."""
    rest = []
    for meta in (Path(root) / "state/catalogue").glob("*/apif-meta.json"):
        raw = meta.with_name("apif-raw.json")
        if raw != first and raw.is_file():
            seen = json.loads(meta.read_bytes())["fetched_at_utc"]
            rest.append((seen.replace("Z", "+00:00"), raw.parent.name, raw))
    return [first, *(raw for _, _, raw in sorted(rest, reverse=True))]


@cache
def _merged(root, sha256):
    """Per competition: the newest stored answer that can serve it, over the code-owned table."""
    base = _catalogue(CATALOGUE_PATH)
    table = {part: dict(base[part]) for part in ("leagues", "season_windows")}
    left, held = approved_names(), None
    first = directory_original(root)[0]
    for raw in _stored(root, first):
        try:
            content = raw.read_bytes()
            if raw == first and hashlib.sha256(content).hexdigest() != sha256:
                raise ValueError("接口目录原件 SHA 不一致")
            leagues, windows, bad = crop_each(content, left)
        except (OSError, ValueError, KeyError, TypeError):
            leagues, windows, bad = {}, {}, dict.fromkeys(left, "目录原件读不出来")
        for code in leagues:
            table["leagues"][code] = {**base["leagues"].get(code, {}), **leagues[code]}
            table["season_windows"][code] = {
                **base["season_windows"].get(code, {}),
                **windows[code],
            }
            del left[code]
        held = bad if held is None else held
        if not left:
            break
    return table, held


def _directory(root):
    base = _catalogue(CATALOGUE_PATH)
    if root is None:
        return base, {}
    try:
        found = directory_original(root)
        return _merged(str(root), found[1]) if found else (base, {})
    except (OSError, ValueError, KeyError, TypeError) as exc:
        LOG.warning("接口目录读不出来，改用代码里那张赛季表：%s", type(exc).__name__)
        return base, dict.fromkeys(approved_names(), "目录指针读不出来")


def season_table(root=None):
    """The code-owned table, with the stored directory of this data root on top."""
    return _directory(root)[0]


def directory_held(root):
    """Competitions the newest stored answer could not serve, with the reason."""
    return _directory(root)[1]


_CURRENT = None


def use_directory(root):
    """Collection programs read one table per run, from their own data root. None resets."""
    global _CURRENT
    _CURRENT = season_table(root) if root is not None else None


def _table(table=None):
    return table or _CURRENT or _catalogue(CATALOGUE_PATH)


def catalogue_supports(league_id, season, endpoint, table=None):
    """True or false are claims for this exact season. None means it is unrecorded."""
    return (
        _table(table)["leagues"]
'''),
('''def catalogue_season(league_id, kickoff):''', '''def catalogue_season(league_id, kickoff, table=None):'''),
('''    windows = _catalogue(CATALOGUE_PATH)["season_windows"].get(str(league_id), {})
    matches =''', '''    windows = _table(table)["season_windows"].get(str(league_id), {})
    matches ='''),
('''    windows = _catalogue(CATALOGUE_PATH)["season_windows"].get(str(league_id), {})
    interval =''', '''    windows = _table()["season_windows"].get(str(league_id), {})
    interval ='''),
('''    interval = _catalogue(CATALOGUE_PATH)["season_windows"].get(str(league_id), {}).get(str(season))''',
 '''    interval = _table()["season_windows"].get(str(league_id), {}).get(str(season))'''),
('''def unsupported_reason(league_id, season, endpoint, *, round_name=None):''',
 '''def unsupported_reason(league_id, season, endpoint, *, round_name=None, table=None):'''),
('''        supported = catalogue_supports(league_id, season, endpoint)''',
 '''        supported = catalogue_supports(league_id, season, endpoint, *([table] if table else ()))'''),
('''    return (
        _table(table)["leagues"]
        .get(str(league_id), {})
        .get(str(season), {})
        .get(endpoint)
    )
''', '''    return _table(table)["leagues"].get(str(league_id), {}).get(str(season), {}).get(endpoint)
'''),
)

# 二、读伤停名单的几处：用库旁边那份目录
edit("features/injuries.py",
('''from zucai.stats_scope import TECHNICAL_LEAGUES, catalogue_season, unsupported_reason''',
 '''from zucai.stats_scope import (
    TECHNICAL_LEAGUES,
    catalogue_season,
    season_table,
    unsupported_reason,
)'''),
('''            season = catalogue_season(code, kickoff)
            if season is not None and unsupported_reason(code, season, "injuries") is None:
                return code, season''',
 '''            season = catalogue_season(code, kickoff, self.season_table)
            if season is not None and (
                (code, season) in self.page_scopes
                or unsupported_reason(code, season, "injuries", table=self.season_table) is None
            ):
                return code, season'''),
('''    def __init__(self, indices, injuries):
        self.indices = indices
''', '''    def __init__(self, indices, injuries, table=None):
        self.season_table = table or season_table()
        self.indices = indices
'''),
('''        tables = set(inspect(bind).get_table_names())
        super().__init__(
            tuple(_read_rows(session, ApifFixtureIndex, tables)),
            InjuryLookup(session),
        )
''', '''        tables = set(inspect(bind).get_table_names())
        database = bind.engine.url.database
        root = Path(database).parent if database and database != ":memory:" else None
        super().__init__(
            tuple(_read_rows(session, ApifFixtureIndex, tables)),
            InjuryLookup(session),
            season_table(root),
        )
'''),
('''            tuple(direct_injury_bindings(session).values()) if self.injuries else ()''',
 '''            tuple(direct_injury_bindings(session, self.season_table).values())
            if self.injuries
            else ()'''),
)
edit("predict/goal_pricing/absence_history.py",
('''from zucai.stats_match_identity import matches_provider_fixture
''', '''from zucai.stats_match_identity import matches_provider_fixture
from zucai.stats_scope import season_table
'''),
('''    def __init__(self, indices, *, with_players):
        super().__init__(indices, {})''', '''    def __init__(self, indices, *, with_players, table=None):
        super().__init__(indices, {}, table)'''),
('''            tuple(row for row in self.indices if utc(row["captured_utc"]) < cutoff),
            with_players=self.with_players,
''', '''            tuple(row for row in self.indices if utc(row["captured_utc"]) < cutoff),
            with_players=self.with_players,
            table=self.season_table,
'''),
('''        read_time = _ReadTimePages(tuple(indices.values()), with_players=with_players)
''', '''        read_time = _ReadTimePages(
            tuple(indices.values()), with_players=with_players, table=season_table(root)
        )
'''),
('''            for match_id, row in direct_injury_bindings(session).items():''',
 '''            for match_id, row in direct_injury_bindings(session, season_table(root)).items():'''),
)
edit("stats_direct.py",
('''def technical_season(kickoff, league_id):
    """Use existing provider-season conversions or an unambiguous archived interval."""
    try:
        return provider_season(kickoff, league_id)
    except ValueError:
        from zucai.stats_scope import catalogue_season

        return catalogue_season(league_id, kickoff)
''', '''def technical_season(kickoff, league_id, table=None, stored=None):
    """Use existing provider-season conversions or an unambiguous archived interval."""
    try:
        return provider_season(kickoff, league_id)
    except ValueError:
        from zucai.stats_scope import catalogue_season

        # A row that is already stored is not judged again by today's date table.
        return stored if stored is not None else catalogue_season(league_id, kickoff, table)
'''),
)
edit("injuries_identity.py",
('''def direct_injury_binding(match, teams):''', '''def direct_injury_binding(match, teams, table=None, stored=None):'''),
('''    season = technical_season(kickoff, league_id)
    home, away = match["home_team_id"], match["away_team_id"]''',
 '''    season = technical_season(kickoff, league_id, table, stored)
    home, away = match["home_team_id"], match["away_team_id"]'''),
('''def direct_injury_bindings(session):''', '''def direct_injury_bindings(session, table=None):'''),
('''        if (binding := direct_injury_binding(row, direct_teams(session))) is not None''',
 '''        if (binding := direct_injury_binding(row, direct_teams(session), table)) is not None'''),
)
edit("stats_archive.py",
('''                binding = direct_injury_binding(match, teams)
''', '''                binding = direct_injury_binding(match, teams, stored=season)
'''),
)

# 三、补采命令：排单子用数据目录里那份；刷新存好以后再排一次
edit("cloud_stats.py",
('''from zucai.stats_scope import DETAILS
''', '''from zucai.stats_scope import DETAILS, use_directory
'''),
('''        selection = plan(args.leagues, args.seasons, endpoints, now)
        if args.command == "daily"''', '''        use_directory(args.archive)
        selection = plan(args.leagues, args.seasons, endpoints, now)
        if args.command == "daily"'''),
('''    finally:
        if release is not None:
            release.session.close()''', '''    finally:
        use_directory(None)
        if release is not None:
            release.session.close()'''),
('''                _publish_identity_retry,
                now=lambda: datetime.now(UTC),
            )
''', '''                _publish_identity_retry,
                now=lambda: datetime.now(UTC),
            )
            # The refresh may have stored a newer directory.
            use_directory(args.archive)
            selection = plan(args.leagues, args.seasons, endpoints, now)
'''),
)

# 四、每周重读一次目录，在比分刷新最前面
edit("season_refresh.py",
('''from zucai.cloud_apis import failure_reason
from zucai.cloud_catalogue_backfill import (''', '''from zucai.cloud_apis import failure_reason
from zucai.cloud_catalogue import _archive_response, _json_bytes, _write_new, parse_apif_catalogue
from zucai.cloud_catalogue_backfill import ('''),
('''from zucai.sources.api_football import ApiFootball
''', '''from zucai.sources.api_football import API as APIF_API
from zucai.sources.api_football import ApiFootball
'''),
('''from zucai.stats_batch import _adopt
''', '''from zucai.stats_batch import _adopt
from zucai.stats_scope import approved_names, crop_each, directory_original
'''),
('''LIMIT = 100
''', '''LIMIT = 100
DIRECTORY = "leagues"
DIRECTORY_DAYS = 7
'''),
('''def _evidence(root, proof):
''', '''def directory_read(root, rows):
    """The Beijing day of the last good answer: the stored one, or a later unchanged one."""
    _, pointer = _catalogue(Path(root), "apif")
    source = json.loads(_safe_path(root, pointer["path"]).read_bytes()).get("provenance") or {}
    seen = source.get("fetched_at_utc")
    stored = datetime.fromisoformat(seen).astimezone(BEIJING).date().isoformat() if seen else ""
    return max(stored, rows.get(DIRECTORY, {}).get("last_date", ""))


def directory_due(root, rows, day):
    row = rows.get(DIRECTORY)
    if row and row["day"] == day.isoformat():
        return row["outcome"] == "failed" and row["attempts"] < 3
    last = directory_read(root, rows)
    return not last or date.fromisoformat(last) <= day - timedelta(days=DIRECTORY_DAYS)


def _registered(raw, registry):
    """What the programs use of one answer: our competitions' names, seasons and flags."""
    names = approved_names(registry)
    parsed = parse_apif_catalogue(raw)
    rows = {row["id"]: row for row in parsed["leagues"] if row["id"] in names}
    return rows, crop_each(raw, names)


def _read_directory(root, source, registry, rows, report, now):
    """One request. Nothing is replaced unless the whole answer checks out."""
    day, last = report["day"], rows.get(DIRECTORY, {})
    row = dict(
        scope=DIRECTORY,
        run_id=report["run_id"],
        day=day,
        fetched_at_utc=now().isoformat(),
        raw_path="",
        raw_sha256="",
        outcome="failed",
        attempts=1 + (last["attempts"] if last.get("day") == day else 0),
        unfinished=0,
        last_date=directory_read(root, rows),
    )
    count, found = source.request_count, None
    try:
        path = source._request(APIF_API + "/leagues", name="leagues", remaining_after=999)
        new, stored = _registered(path.read_bytes(), registry), directory_original(root)
        same = stored is not None and new == _registered(stored[0].read_bytes(), registry)
        row.update(
            fetched_at_utc=source.store.load_metadata(path)["fetched_at_utc"],
            outcome="unchanged" if same else "saved",
            last_date=day,
        )
        if not same:
            found = path
    except Exception as exc:
        report["errors"].append(f"接口目录: {failure_reason(exc)}")
    if source.request_count == count:
        return None
    rows[DIRECTORY] = row
    report["directory"] = row["outcome"]
    return found


def _store_directory(root, folder, source, run_id, path):
    """Same names and pointer fields as the reviewed probe, for the interface part only."""
    raw, _, provenance = _archive_response(root, folder, "apif", path, source.store)
    parsed = parse_apif_catalogue(raw, raw_path=provenance["raw_path"])
    parsed["provenance"] = provenance
    payload = _json_bytes(parsed)
    _write_new(folder / "apif.json", payload)
    latest = _safe_path(root, "state/catalogue/latest.json")
    doc = json.loads(latest.read_bytes())
    doc["providers"]["apif"] = dict(
        path=f"state/catalogue/{run_id}/apif.json",
        sha256=_sha(payload),
        raw_sha256=provenance["raw_sha256"],
        run_id=run_id,
    )
    _atomic_write(latest, _json_bytes(doc))


def _evidence(root, proof):
'''),
('''def preview(root, day, *, registry=None, checkpoint=None, rows=None, plan=None):''',
 '''def preview(root, day, *, registry=None, checkpoint=None, rows=None, plan=None, catalogue=None):'''),
('''    plan = plan or catalogue_scopes(root, "apif", registry=registry)
    catalogue, _ = _catalogue(root, "apif")
''', '''    catalogue = catalogue or _catalogue(root, "apif")
    plan = plan or catalogue_scopes(root, "apif", registry=registry, catalogue=catalogue)
    catalogue, _ = catalogue
'''),
('''    rows = progress(root)
    plan = preview(root, day, registry=registry, rows=rows)
    relative = f"state/catalogue/{run_id}"
    if plan["refresh"] and _safe_path(root, relative).exists():
        raise FileExistsError("整季刷新运行目录已存在")
    skipped = Counter(plan["skipped"].values())
    skipped["inactive"] = len(plan["inactive"])
    report = dict(
        operation="season-refresh",
        run_id=run_id,
        day=day.isoformat(),
        skipped=skipped,
        reprobe=plan["reprobe"],
        missing=plan["missing"],
        leagues={},''', '''    rows = progress(root)
    relative = f"state/catalogue/{run_id}"
    report = dict(
        operation="season-refresh",
        run_id=run_id,
        day=day.isoformat(),
        skipped=Counter(),
        reprobe=[],
        missing=[],
        leagues={},'''),
('''            report["quota_before"] = _quota(source)
            paths = _download(''', '''            report["quota_before"] = _quota(source)
            directory, catalogue = None, None
            if directory_due(root, rows, day):
                reason = budget.check(now(), source.request_count, _quota(source))
                if reason:
                    report["stopped_reason"] = reason
                else:
                    directory = _read_directory(root, source, registry, rows, report, now)
            if directory:
                parsed = parse_apif_catalogue(directory.read_bytes())
                catalogue = (
                    {row["id"]: row for row in parsed["leagues"]},
                    dict(path=f"{relative}/apif.json", sha256=_sha(_json_bytes(parsed))),
                )
            plan = preview(root, day, registry=registry, rows=rows, catalogue=catalogue)
            if (plan["refresh"] or directory) and _safe_path(root, relative).exists():
                raise FileExistsError("整季刷新运行目录已存在")
            report["skipped"].update(plan["skipped"].values())
            report["skipped"]["inactive"] = len(plan["inactive"])
            report["reprobe"], report["missing"] = plan["reprobe"], plan["missing"]
            paths = _download('''),
('''            folder.mkdir(parents=True, exist_ok=False)
            if paths:
''', '''            folder.mkdir(parents=True, exist_ok=False)
            if directory:
                _store_directory(root, folder, source, run_id, directory)
            if paths:
'''),
)

# 五、一项改了名只停那一项（点名要的照旧报错）
edit("cloud_catalogue_backfill.py",
('''def catalogue_scopes(root, provider, codes=None, first=None, last=None, *, registry=None):''',
 '''def catalogue_scopes(
    root, provider, codes=None, first=None, last=None, *, registry=None, catalogue=None
):'''),
('''    catalogue, pointer = _catalogue(Path(root), provider)
''', '''    catalogue, pointer = catalogue or _catalogue(Path(root), provider)
'''),
('''            raise ValueError(f"{code} 目录名称与已核准映射不符，须人工核对")
''', '''            reason = "目录名称与已核准映射不符，须人工核对"
            if codes is not None:
                raise ValueError(f"{code} {reason}")
            missing.append(dict(code=code, reason=reason))
            continue
'''),
)

# 六、开通新联赛的那道门：只看截点以前最新的一份目录
edit("identity_gate_inventory.py",
('''    windows = defaultdict(list)
    for path, digest in manifest["files"].items():''', '''    windows = defaultdict(list)
    newest = None
    for path, digest in manifest["files"].items():'''),
('''            or doc["results"] != len(doc["response"])
            or datetime.fromisoformat(meta["fetched_at_utc"].replace("Z", "+00:00"))
            > datetime.fromisoformat(cutoff.replace("Z", "+00:00"))
        ):
            raise ValueError("season catalogue original/source/cutoff invalid")
        for index''', '''            or doc["results"] != len(doc["response"])
        ):
            raise ValueError("season catalogue original/source/cutoff invalid")
        seen = datetime.fromisoformat(meta["fetched_at_utc"].replace("Z", "+00:00"))
        if seen <= datetime.fromisoformat(cutoff.replace("Z", "+00:00")) and (
            newest is None or seen > newest[0]
        ):
            newest = seen, path, digest, doc
    if newest:
        _, path, digest, doc = newest
        for index'''),
)

# 八、十一月实测名单里「五项赛事所有赛季都没有伤停」那一条去掉，由目录的开关说了算
edit("stats_coverage.json",
('''"stage": "all"},
    {"endpoint": "injuries", "leagues": [98, 292, 169, 94, 848], "seasons": "all", "stage": "all"}
''', '''"stage": "all"}
'''), top=base / "data/api_football")

# 七、T194 测试造的假目录补上取回时间（一处）
if len(sys.argv) > 2:
    edit("test_t194_season_refresh.py",
    ('''    path.write_text(json.dumps(doc))
    latest = json''', '''    doc["provenance"] = dict(fetched_at_utc=clock.CLOCK.isoformat())
    path.write_text(json.dumps(doc))
    latest = json'''), top=base / "tests")
