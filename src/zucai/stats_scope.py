"""Approved technical collection routes and archived API-Football coverage evidence."""

import hashlib
import json
from datetime import date
from functools import cache

from zucai.league_registry import provider_entries
from zucai.sources.football_data import CONFIG_ROOT, read_json

LEGACY_DETAIL_LEAGUES = frozenset(
    {2, 3, 848, 98, 292, 188, 113, 103, 244, 119, 253, 169, 39, 140, 135, 78, 61, 88, 94}
    | {40, 62, 71}  # T256: index-only leagues, scores stay with football-data
)
LEGACY_INJURY_LEAGUES = frozenset({39, 140, 135, 78, 61, 88, 119, 113, 103, 253, 188})
INJURY_INDEX_SEASONS = {
    103: range(2022, 2027),
    113: range(2022, 2027),
    253: range(2022, 2027),
    3: (2026,),
}
DETAILS = ("statistics", "events", "lineups", "players")
TECHNICAL_LEAGUES = LEGACY_DETAIL_LEAGUES | frozenset(
    int(code)
    for code, entry in provider_entries("apif", modes={"import", "nations"}).items()
    if entry["mode"] == "nations" or entry["daily"] or entry["backfill"]
)
CATALOGUE_PATH = CONFIG_ROOT / "api_football/season_coverage.json"
OBSERVED_PATH = CONFIG_ROOT / "api_football/stats_coverage.json"


def crop_catalogue(raw, registered):
    """Reproduce the code-owned projection from a saved complete /leagues response."""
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
    leagues, season_windows = {}, {}
    for route in catalogue["response"]:
        code = str(route["league"]["id"])
        if code not in registered:
            continue
        if code in leagues:
            raise ValueError(f"API-Football 目录联赛重复：{code}")
        flags, windows = {}, {}
        for season in route["seasons"]:
            year = season["year"]
            if type(year) is not int or not 1900 <= year <= 9999 or str(year) in flags:
                raise ValueError(f"API-Football 目录赛季无效或重复：{code}/{year}")
            year = str(year)
            coverage = season["coverage"]
            fixtures = coverage["fixtures"]
            fields = dict(
                statistics=fixtures["statistics_fixtures"],
                events=fixtures["events"],
                lineups=fixtures["lineups"],
                players=fixtures["statistics_players"],
                injuries=coverage["injuries"],
            )
            if any(type(flag) is not bool for flag in fields.values()):
                raise ValueError(f"API-Football 目录覆盖标志不是布尔值：{code}/{year}")
            first = date.fromisoformat(season["start"])
            last = date.fromisoformat(season["end"])
            if first > last:
                raise ValueError(f"API-Football 目录赛季起止时间无效：{code}/{year}")
            flags[year] = fields
            windows[year] = [first.isoformat(), last.isoformat()]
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


def catalogue_supports(league_id, season, endpoint):
    """True or false are claims for this exact season. None means it is unrecorded."""
    return (
        _catalogue(CATALOGUE_PATH)["leagues"]
        .get(str(league_id), {})
        .get(str(season), {})
        .get(endpoint)
    )


def catalogue_season(league_id, kickoff):
    """Use archived date ranges only when the fixture has one possible season."""
    day = kickoff.date().isoformat()
    windows = _catalogue(CATALOGUE_PATH)["season_windows"].get(str(league_id), {})
    matches = [int(year) for year, (first, last) in windows.items() if first <= day <= last]
    return matches[0] if len(matches) == 1 else None


def catalogue_season_started(league_id, season, as_of):
    """Check the archived opening date for this exact provider season label."""
    windows = _catalogue(CATALOGUE_PATH)["season_windows"].get(str(league_id), {})
    interval = windows.get(str(season))
    return interval is not None and interval[0] <= as_of.date().isoformat()


def in_newest_started_season(league_id, season, kickoff, as_of):
    """Incomplete calendars can list only the first half of a cross-year cup."""
    windows = _catalogue(CATALOGUE_PATH)["season_windows"].get(str(league_id), {})
    if str(season) not in windows:
        return False
    start = date.fromisoformat(windows[str(season)][0])
    today = as_of.date()
    if not 0 <= (today - start).days < 365 or kickoff.date() < start:
        return False
    return not any(start.isoformat() < first <= today.isoformat() for first, _ in windows.values())


def catalogue_same_calendar_year(league_id, season):
    interval = _catalogue(CATALOGUE_PATH)["season_windows"].get(str(league_id), {}).get(str(season))
    if interval is None:
        return None
    first, last = interval
    return first[:4] == last[:4]


@cache
def _observed_denials(path):
    return read_json(path)["unsupported"]


def unsupported_reason(league_id, season, endpoint, *, round_name=None):
    """Keep observed exclusions ahead of directory claims and preserve the prior scopes."""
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
    if (endpoint == "injuries" and league_id in LEGACY_INJURY_LEAGUES) or (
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
