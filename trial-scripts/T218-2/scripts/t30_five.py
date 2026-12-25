# T30 那条伤停规则管的 5 项赛事：代码里那张表上各季的伤停开关（只读，不联网）。用法：t30_five.py <程序根>
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
table = json.loads((root / "data/api_football/season_coverage.json").read_text(encoding="utf-8"))["leagues"]
rules = json.loads((root / "data/api_football/stats_coverage.json").read_text(encoding="utf-8"))
print("stats_coverage.json 顶层键：", list(rules))
print("其中伤停那一条：", json.dumps([r for r in rules.get("rules", rules.get("denials", [])) if "injur" in json.dumps(r)], ensure_ascii=False)[:600])
for code, name in (("98", "日职"), ("292", "韩职"), ("169", "中超"), ("94", "葡超"), ("848", "欧协联")):
    seasons = {y: f.get("injuries") for y, f in sorted(table[code].items()) if int(y) >= 2022}
    print(name, code, seasons)
