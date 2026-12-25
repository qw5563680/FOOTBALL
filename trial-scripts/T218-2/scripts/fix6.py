# 第六批改正（每处必须正好出现一次）。用法：fix6.py <单子>
import sys
from pathlib import Path

p = Path(sys.argv[1])
t = p.read_text(encoding="utf-8")
pairs = [
    ("   - **读回来先过现成的检查**（`cloud_catalogue.py` 里解析目录、检查指针的那一套）。过不了，算这一次没读成。",
     "   - **读回来先过现成的解析和检查**（`cloud_catalogue.parse_apif_catalogue`，手动探测用的就是它）。过不了，算这一次没读成。存的时候也用手动探测那一套（`cloud_catalogue._archive_response`），不另写。"),
    ("这 3 项现在每天各问 1 次，请求数不变。",
     "这 3 项现在本来就在每天问的 14 项里，加进名单以后今天的计划一项不多、一项不少（Claude 试过）。"),
]
for old, new in pairs:
    n = t.count(old)
    assert n == 1, (n, old[:40])
    t = t.replace(old, new)
p.write_text(t, encoding="utf-8")
print("ok", len(pairs))
