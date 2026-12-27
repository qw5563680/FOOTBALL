# 只读：把粗筛的 50 场列成表（日期、赛事、主客队名、比分），队名取库里的名字；临时身份取别名里不带冒号的第一个。
import json, sqlite3, sys
rows = json.load(open(sys.argv[1], encoding="utf-8")); c = sqlite3.connect("file:%s?mode=ro&immutable=1" % sys.argv[2], uri=True)
T = {}
for i, name, al in c.execute("select id, name, aliases from teams"):
    try: a = [x for x in json.loads(al or "[]") if ":" not in x]
    except Exception: a = []
    T[i] = (name, a)
M = {m: (h, a) for m, h, a in c.execute("select match_id, home_team_id, away_team_id from matches")}
def nm(tid):
    n, a = T.get(tid, ("?", []))
    return (a[0] if n.startswith("apif:team:") and a else n) + ("" if not n.startswith("apif:team:") else "〔%s〕" % n.split(":")[-1])
out = []
for r in sorted(rows, key=lambda r: r["kickoff"]):
    h, a = M[r["match_id"]]
    out.append(dict(match_id=r["match_id"], date=r["kickoff"][:10], league=r["league"], home=nm(h), away=nm(a), score="%d:%d" % tuple(r["score"])))
json.dump(out, open(sys.argv[3], "w", encoding="utf-8"), ensure_ascii=False, indent=0)
for o in out: print(o["date"], o["league"], o["home"], o["score"], o["away"], o["match_id"], sep=" | ")
print("ok", len(out))
