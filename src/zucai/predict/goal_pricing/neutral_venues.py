"""Approved neutral-venue rules for the full model only."""

import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from zucai.sources.apif_stats import instant
from zucai.sources.football_data import CONFIG_ROOT
from zucai.sources.sporttery import BEIJING

CONFIG = CONFIG_ROOT / "model/neutral_venues.json"


def _name(value):
    if not isinstance(value, str) or not value or value.strip() != value:
        raise ValueError("中立场配置的赛事、届次和球队名称必须非空")
    return value


def _day(value):
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("中立场配置日期须为北京时间 YYYY-MM-DD") from exc
    if parsed.isoformat() != value:
        raise ValueError("中立场配置日期须为北京时间 YYYY-MM-DD")
    return parsed


def _unique_object(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("中立场配置含重复字段")
    return fields


def _ground(row, hosts):
    # Two hosts in one match: the listed home side keeps the advantage.
    return next((side for side in ("home", "away") if row[side] in hosts), "neutral")


@dataclass(frozen=True)
class _Edition:
    edition: str
    starts: date
    ends: date
    hosts: frozenset[str]


@dataclass(frozen=True)
class NeutralVenues:
    editions: dict[str, tuple[_Edition, ...]] = field(default_factory=dict)
    fixtures: frozenset[tuple[str | None, date, frozenset[str]]] = frozenset()
    hosts: dict[tuple[str | None, date, frozenset[str]], str] = field(default_factory=dict)

    @classmethod
    def read(cls, path=None):
        document = json.loads(
            Path(CONFIG if path is None else path).read_bytes(), object_pairs_hook=_unique_object
        )
        if (
            not isinstance(document, dict)
            or document.keys() != {"version", "editions", "fixtures"}
            or type(document["version"]) is not int
            or document["version"] != 1
            or not isinstance(document["editions"], list)
            or not isinstance(document["fixtures"], list)
        ):
            raise ValueError("中立场配置须包含版本、届次规则和单场规则")
        editions = defaultdict(list)
        for entry in document["editions"]:
            if (
                not isinstance(entry, dict)
                or entry.keys() != {"league", "edition", "start_beijing", "end_beijing", "hosts"}
                or not isinstance(entry["hosts"], list)
                or not entry["hosts"]
            ):
                raise ValueError("中立场届次规则缺少赛事、届次、起止日或东道主")
            hosts = frozenset(_name(team) for team in entry["hosts"])
            edition = _Edition(
                _name(entry["edition"]),
                _day(entry["start_beijing"]),
                _day(entry["end_beijing"]),
                hosts,
            )
            league = _name(entry["league"])
            if (
                edition.starts > edition.ends
                or len(hosts) != len(entry["hosts"])
                or any(
                    existing.edition == edition.edition
                    or (edition.starts <= existing.ends and existing.starts <= edition.ends)
                    for existing in editions[league]
                )
            ):
                raise ValueError("中立场届次重复、日期区间重叠或东道主配置无效")
            editions[league].append(edition)
        fixtures, venues = set(), {}
        for entry in document["fixtures"]:
            if not isinstance(entry, dict) or set(entry) - {"league", "host"} != {
                "date_beijing",
                "home",
                "away",
            }:
                raise ValueError("中立场单场规则须指定日期和两队")
            sides = frozenset((_name(entry["home"]), _name(entry["away"])))
            league = _name(entry["league"]) if "league" in entry else None
            key = league, _day(entry["date_beijing"]), sides
            if len(sides) != 2 or key in fixtures:
                raise ValueError("中立场单场规则重复或两支球队相同")
            fixtures.add(key)
            if "host" in entry:
                if not isinstance(entry["host"], str) or entry["host"] not in sides:
                    raise ValueError("中立场单场规则的东道主须是两队之一")
                venues[key] = entry["host"]
        return cls(
            {name: tuple(items) for name, items in editions.items()}, frozenset(fixtures), venues
        )

    def classify(self, row):
        """Say who plays at home: "home", "away", "neutral", or None without a rule."""
        league = row.get("league")
        editions = self.editions.get(league, ())
        if (not editions and not self.fixtures) or not row.get("home") or not row.get("away"):
            return None
        sides = frozenset((row["home"], row["away"]))
        day = instant(row["kickoff_utc"]).astimezone(BEIJING).date()
        for rule in ((league, day, sides), (None, day, sides)):
            if rule in self.fixtures:
                return _ground(row, {self.hosts[rule]} if rule in self.hosts else ())
        edition = next((item for item in editions if item.starts <= day <= item.ends), None)
        return _ground(row, edition.hosts) if edition else None

    def apply(self, row):
        """Return the original row when no approved rule changes its venue flag."""
        ground = self.classify(row)
        if ground is None:
            return row
        if bool(row.get("neutral_venue", False)) != (ground == "neutral"):
            row = dict(row, neutral_venue=ground == "neutral")
        if bool(row.get("away_ground", False)) != (ground == "away"):
            row = dict(row, away_ground=ground == "away")
        return row
