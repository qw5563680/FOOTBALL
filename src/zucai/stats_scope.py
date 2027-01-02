"""Approved technical collection routes and archived API-Football coverage evidence."""

import hashlib
import json
import logging
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import cache, lru_cache
from pathlib import Path

from zucai.league_registry import provider_entries
from zucai.sources.football_data import CONFIG_ROOT, read_json

LEGACY_DETAIL_LEAGUES = frozenset(
    {2, 3, 848, 98, 292, 188, 113, 103, 244, 119, 253, 169, 39, 140, 135, 78, 61, 88, 94}
    | {40, 62, 71}  # T256: index-only leagues, scores stay with football-data
)
LEGACY_INJURY_LEAGUES = frozenset({39, 140, 135, 78, 61, 88, 119, 113, 103, 253, 188})
ALWAYS_ASK_INJURIES = LEGACY_INJURY_LEAGUES | {2, 3, 235}
INJURY_INDEX_SEASONS = {
    103: range(2022, 2027),
    113: range(2022, 2027),
    253: range(2022, 2027),
    3: (2026,),
}
DETAILS = ("statistics", "events", "lineups", "players")
_ROUTES = provider_entries("apif")
_DISABLED = frozenset(
    int(code) for code, entry in _ROUTES.items() if not entry.get("technical", True)
)
TECHNICAL_LEAGUES = (
    LEGACY_DETAIL_LEAGUES
    | frozenset(
        int(code)
        for code, entry in _ROUTES.items()
        if entry["mode"] == "nations" or entry["daily"] or entry["backfill"]
    )
) - _DISABLED
CATALOGUE_PATH = CONFIG_ROOT / "api_football/season_coverage.json"
OBSERVED_PATH = CONFIG_ROOT / "api_football/stats_coverage.json"


def _response(raw):
    catalogue = json.loads(raw)
    if (
        not isinstance(catalogue, dict)
        or catalogue.get("get") != "leagues"
        or catalogue.get("errors") not in ([], {})
        or catalogue.get("paging") != {"current": 1, "total": 1}
        or not isinstance(catalogue.get("response"), list)
        or catalogue.get("results") != len(catalogue["response"])
    ):
        raise ValueError("需要已成功归档的完整 API-Football 目录")
    return catalogue["response"]


def _coverage(season):
    coverage = season["coverage"]
    fixtures = coverage["fixtures"]
    return dict(
        statistics=fixtures["statistics_fixtures"],
        events=fixtures["events"],
        lineups=fixtures["lineups"],
        players=fixtures["statistics_players"],
        injuries=coverage["injuries"],
    )


def crop_catalogue(raw, registered):
    """Reproduce the code-owned projection from a saved complete /leagues response."""
    leagues, season_windows = {}, {}
    for route in _response(raw):
        code = str(route["league"]["id"])
        if code not in registered:
            continue
        if code in leagues:
            raise ValueError(f"API-Football 目录联赛重复：{code}")
        selected = {}
        for season in route["seasons"]:
            year = season["year"]
            if type(year) is not int or not 1900 <= year <= 9999:
                raise ValueError(f"API-Football 目录赛季无效：{code}/{year}")
            fields = _coverage(season)
            if any(type(flag) is not bool for flag in fields.values()):
                raise ValueError(f"API-Football 目录覆盖标志不是布尔值：{code}/{year}")
            first = date.fromisoformat(season["start"])
            last = date.fromisoformat(season["end"])
            if year in selected:
                earliest = min(first, selected[year][0])
                logging.getLogger(__name__).warning(
                    "目录赛季重复 %s/%s，保留开始日 %s", code, year, earliest
                )
                if first >= selected[year][0]:
                    continue
            selected[year] = first, last, fields, season.get("current") is True
        flags, windows = {}, {}
        history = registered[code].get("history_only", False)
        for year, (first, last, fields, current) in selected.items():
            if history and current and year - 1 in selected:
                previous = selected[year - 1][2]
                fields = {key: value or previous[key] for key, value in fields.items()}
            flags[str(year)] = fields
            if first <= last:
                windows[str(year)] = [first.isoformat(), last.isoformat()]
            else:
                logging.getLogger(__name__).warning("目录赛季起止倒置 %s/%s，省略日期", code, year)
        leagues[code] = flags
        season_windows[code] = windows
    return dict(
        version=1,
        source_sha256=hashlib.sha256(raw).hexdigest(),
        leagues=leagues,
        season_windows=season_windows,
    )


