"""把排除条目草稿当作已批、接在主干排除清单后面，写到一个临时文件，用主干的 load_exclusions 装一遍。只读主干。
用法：validate_excl.py <主干 identity_exclusions.json> <草稿> <临时文件>"""
import json
import sys
from pathlib import Path

from zucai.sources import apif_identity_guard as g

main = json.load(open(sys.argv[1], encoding="utf-8"))
rec = json.load(open(sys.argv[2], encoding="utf-8"))
rec.update(status="approved", approved_by="qw5563680", approved_utc="2026-12-25T00:00:00Z", approval_pr="https://github.com/qw5563680/FOOTBALL/pull/1")
main["exclusions"].append(rec)
tmp = Path(sys.argv[3])
tmp.write_text(json.dumps(main, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
g.EXCLUSIONS_PATH = tmp
ex = g.load_exclusions()
print("装得进去；一共", len(ex), "条；新的那条", ex["日天皇杯", "299"].match_ids)
print("apif:861751 两个队号 15215、299 查得到排除：", [e.team_id if hasattr(e, "team_id") else e for e in g.matching_exclusions(ex, "日天皇杯", ("15215", "299"), "apif:861751")][:1] != [])
print("apif:862888（第二轮，真德岛）不该被排除：", list(g.matching_exclusions(ex, "日天皇杯", ("299", "15215"), "apif:862888")) == [])
