# 把赛季记在轮次表里够不够：没有轮次的接口比赛，有几场页上有赛季、旧规矩又认不出
# t218_rounds.py <arc> <db> <seasons.json> <before.pkl>
import glob, json, pickle, sqlite3, sys
from collections import Counter
arc, db, sj, bp = sys.argv[1:5]
page = json.load(open(sj)); old = pickle.load(open(bp, "rb"))[0]
con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
have = {r[0]: r for r in con.execute("select match_id, provider_match_id, round_label, via, origin_sha256 from match_rounds where provider='apif'")}
api = {m: (l, s) for m, l, s in con.execute("select match_id, league, status from matches where source='apif'")}
label = {}
for p in glob.glob(f"{arc}/state/catalogue/*/backfill/api-football/*/fixtures_*.json"):
    if p.endswith(".meta.json"): continue
    for g in json.load(open(p, encoding="utf-8"))["response"]: label[f"apif:{g['fixture']['id']}"] = g["league"].get("round")
c = Counter(); lg = Counter()
for m, (l, s) in api.items():
    k = ("有轮次" if m in have else "没轮次", "页上有" if m in page else "页上没有", "旧规矩认得" if old.get(m, (0, 0, 0, None))[3] else "旧规矩认不出")
    c[k] += 1
    if m not in have: lg[(l, "页上有" if m in page else "页上没有", "页上写了轮次" if label.get(m) else "页上没写轮次", k[2])] += 1
for k, v in c.most_common(): print(v, k)
for k, v in lg.most_common(): print("  ", v, k)
other = [r for m, r in have.items() if m not in api]
print("轮次表里不是接口那一行的（竞彩等）", len(other), Counter(r[0].split(":")[0] for r in other))
