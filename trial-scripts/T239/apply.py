"""把 T239 第一批的两季写进导出来的主干副本（只给写单时试用）。"""
import json, sys
from pathlib import Path

root = Path(sys.argv[1])
path = root / "data/model/league_zones.json"
raw = path.read_text(encoding="utf-8")
doc = json.loads(raw)
assert json.dumps(doc, ensure_ascii=False, indent=2) + "\n" == raw, "现有文件不是这个写法"
leagues = doc["leagues"]
assert "2027" not in leagues["巴甲"] and "2027" not in leagues["美职"]
leagues["巴甲"]["2027"] = dict(
    teams=20,
    rounds=38,
    europe_slots=5,
    relegation_slots=4,
    regular_only=True,
    europe_ceiling=8,
    evidence=["https://en.wikipedia.org/wiki/2027_Campeonato_Brasileiro_S%C3%A9rie_A"],
)
assert {k: v for k, v in leagues["巴甲"]["2026"].items() if k != "evidence"} == {
    k: v for k, v in leagues["巴甲"]["2027"].items() if k != "evidence"
}
leagues["美职"]["2027"] = dict(
    teams=30,
    rounds=14,
    format="conferences",
    leader="league",
    members=leagues["美职"]["2026"]["members"],
    europe_slots=8,
    relegation_slots=0,
    regular_only=True,
    europe_ceiling=8,
    evidence=[
        "https://en.wikipedia.org/wiki/2027_Major_League_Soccer_season",
        "https://www.mlssoccer.com/news/2027-mls-sprint-season-what-to-know",
    ],
)
assert list(leagues["巴甲"]["2027"]) == list(leagues["巴甲"]["2026"])
assert list(leagues["美职"]["2027"]) == list(leagues["美职"]["2026"])
path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("季数", sum(map(len, leagues.values())))
