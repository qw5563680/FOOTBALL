"""Reviewed exact competition names printed by the 500.com SFC and bridge pages."""

import json
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from zucai.league_registry import load_registry
from zucai.sources.football_data import CONFIG_ROOT

PATH = CONFIG_ROOT / "team_aliases/sfc_leagues.json"
REVIEW = r"https://github\.com/qw5563680/FOOTBALL/pull/[1-9][0-9]*"


def load(path=None):
    document = json.loads(Path(path or PATH).read_bytes())
    entries = document.get("leagues") if isinstance(document, dict) else None
    if not isinstance(entries, dict) or document.get("version") != 1:
        raise ValueError("胜负彩赛事名对照表结构无效")
    table = {}
    for label, entry in entries.items():
        message = f"胜负彩赛事名对照条目无效：{label}"
        if (
            not label.strip()
            or not isinstance(entry, dict)
            or not isinstance(entry.get("canonical"), str)
            or not entry["canonical"].strip()
            or label == entry["canonical"]
        ):
            raise ValueError(message)
        if entry.get("status") != "approved":
            continue
        try:
            approved = datetime.fromisoformat(entry.get("approved_utc"))
        except (TypeError, ValueError) as exc:
            raise ValueError(message) from exc
        if (
            entry.get("approved_by") != "qw5563680"
            or not re.fullmatch(REVIEW, str(entry.get("approval_pr", "")))
            or approved.utcoffset() is None
            or not isinstance(entry.get("evidence"), list)
            or not entry["evidence"]
            or any(
                not isinstance(source, dict) or not source.get("source_url")
                for source in entry["evidence"]
            )
            or not isinstance(entry.get("legacy_bridge", False), bool)
        ):
            raise ValueError(message)
        table[label] = entry
    if any(entry["canonical"] in table for entry in table.values()):
        raise ValueError("胜负彩赛事名对照须直接指向库内赛事名")
    return table


@lru_cache(maxsize=1)
def league_names():
    return load()


def league_key(label):
    entry = league_names().get(label)
    return entry["canonical"] if entry else label


def stored_league_key(label):
    """Preserve the original Swedish equivalence on the stored side of a bridge."""
    entry = league_names().get(label)
    return entry["canonical"] if entry and entry.get("legacy_bridge", False) else label


def checks_bridge_identity(label):
    """Use the additional bridge checks when a new competition alias is involved."""
    entry = league_names().get(label)
    return entry is not None and not entry.get("legacy_bridge", False)


@lru_cache(maxsize=1)
def registered_leagues():
    """Recognize configured competition names even before matches are available."""
    registry = load_registry()
    canonical = {row["project_name"] for row in registry["competitions"]}
    canonical.update(
        entry["config"]["league"]
        for entries in registry["providers"].values()
        for entry in entries.values()
    )
    canonical.update(entry["canonical"] for entry in league_names().values())
    return frozenset(canonical)
