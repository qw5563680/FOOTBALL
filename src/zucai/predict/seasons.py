"""UTC season boundaries for evaluation, independent of publisher labels."""

import re
from bisect import bisect_right
from dataclasses import dataclass
from functools import cache
from itertools import pairwise

import pandas as pd

from zucai.predict.base import utc

# Freeze the pre-T193 calendar for season_games in t142-v1, t148-v1 and t164-pre.
# Extend only the current tables below when adding competitions.
_LEGACY_CALENDAR_LEAGUES = frozenset(
    {
        "瑞超",
        "挪超",
        "芬超",
        "美职",
        "巴甲",
        "SWE",
        "NOR",
        "FIN",
        "USA",
        "BRA",
    }
)
CALENDAR_LEAGUES = {*_LEGACY_CALENDAR_LEAGUES, "韩职K2", "挪甲", "瑞典超甲"}


@dataclass(frozen=True)
class SeasonRule:
    """A UTC segment: recurring yearly boundary or a fixed transition label.

    Rules are ordered by effective_from; the next rule ends the current segment.
    A fixed label requires finite bounds on both sides.
    """

    effective_from: str | None
    start_month: int = 1
    label: str | None = None
    complete_eligible: bool = True


_CALENDAR_RULES = (SeasonRule(None),)
_CROSS_YEAR_RULES = (SeasonRule(None, start_month=7),)
_JPN_RULES = (
    SeasonRule(None),
    SeasonRule("2026-01-01T00:00Z", label="2026T", complete_eligible=False),
    SeasonRule("2026-08-01T00:00Z", start_month=8),
)


def _late_finish(until):
    """2019-20 stopped for the pandemic and ended after 1 July 2020; ``until`` precedes 2020-21."""
    return (
        SeasonRule(None, start_month=7),
        SeasonRule("2019-07-01T00:00Z", label="1920"),
        SeasonRule(until, start_month=7),
    )


_LEGACY_LEAGUE_SEASON_RULES = {
    "日职": _JPN_RULES,
    "JPN": _JPN_RULES,
    "韩职": _CALENDAR_RULES,
    "澳超": _CROSS_YEAR_RULES,
}
LEAGUE_SEASON_RULES = {
    **_LEGACY_LEAGUE_SEASON_RULES,
    "日乙": _JPN_RULES,
    "中超": (
        SeasonRule(None),
        SeasonRule("2021-01-01T00:00Z", label="2021"),
        SeasonRule("2022-02-01T00:00Z"),
    ),
    **dict.fromkeys(("俄超", "丹超", "德乙", "德丙", "英甲"), _late_finish("2020-08-01T00:00Z")),
    **dict.fromkeys(("沙职", "澳超"), _late_finish("2020-10-01T00:00Z")),
}


def _rules(league, *, legacy=False):
    overrides = _LEGACY_LEAGUE_SEASON_RULES if legacy else LEAGUE_SEASON_RULES
    calendar = _LEGACY_CALENDAR_LEAGUES if legacy else CALENDAR_LEAGUES
    return overrides.get(league, _CALENDAR_RULES if league in calendar else _CROSS_YEAR_RULES)


def _rule_for(stamp, league, *, legacy=False):
    for rule in reversed(_rules(league, legacy=legacy)):
        if rule.effective_from is None or utc(rule.effective_from) <= stamp:
            return rule
    raise ValueError(f"{league} 的赛季规则未覆盖 {stamp}")


@cache
def _history_calendars():
    """Use the supplier year as label. Two seasons can start in the same UTC year."""
    from zucai.league_registry import provider_entries
    from zucai.stats_scope import archived_calendar

    return {
        entry["config"]["league"]: _calendar(*archived_calendar(code))
        for code, entry in provider_entries("apif").items()
        if entry.get("history_only")
    }


def _calendar(years, windows):
    # Only repair years explicitly listed with unusable dates, not gaps between editions.
    labels = sorted(map(int, years))
    starts = {int(y): pd.Timestamp(interval[0], tz="UTC") for y, interval in windows.items()}
    if not starts:
        raise ValueError("历史赛事缺少可用的赛季起点")
    dates = []
    for year in labels:
        if year in starts:
            dates.append(starts[year])
            continue
        previous = max((y for y in starts if y < year), default=None)
        following = min((y for y in starts if y > year), default=None)
        if previous is None or following is None:
            anchor = previous if following is None else following
            start = starts[anchor] + pd.DateOffset(years=year - anchor)
        else:
            days = (starts[following] - starts[previous]).days
            start = starts[previous] + pd.Timedelta(
                days=days * (year - previous) // (following - previous)
            )
        dates.append(start)
    if any(a >= b for a, b in pairwise(dates)):
        raise ValueError("历史赛事赛季起点顺序不符")
    return labels, dates


