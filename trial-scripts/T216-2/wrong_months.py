"""照日子猜错季的，按赛事和年月数。用法：wrong_months.py <仓库> <数据提交>"""
import collections, json, subprocess, sys
import pandas as pd
from zucai.predict.goal_pricing import known_schedule as ks
repo, sha = sys.argv[1:3]
def lines(n): return map(json.loads, subprocess.run(["git", "-C", repo, "cat-file", "blob", f"{sha}:state/{n}.jsonl"], check=True, capture_output=True, text=True).stdout.splitlines())
M = {r[0]: r for r in lines("matches")}; kinds, names = ks._verified_competitions(); C = collections.defaultdict(collections.Counter)
for r in lines("match_rounds"):
    m = M.get(r[0])
    if not m or r[8] is None or kinds.get(names.get(m[2], m[2]), kinds.get(m[2])) not in ("cup", "uefa"): continue
    day = pd.Timestamp(m[5]); name = names.get(m[2], m[2]); guess = day.year - (name not in ks._CALENDAR_CUPS and day.month < 7)
    if guess != int(r[8]): C[m[2]][m[5][:7]] += 1
for k, c in sorted(C.items(), key=lambda x: -sum(x[1].values())): print(k, sum(c.values()), dict(sorted(c.items())))