@cache
def _catalogue(path):
    return read_json(path)


def archived_calendar(code):
    """Keep the season list even for editions whose dates were reversed."""
    data = _catalogue(CATALOGUE_PATH)
    return data["leagues"][code].keys(), data["season_windows"][code]


def catalogue_supports(league_id, season, endpoint):
    """True or false are claims for this exact season. None means it is unrecorded."""
    return _table()["leagues"].get(str(league_id), {}).get(str(season), {}).get(endpoint)


def catalogue_season(league_id, kickoff):
    """Use archived date ranges only when the fixture has one possible season."""
    day = kickoff.date().isoformat()
    windows = _table()["season_windows"].get(str(league_id), {})
    matches = [int(year) for year, (first, last) in windows.items() if first <= day <= last]
    return matches[0] if len(matches) == 1 else None


def catalogue_season_started(league_id, season, as_of):
    """Check the archived opening date for this exact provider season label."""
    windows = _table()["season_windows"].get(str(league_id), {})
    interval = windows.get(str(season))
    return interval is not None and interval[0] <= as_of.date().isoformat()


def in_newest_started_season(league_id, season, kickoff, as_of):
    """Incomplete calendars can list only the first half of a cross-year cup."""
    windows = _table()["season_windows"].get(str(league_id), {})
    if str(season) not in windows:
        return False
    start = date.fromisoformat(windows[str(season)][0])
    today = as_of.date()
    if not 0 <= (today - start).days < 365 or kickoff.date() < start:
        return False
    return not any(start.isoformat() < first <= today.isoformat() for first, _ in windows.values())


def catalogue_same_calendar_year(league_id, season):
    interval = _table()["season_windows"].get(str(league_id), {}).get(str(season))
    if interval is None:
        return None
    first, last = interval
    return first[:4] == last[:4]


@cache
def _observed_denials(path):
    return read_json(path)["unsupported"]


def unsupported_reason(league_id, season, endpoint, *, round_name=None):
    """Keep observed exclusions ahead of directory claims and preserve the prior scopes."""
    if league_id in _DISABLED:
        return "登记表写着先不问"
    for rule in _observed_denials(OBSERVED_PATH):
        if (
            rule["endpoint"].split("/")[-1] != endpoint
            or league_id not in rule["leagues"]
            or (rule["seasons"] != "all" and season not in rule["seasons"])
        ):
            continue
        if rule["stage"] == "qualification" and not any(
            word in (round_name or "").lower()
            for word in ("qualifying", "qualification", "preliminary")
        ):
            continue
        return "T30 实测 unsupported；待人工复核"
    if (endpoint == "injuries" and league_id in ALWAYS_ASK_INJURIES) or (
        endpoint in DETAILS and league_id in LEGACY_DETAIL_LEAGUES
    ):
        return None
    if endpoint in (*DETAILS, "injuries"):
        supported = catalogue_supports(league_id, season, endpoint)
        if supported is False:
            return "目录标注不提供"
        if supported is None and endpoint == "injuries":
            return "目录未确认伤停"
    return None


LOG = logging.getLogger(__name__)
LATEST = "state/catalogue/latest.json"
UNREADABLE = "目录原件读不出来"
RENAMED = "目录名称与已核准映射不符，须人工核对"
_active = ContextVar("technical_calendar", default=None)


@dataclass
class Directory:
    table: dict
    run: str = ""
    fetched: datetime | None = None
    digest: str = ""
    stopped: dict = field(default_factory=dict)
    bad_dates: dict = field(default_factory=dict)
    disjoint: dict = field(default_factory=dict)
    duplicates: list = field(default_factory=list)
    present: dict = field(default_factory=dict)
    current: set = field(default_factory=set)


def _table():
    return _active.get() or _catalogue(CATALOGUE_PATH)


@contextmanager
def use_directory(directory):
    """Limit implicit schedule lookups to this caller, including on exceptions."""
    token = _active.set(directory.table if directory is not None else None)
    try:
        yield
    finally:
        _active.reset(token)