def _anniversary(start, years):
    return start + pd.DateOffset(years=years)


def _catalogue_label(stamp, labels, dates):
    index = bisect_right(dates, stamp) - 1
    if 0 <= index < len(dates) - 1:
        return labels[index]
    edge = 0 if index < 0 else -1
    offset = stamp.year - dates[edge].year
    if stamp < _anniversary(dates[edge], offset):
        offset -= 1
    return labels[edge] + offset


def _catalogue_bounds(season, league, labels, dates):
    if not re.fullmatch(r"[12]\d{3}", season):
        raise ValueError(f"{league} 的赛季标签无效：{season}")
    year = int(season)
    if year < labels[0] or year >= labels[-1]:
        edge = 0 if year < labels[0] else -1
        offset = year - labels[edge]
        return _anniversary(dates[edge], offset), _anniversary(dates[edge], offset + 1)
    if year not in labels:
        raise ValueError(f"{league} 目录中没有这一季：{season}")
    index = labels.index(year)
    return dates[index], dates[index + 1]


def season_for(instant, league, *, legacy=False):
    stamp = utc(instant)
    if not legacy and (calendar := _history_calendars().get(league)):
        return str(_catalogue_label(stamp, *calendar))
    rule = _rule_for(stamp, league, legacy=legacy)
    if rule.label is not None:
        return rule.label
    if rule.start_month == 1:
        return str(stamp.year)
    year = stamp.year - (stamp.month < rule.start_month)
    return f"{year % 100:02d}{(year + 1) % 100:02d}"


def season_bounds(season, league, *, legacy=False):
    season = str(season)
    if not legacy and (calendar := _history_calendars().get(league)):
        return _catalogue_bounds(season, league, *calendar)
    rules = _rules(league, legacy=legacy)
    for index, rule in enumerate(rules):
        segment_low = utc(rule.effective_from) if rule.effective_from is not None else None
        segment_high = utc(rules[index + 1].effective_from) if index + 1 < len(rules) else None
        if rule.label is not None:
            if season == rule.label and segment_low is not None and segment_high is not None:
                return segment_low, segment_high
            continue
        if not re.fullmatch(r"\d{4}", season):
            continue
        if rule.start_month == 1:
            year = int(season)
            if not 1900 <= year < 2100:
                continue
        else:
            year = 2000 + int(season[:2])
            if (year + 1) % 100 != int(season[2:]):
                continue
        low = pd.Timestamp(year=year, month=rule.start_month, day=1, tz="UTC")
        high = pd.Timestamp(year=year + 1, month=rule.start_month, day=1, tz="UTC")
        if segment_low is not None:
            low = max(low, segment_low)
        if segment_high is not None:
            high = min(high, segment_high)
        if low < high:
            return low, high
    raise ValueError(
        f"{league} 的赛季标签无效：{season}；请使用该联赛适用的自然年、连续跨年或过渡季标签"
    )


def season_is_complete_eligible(season, league):
    """Transition competitions remain ineligible even after their end date."""
    low, _ = season_bounds(season, league)
    return _rule_for(low, league).complete_eligible


def parse_seasons(value, league):
    if value is None:
        return None
    items = value.split(",") if isinstance(value, str) else list(value)
    if not items or len(set(items)) != len(items):
        raise ValueError("赛季不能为空或重复")
    return sorted(items, key=lambda item: season_bounds(item, league)[0])


def next_season(season, league):
    return season_for(season_bounds(season, league)[1], league)


def latest_complete_seasons(as_of, league, count=2):
    if type(count) is not int or count <= 0:
        raise ValueError("完整赛季数量须为正整数")
    cursor, _ = season_bounds(season_for(as_of, league), league)
    result = []
    while len(result) < count:
        season = season_for(cursor - pd.Timedelta(nanoseconds=1), league)
        cursor, _ = season_bounds(season, league)
        if season_is_complete_eligible(season, league):
            result.append(season)
    return list(reversed(result))
