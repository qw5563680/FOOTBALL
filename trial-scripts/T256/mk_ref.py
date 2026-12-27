"""T256 参考改法（写单时离线试用）：在一份主干副本上改登记表和三处读法。
用法：python3 -I mk_ref.py <副本目录>"""
import json, sys
from pathlib import Path
root = Path(sys.argv[1]); path = root / "data/league_map.json"
doc = json.loads(path.read_text(encoding="utf-8")); apif = doc["providers"]["apif"]
TICKET = "docs/tasks/T256-three-leagues-api-details.md"
NEW = {"40": "master-006", "62": "master-013", "71": "master-019"}
GAMES = {"40": 120, "62": 38, "71": 51}
SPAN = {"40": "2026-11-03 to 2026-12-26", "62": "2026-11-02 to 2026-12-14", "71": "2026-11-02 to 2026-12-03"}
for code, row_id in NEW.items():
    entry = apif[code]; old = entry["config"]
    assert entry["status"] == "candidate"
    seen = dict(
        kind="stored_fixture_identity",
        claim=f"All {GAMES[code]} finished fixtures of league {code} on the archived date pages (kickoffs {SPAN[code]}) fall on the stored {old['league']} match with the same kickoff instant and the same home and away teams; every score already stored agrees.",
        source=TICKET,
    )
    scope = dict(
        kind="task_scope",
        claim="T256 opens the fixture index and technical details only; scores and schedules keep their existing sources.",
        source=TICKET,
    )
    config = {**old, "index_only": True, "notes": "T256：只用接口的赛程页建比赛索引，好把首发、球员、事件、技术统计和伤停挂到已有的比赛上；比分、赛程照旧用原来的来源，不从接口导入比赛。"}
    entry.update(status="verified", mode="index_only", config=config, evidence=[*entry["evidence"], seen, scope])
    entry["verified_scope"] = "index_and_technical_details_only"
    entry["access_status"] = entry.pop("access_status")
    row = next(r for r in doc["competitions"] if r["master_row_id"] == row_id)
    assert row["project_name"] == old["league"]
    mapping = next(m for m in row["mappings"] if m["provider"] == "apif")
    assert mapping == dict(provider="apif", code=None, status="candidate", evidence=[])
    catalogue = next(e for e in entry["evidence"] if e["kind"] == "apif_raw_catalogue")
    mapping.update(code=code, status="verified", evidence=[catalogue, seen])
    row["api_catalogue_proposal"].update(
        status="verified", review_status="verified",
        reason="T256：目录里的名称、国家、类型对上，存下来的每日赛程页又逐场对上库里的比赛；目录年份仍不是账号权限。",
    )
path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def sub(name, *pairs):
    p = root / name; s = p.read_text(encoding="utf-8")
    for a, b in pairs:
        assert s.count(a) == 1, (name, a, s.count(a)); s = s.replace(a, b)
    p.write_text(s, encoding="utf-8")

sub("src/zucai/stats_scope.py", ("    {2, 3, 848, 98, 292, 188, 113, 103, 244, 119, 253, 169, 39, 140, 135, 78, 61, 88, 94}\n",
    "    {2, 3, 848, 98, 292, 188, 113, 103, 244, 119, 253, 169, 39, 140, 135, 78, 61, 88, 94}\n    | {40, 62, 71}  # T256: index-only leagues, scores stay with football-data\n"))
sub("src/zucai/stats_link.py", ("CALENDAR_LEAGUES = {292, 113, 103, 244, 253, 169}", "CALENDAR_LEAGUES = {292, 113, 103, 244, 253, 169, 71}"),
    ("from zucai.sources.api_football import APIF_INDEX_LEAGUE_IDS, LEAGUES\n", "from zucai.sources.api_football import APIF_INDEX_LEAGUE_IDS\n"),
    ("from zucai.models import ApifFixtureIndex, Match, MatchEvent, MatchLineup, MatchStat, Result\n", "from zucai.league_registry import provider_config\nfrom zucai.models import ApifFixtureIndex, Match, MatchEvent, MatchLineup, MatchStat, Result\n"),
    ("from zucai.sources.football_data import read_json\n", ""),
    ("    config = read_json(LEAGUES) if config is None else config\n", "    config = provider_config(\"apif\") if config is None else config\n"))
sub("src/zucai/stats_context.py", ("    config = read_json(LEAGUES)\n", "    config = provider_config(\"apif\")\n"), ("from zucai.sources.api_football import LEAGUES\n", ""),
    ("from zucai.models import ApifFixtureIndex, Match\n", "from zucai.league_registry import provider_config\nfrom zucai.models import ApifFixtureIndex, Match\n"))
sub("src/zucai/stats_schedule.py", ("    leagues = read_json(LEAGUES)\n", "    leagues = provider_config(\"apif\")\n"),
    ("from zucai.sources.api_football import APIF_INDEX_LEAGUE_IDS, LEAGUES\n", "from zucai.sources.api_football import APIF_INDEX_LEAGUE_IDS\n"),
    ("from zucai.league_registry import provider_entries\n", "from zucai.league_registry import provider_config, provider_entries\n"))
sub("src/zucai/cloud_identity_probe.py",
    ("# 其中 39/140/135/78/61/88/94 本就在已核准的 identity-only 范围内；40/62/71 尚未进入\n# provider_config，在登记之前集合不改变任何行为（identity_codes 只在显式给出且已配置时放行）。\n",
     "# 其中 39/140/135/78/61/88/94 本就在已核准的 identity-only 范围内；40/62/71 登记为只建索引\n# （T256），这里照旧不放行：队名对照用存档的赛季页离线核，不走这条手动核验。\n"),
    ("        allowed = allowed | {code for code in historical if code in configured}\n",
     "        allowed = allowed | {\n            code\n            for code in historical\n            if code in configured and not configured[code].get(\"index_only\")\n        }\n"))
sub("src/zucai/sources/api_football.py", ("            raise LocalValidationError(\"索引请求仅限七个桥接联赛和欧冠，以及 2022 起的已开始赛季\")\n",
     "            raise LocalValidationError(\n                \"索引请求仅限登记为桥接或只建索引的联赛，以及 2022 起的已开始赛季\"\n            )\n"))