class _NoApifPointer(ValueError):
    """Other providers can have a pointer before the first APIF probe."""


def pointer(data):
    doc = json.loads(data)
    if doc["version"] != 1:
        raise ValueError("目录版本无效")
    if isinstance(doc["providers"], dict) and "apif" not in doc["providers"]:
        raise _NoApifPointer("没有 API-Football 目录指针")
    entry = doc["providers"]["apif"]
    run = entry["run_id"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}", run) or entry["path"] != (
        f"state/catalogue/{run}/apif.json"
    ):
        raise ValueError("目录指针路径无效")
    return entry


def _capture(raw, info, digest):
    meta = json.loads(info)
    stamp = datetime.fromisoformat(meta["fetched_at_utc"])
    if (
        stamp.utcoffset() != timedelta(0)
        or meta["status_code"] != 200
        or meta["url"] != "https://v3.football.api-sports.io/leagues"
        or meta["sha256"] != digest
        or hashlib.sha256(raw).hexdigest() != digest
    ):
        raise ValueError(UNREADABLE)
    return stamp


def read_capture(read):
    """Read only the two files named by the checked APIF pointer."""
    index = read(LATEST)
    entry = pointer(index)
    folder = f"state/catalogue/{entry['run_id']}"
    raw_path, meta_path = f"{folder}/apif-raw.json", f"{folder}/apif-meta.json"
    raw, meta = read(raw_path), read(meta_path)
    stamp = _capture(raw, meta, entry["raw_sha256"])
    return entry, stamp, {raw_path: raw, meta_path: meta, LATEST: index}


def copy_directory(root, read):
    """Optional evidence on a frozen or sparse checkout. Store the pointer last."""
    from zucai.sources.base import _atomic_write

    try:
        entry, stamp, files = read_capture(read)
        for name, data in files.items():
            dest = root / name
            if dest.is_symlink() or not dest.resolve().is_relative_to(root.resolve()):
                raise ValueError("目录路径无效")
            if not dest.is_file() or dest.read_bytes() != data:
                dest.parent.mkdir(parents=True, exist_ok=True)
                _atomic_write(dest, data)
        LOG.info("取到赛季目录 %s %s %s", entry["run_id"], stamp.date(), entry["raw_sha256"][:12])
    except (OSError, KeyError, TypeError, AttributeError, ValueError):
        LOG.warning("赛季目录文件不全或核验失败，用代码里那张表")


def _date(value):
    if isinstance(value, str):
        try:
            day = date.fromisoformat(value)
            if day.isoformat() == value:
                return day
        except ValueError:
            pass
    return None


def _seasons(row, history):
    selected, duplicates = {}, set()
    if not isinstance(row["seasons"], list) or not row["seasons"]:
        raise ValueError("缺赛季")
    for season in row["seasons"]:
        year = season["year"]
        if type(year) is not int or not 1900 <= year <= 9999:
            raise ValueError("赛季年份无效")
        first = _date(season.get("start"))
        if year in selected:
            duplicates.add(str(year))
            if (first or date.max) >= (selected[year][0] or date.max):
                continue
        selected[year] = first, season
    flags, windows, bad = {}, {}, {}
    for year, (first, season) in selected.items():
        key = str(year)
        fields = _coverage(season)
        if not all(type(value) is bool for value in fields.values()):
            raise ValueError("覆盖开关无效")
        # Keep T197's current-season projection for history-only leagues.
        if history and season.get("current") is True and year - 1 in selected:
            previous = _coverage(selected[year - 1][1])
            fields = {k: v or previous[k] for k, v in fields.items()}
        flags[key] = fields
        last = _date(season.get("end"))
        if not first or not last:
            bad[key] = "缺日期或日期无效"
        elif first > last:
            bad[key] = "起止倒置"
        elif max(abs(first.year - year), abs(last.year - year)) >= 5:
            bad[key] = "日期年份与赛季相差过大"
        else:
            windows[key] = [first.isoformat(), last.isoformat()]
    current_years = {str(y) for y, (_, item) in selected.items() if item.get("current") is True}
    return flags, windows, bad, sorted(duplicates), current_years


