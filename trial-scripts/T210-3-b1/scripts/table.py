"""T210-3 补正的行号表：挪了的（不重复）按文件、行排，带新位置头一行的字做锚。用法：table.py <仓库> <新提交> <map.json>"""
import json, sys, subprocess
repo, new, mp = sys.argv[1:4]
A = json.load(open(mp, encoding="utf-8")); cache = {}
def show(p):
    if p not in cache: cache[p] = subprocess.run(["git", "-C", repo, "show", f"{new}:{p}"], capture_output=True, text=True).stdout.split("\n")
    return cache[p]
rows = [r for r in A if r["status"] == "挪了" and not r.get("dup")]
rng = lambda a, b: f"{a}" if a == b else f"{a}–{b}"
print(len(rows), "处")
for r in sorted(rows, key=lambda r: (int(r["tl"]), r["file"], int(r["a"]))):
    a, b = r["to"]; anchor = show(r["file"])[a - 1].strip()
    print(f"| 第 {r['tl']} 行 | `{r['file'].replace('src/zucai/', '')}` | {rng(r['a'], r['b'])} | {rng(a, b)} | `{anchor[:58]}` |")
