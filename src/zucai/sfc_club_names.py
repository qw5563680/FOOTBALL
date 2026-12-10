"""Owner-approved club short names printed by the 14-match lottery source.

The approval table keeps each entry under its original competition. SFC can reuse the
exact provider team ID and printed label across club competitions. The JC backup
continues to look up approvals under their original competition.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from zucai.sfc_notice_approvals import approved_short_name, load_approvals
from zucai.sources.football_data import CONFIG_ROOT
from zucai.sources.sporttery_aliases import NATIONAL_TEAM_COMPETITIONS
from zucai.sources.teams import normalize_team

PATH = CONFIG_ROOT / "team_aliases/sfc_clubs.json"
REVIEW = r"https://github\.com/qw5563680/FOOTBALL/pull/[1-9][0-9]*"


def load(path=None):
    document = json.loads(Path(path or PATH).read_bytes())
    leagues = document.get("leagues") if isinstance(document, dict) else None
    if (
        not isinstance(document, dict)
        or document.get("version") != 1
        or not isinstance(leagues, dict)
    ):
        raise ValueError("胜负彩俱乐部简称表结构无效")
    table = {}
    approved_names = {}
    notice_approvals = None
    for league, entries in leagues.items():
        if not isinstance(entries, dict):
            raise ValueError(f"胜负彩俱乐部简称表联赛条目无效：{league}")
        for provider_id, entry in entries.items():
            if (
                not isinstance(entry, dict)
                or not re.fullmatch(r"[1-9][0-9]*", str(provider_id))
                or any(
                    not isinstance(entry.get(key), str) or not entry[key].strip()
                    for key in ("label", "canonical", "status", "approved_by", "approved_utc")
                )
                or (
                    "t175_evidence_sha256" not in entry
                    and (
                        normalize_team(entry["canonical"]) != entry["canonical"]
                        or entry["label"] == entry["canonical"]
                    )
                )
            ):
                raise ValueError(f"胜负彩俱乐部简称条目无效：{league}/{provider_id}")
            if entry["status"] != "approved":
                continue
            if entry["approved_by"] != "qw5563680" or not re.fullmatch(
                REVIEW, str(entry.get("approval_pr", ""))
            ):
                raise ValueError(f"胜负彩俱乐部简称缺少所有者批准记录：{league}/{provider_id}")
            if "t175_evidence_sha256" in entry:
                if notice_approvals is None:
                    notice_approvals = load_approvals()
                approved_short_name(notice_approvals, league, provider_id, entry)
            location = f"{league}/{provider_id}"
            pair = (str(provider_id), entry["label"])
            previous_location, previous_name = approved_names.setdefault(
                pair, (location, entry["canonical"])
            )
            if previous_name != entry["canonical"]:
                raise ValueError(
                    f"胜负彩俱乐部简称冲突：{entry['label']}，"
                    f"{previous_location} 指向 {previous_name}，"
                    f"{location} 指向 {entry['canonical']}"
                )
            table[league, str(provider_id)] = entry
    return table


@lru_cache(maxsize=1)
def _table():
    return load()


def club_name(league, provider_id, label, *, across_competitions=False):
    """The approved stored name for one printed short name, or None.

    The source's team ID and the label as printed must both agree with the entry.
    """
    if provider_id is None:
        return None
    provider_id = str(provider_id)
    table = _table()
    entry = table.get((league, provider_id))
    if entry is not None and entry["label"] == label:
        return entry["canonical"]
    if across_competitions and league not in NATIONAL_TEAM_COMPETITIONS:
        for (_, team_id), approved in table.items():
            if team_id == provider_id and approved["label"] == label:
                return approved["canonical"]
    return None