@lru_cache(maxsize=8)
def _project(raw):
    """Crop a response once. A malformed competition cannot discard its neighbours."""
    items, errors = {}, {}
    for row in _response(raw):
        league = row["league"]
        code = str(league["id"])
        if code not in _ROUTES:
            continue
        if code in items or code in errors:
            items.pop(code, None)
            errors[code] = "目录编号重复"
            continue
        expected = _ROUTES[code]["config"].get("api_name")
        if expected and league.get("name") != expected:
            errors[code] = RENAMED
            continue
        try:
            items[code] = _seasons(row, _ROUTES[code].get("history_only"))
        except (KeyError, TypeError, AttributeError):
            errors[code] = "日期表字段不全"
        except ValueError as exc:
            errors[code] = str(exc)
    return items, errors


def _earlier(root, before, baseline):
    choices = []
    for path in (root / "state/catalogue").glob("*/apif-meta.json"):
        try:
            if (
                path.is_symlink()
                or path.parent.is_symlink()
                or not path.resolve().is_relative_to(root.resolve())
            ):
                continue
            meta = json.loads(path.read_bytes())
            stamp = datetime.fromisoformat(meta["fetched_at_utc"])
            if stamp < before and meta["sha256"] != baseline and meta["status_code"] == 200:
                choices.append((stamp, path, meta["sha256"]))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    for _, path, digest in sorted(choices, reverse=True):
        try:
            raw_path = path.with_name("apif-raw.json")
            if raw_path.is_symlink():
                continue
            raw = raw_path.read_bytes()
            _capture(raw, path.read_bytes(), digest)
            yield _project(raw)[0]
        except (OSError, ValueError, KeyError, TypeError):
            continue


def _overlay(base, raw, entry, stamp, root):
    valid, issues = _project(raw)
    table = dict(base, leagues=base["leagues"].copy(), season_windows=base["season_windows"].copy())
    result = Directory(table, entry["run_id"], stamp, entry["raw_sha256"])
    result.present = {code: set(item[0]) for code, item in valid.items()}
    selected = valid.copy()
    result.stopped = {c: issues.get(c, "目录里没有") for c in _ROUTES.keys() - valid.keys()}
    if result.stopped:
        for older in _earlier(root, stamp, base["source_sha256"]):
            for code in result.stopped.keys() - selected.keys():
                if code in older:
                    selected[code] = older[code]
            if len(selected) == len(_ROUTES):
                break
    for code, (flags, dates, bad, duplicates, current) in selected.items():
        result.current.update((code, year) for year in current)
        table["leagues"][code] = base["leagues"].get(code, {}) | flags
        windows = table["season_windows"][code] = base["season_windows"].get(code, {}).copy()
        result.duplicates.extend((code, year) for year in duplicates)
        for year, reason in bad.items():
            result.bad_dates[code, year] = reason
        for year, proposed in dates.items():
            old = windows.get(year)
            if old and (old[1] < proposed[0] or proposed[1] < old[0]):
                result.disjoint[code, year] = old, proposed
            else:
                windows[year] = proposed
    return result


def read_directory(root, *, files=None):
    """Use verified archived evidence at the named entry points only."""
    base = _catalogue(CATALOGUE_PATH)
    result = Directory(base)
    if root is not None and (Path(root) / LATEST).is_file():
        root = Path(root)

        def read(key):
            path = root / key
            if not path.resolve().is_relative_to(root.resolve()) or path.is_symlink():
                raise ValueError("目录路径无效")
            data = path.read_bytes()
            if files is not None and files[key] != hashlib.sha256(data).hexdigest():
                raise ValueError("目录文件指纹不符")
            return data

        try:
            entry, stamp, evidence = read_capture(read)
            raw = evidence[f"state/catalogue/{entry['run_id']}/apif-raw.json"]
            result = _overlay(base, raw, entry, stamp, root)
        except _NoApifPointer:
            pass
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            result.stopped = dict.fromkeys(_ROUTES, UNREADABLE)
            LOG.warning("%s，用代码里那张表", UNREADABLE)
    label = (
        f"{result.run} {result.fetched.date()} {result.digest[:12]}"
        if result.fetched
        else "代码里那张表"
    )
    LOG.info("赛季目录用%s，停住 %d 项", label, len(result.stopped))
    return result
