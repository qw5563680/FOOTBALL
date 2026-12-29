"""读不出先后的轮次写法出现在哪几届。用法：lab3.py <仓库> <数据提交>"""
import collections, json, subprocess, sys
from zucai.predict.goal_pricing import known_schedule as ks
repo, sha = sys.argv[1:3]
def lines(n):
    p = subprocess.Popen(["git", "-C", repo, "cat-file", "blob", f"{sha}:state/{n}.jsonl"], stdout=subprocess.PIPE, text=True, encoding="utf-8")
    for x in p.stdout: yield json.loads(x)
M = {r[0]: r for r in lines("matches")}; kinds, names = ks._verified_competitions()
C = collections.Counter()
for r in lines("match_rounds"):
    m = M.get(r[0])
    if not m or r[1] != "apif" or kinds.get(m[2]) not in ("cup", "uefa"): continue
    if ks._round_order(r[3]) is None: C[m[2], r[8], r[3].rsplit(" - ", 1)[0]] += 1
for k, n in sorted(C.items(), key=str): print(k, n)
