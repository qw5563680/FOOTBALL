"""Verified Nations League identities and separately signed senior approvals."""

import json
import re
from collections import defaultdict
from datetime import date, timedelta
from functools import lru_cache

from zucai.national_team_scope import senior_competitions
from zucai.sources.apif_aliases import binding_scope_allows, validate_approvals
from zucai.sources.base import _atomic_write
from zucai.sources.football_data import CONFIG_ROOT, read_json

LEAGUE = "欧国联"
SENIOR_CATEGORY = "national/men/senior/standard"
SENIOR_EVIDENCE = "national_provider_identity"
SOURCE_PREFIXES = ("apif:", "fdorg:", "fd:", "jc:")
_HAN = re.compile(r"[\u3400-\u9fff\U00020000-\U000323af]")


@lru_cache(maxsize=1)
def identities():
    return read_json(CONFIG_ROOT / "api_football/nations.json")


@lru_cache(maxsize=1)
def senior_approval_document():
    # Archived T51 plans pin the legacy document byte-for-byte.
    return read_json(CONFIG_ROOT / "api_football/nations_senior_approvals.json")


def senior_approval(entry):
    items = entry.get("evidence") if isinstance(entry, dict) else None
    return isinstance(items, list) and any(
        isinstance(evidence, dict) and evidence.get("kind") == SENIOR_EVIDENCE for evidence in items
    )


def _provider_id(value):
    return str(value) if re.fullmatch(r"[1-9][0-9]*", str(value)) else None


def _verified_name(entry, key):
    name = entry.get("name")
    evidence = entry.get("evidence")
    return (
        isinstance(name, str)
        and bool(name.strip())
        and isinstance(evidence, list)
        and any(
            isinstance(row, dict)
            and row.get("kind") == SENIOR_EVIDENCE
            and _provider_id(row.get("provider_team_id")) == key
            and row.get("provider_name") == name
            and re.fullmatch(r"[0-9a-f]{40}", str(row.get("data_commit")))
            and isinstance(row.get("path"), str)
            and row["path"].startswith("state/")
            and ".." not in row["path"].split("/")
            for row in evidence
        )
    )


def _other_jc_spellings(groups, european):
    spellings, held = {}, {}
    owners = defaultdict(set)
    alternates = set()
    for key, entries in groups.items():
        for entry in entries:
            canonical = entry.get("canonical")
            if isinstance(canonical, str) and canonical.strip():
                owners[canonical.strip()].add(key)
            if "other_jc_names" not in entry:
                continue
            names = entry["other_jc_names"]
            if not isinstance(names, list):
                held[key] = "other_jc_names 必须是中文队名数组"
                continue
            cleaned = []
            for value in names:
                name = value.strip() if isinstance(value, str) else ""
                if name.casefold().startswith(SOURCE_PREFIXES):
                    held[key] = f"竞彩备用写法不能带来源前缀：{name}"
                    continue
                if not name.isprintable() or not _HAN.search(name):
                    held[key] = "竞彩备用写法必须是非空中文队名"
                    continue
                if name == canonical:
                    held[key] = f"竞彩备用写法与本条规范名相同：{name}"
                elif name in cleaned:
                    held[key] = f"本条竞彩备用写法重复：{name}"
                elif name in european:
                    held[key] = f"竞彩备用写法与欧洲表规范名冲突：{name}"
                cleaned.append(name)
                owners[name].add(key)
                alternates.add(name)
            spellings[key] = cleaned

    for name, keys in sorted(owners.items()):
        if len(keys) > 1 and (name in alternates or keys.intersection(spellings)):
            for key in keys:
                held.setdefault(key, f"竞彩队名在多个批准条目中重复：{name}")
    return spellings, held


