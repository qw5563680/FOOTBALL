# 页上有、轮次表里没有的 124 场：为什么没有轮次（两份原件写法不同，还是别的）
import json, glob, sqlite3, sys
from collections import Counter, defaultdict
arc, db = sys.argv[1:3]
con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
api = {r[0]: (r[1], r[2][:10], r[3]) for r in con.execute("select match_id,league,kickoff_utc,status from matches where source='apif'")}
have = {r[0] for r in con.execute("select match_id from match_rounds where provider='apif'")}
lab = defaultdict(set); pages = defaultdict(set)
for f in glob.glob(arc + "/state/catalogue/*/backfill/api-football/*/fixtures_*.json"):
    if f.endswith(".meta.json"): continue
    for row in json.load(open(f, encoding="utf-8"))["response"]:
        k = f"apif:{row['fixture']['id']}"
        if k in api and k not in have: lab[k].add(row["league"].get("round")); pages[k].add(f.split("/")[-1])
c = Counter((api[k][0], api[k][1][:4], len(pages[k]), tuple(sorted(map(str, v)))) for k, v in lab.items())
print(len(lab)); [print(k, n) for k, n in c.most_common(30)]
