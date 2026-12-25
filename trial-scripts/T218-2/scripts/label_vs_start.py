# 赛季的「年份标签」和它真正开始的年份差几年（只读代码里那张表，不联网）。
# 用法：label_vs_start.py <程序根>
import json
import sys
from collections import Counter
from pathlib import Path

root = Path(sys.argv[1])
sys.path.insert(0, str(root / "src"))
from zucai.league_registry import provider_entries  # noqa: E402

names = {str(code): entry["config"]["league"] for code, entry in provider_entries("apif").items()}
table = json.loads((root / "data/api_football/season_coverage.json").read_text(encoding="utf-8"))
gap = Counter()
rows = []
for code, seasons in table["season_windows"].items():
    for label, (start, end) in seasons.items():
        diff = int(label) - int(start[:4])
        gap[diff] += 1
        if diff != 0:
            rows.append((names.get(str(code), code), label, start, end, diff))
print("登记的赛事", len(table["season_windows"]), "项；标签年份 − 开始年份 → 几季：", dict(sorted(gap.items())))
print("不相等的：", len(rows), "季，", len({r[0] for r in rows}), "项赛事")
by = {}
for name, label, start, end, diff in sorted(rows, key=lambda r: (r[0], r[1])):
    by.setdefault(name, []).append(f"{label}（{start}→{end}，差 {diff}）")
for name, items in by.items():
    print("  ", name, "：", "；".join(items))