def senior_approval_records():
    """Return usable non-European additions and precise reasons for held entries."""
    document = senior_approval_document()
    if (
        not isinstance(document, dict)
        or type(document.get("schema_version")) is not int
        or document["schema_version"] != 1
        or not isinstance(document.get("senior_approvals"), list)
    ):
        raise ValueError("成年男子国家队批准段版本无效或缺少逐条列明的数组")
    current_europe = identities()["teams"]
    groups = defaultdict(list)
    for entry in document["senior_approvals"]:
        key = _provider_id(entry.get("provider_team_id")) if isinstance(entry, dict) else None
        if key is None:
            raise ValueError("成年男子国家队批准条目缺少正整数接口球队编号")
        groups[key].append(entry)
    spellings, spelling_holds = _other_jc_spellings(
        groups, {entry["canonical"] for entry in current_europe.values()}
    )
    verified, held = {}, {}
    senior = set(senior_competitions().values())
    for key, entries in groups.items():
        entry = entries[0]
        scope = entry.get("binding_scope")
        canonical = entry.get("canonical")
        if len(entries) != 1 or key in current_europe:
            held[key] = "国家队接口编号在现有表或新增表重复，无法唯一核实规范队名"
        elif entry.get("status") != "approved" or entry.get("approved_by") != "qw5563680":
            held[key] = "国家队球队对应尚未得到所有者批准"
        elif not isinstance(scope, dict) or scope.get("category") != SENIOR_CATEGORY:
            held[key] = "不是已核实的成年男子国家队类别"
        elif not isinstance(scope.get("leagues"), list) or any(
            not isinstance(league, str) or league not in senior for league in scope["leagues"]
        ):
            held[key] = "适用赛事须逐项指定为成年男子国家队赛事清单中的赛事"
        elif (
            not isinstance(canonical, str)
            or not canonical.strip()
            or canonical != canonical.strip()
            or canonical.casefold().startswith(SOURCE_PREFIXES)
            or not _verified_name(entry, key)
        ):
            held[key] = "缺少规范队名或可复核的归档接口英文队名及编号"
        elif key in spelling_holds:
            held[key] = spelling_holds[key]
        else:
            try:
                if not scope["leagues"] or len(scope["leagues"]) != len(set(scope["leagues"])):
                    raise ValueError("适用赛事缺失或重复")
                validate_approvals(
                    {league: {key: entry} for league in scope["leagues"]}, require_metadata=True
                )
                if "start_utc" in scope or "end_utc" in scope:
                    binding_scope_allows(
                        entry, scope["leagues"][0], kickoff_utc=scope.get("start_utc")
                    )
            except ValueError as exc:
                held[key] = f"国家队批准或适用范围无效：{exc}"
            else:
                verified[key] = (
                    dict(entry, other_jc_names=spellings[key]) if key in spellings else entry
                )
    return verified, held


@lru_cache(maxsize=1)
def sfc_aliases():
    return read_json(CONFIG_ROOT / "team_aliases/sfc.json")


class UnknownSfcTeam(ValueError):
    """The printed ID/name has no reviewed identity; it must not become a guess."""

    def __init__(self, provider_id, label):
        self.missing_teams = [{"provider_id": provider_id, "label": label}]
        super().__init__("欧国联队名对照表缺该队")


def sfc_team(provider_id, label):
    """An ID plus the original printed label must agree before expanding a short name."""
    entry = identities()["sfc"].get(provider_id)
    if entry is None:
        candidate = sfc_aliases().get(LEAGUE, {}).get(provider_id, {})
        if (
            candidate.get("status") == "approved"
            and candidate.get("scope") == "national_team"
            and candidate.get("evidence")
        ):
            canonical = identities()["teams"].get(str(candidate.get("apif_id")), {})
            if canonical.get("canonical") != candidate.get("canonical"):
                raise ValueError("欧国联核准别名与标准国家队身份冲突")
            entry = candidate
    if entry is None:
        if provider_id and any(r["label"] == label for r in identities()["sfc"].values()):
            raise ValueError("欧国联期次球队名称与已核验编号冲突")
        raise UnknownSfcTeam(provider_id, label)
    if label not in (entry["label"], entry["canonical"]):
        raise ValueError("欧国联球队编号与期次原队名冲突")
    return entry["canonical"]


def collect_editions(now, state, common, *, fetch):
    """One verified season page per edition, refresh active fixtures once per UTC day."""
    config = read_json(CONFIG_ROOT / "api_football/leagues.json")["5"]
    seasons = sorted(config["seasons_available"], reverse=True)
    cursor = state / "nations_league.json"
    receipts = read_json(cursor) if cursor.exists() else {}
    today = now.date().isoformat()
    for season in seasons:
        previous = receipts.get(str(season))
        if previous:
            age = (now.date() - date.fromisoformat(previous["day"])).days
            retry_conflicts = previous["conflicts"] and age >= 7
            historical = season in (2018, 2020, 2022, 2024)
            needs_page = historical and not previous.get("season_recorded")
            if age == 0 or (season != seasons[0] and not retry_conflicts and not needs_page):
                continue
        result = fetch(
            league_id="5",
            seasons=[season],
            assume=timedelta(hours=6),
            quota_path=state / "api_football_quota.json",
            **common,
        )
        (capture,) = result["files"]
        if not capture["outcomes"]:
            raise ValueError(f"欧国联 {season} 没有通过核验的比赛")
        receipts[str(season)] = dict(
            day=today,
            season_recorded=True,
            raw_sha256=capture["raw_sha256"],
            accepted=len(capture["outcomes"]),
            rejected=result["rejected_rows"],
            conflicts=result["suspected_duplicates"],
        )
        state.mkdir(parents=True, exist_ok=True)
        _atomic_write(cursor, (json.dumps(receipts, sort_keys=True) + "\n").encode())
        yield result
