"""拿存下来的每日赛程页认球队：接口编号 ↔ 库里的球队。
规矩：同一联赛、开球时刻一模一样、同一边；一支队的每一场都要落在同一支库里的队上（交集只剩一支），两边互相唯一。
用法：python3 -I prove.py <three.jsonl> <feeds.db>"""
import json, sqlite3, sys, datetime as D
from collections import defaultdict, Counter
LG = {40: "英冠", 62: "法乙", 71: "巴甲"}
fx = {}
for line in open(sys.argv[1], encoding="utf-8"):
    r = json.loads(line)
    if r["id"] not in fx or fx[r["id"]]["cap"] < r["cap"]: fx[r["id"]] = r
print("页里的比赛", Counter((LG[r["lg"]], r["season"]) for r in fx.values()), "状态", Counter(r["st"] for r in fx.values()))
db = sqlite3.connect(f"file:{sys.argv[2]}?mode=ro&immutable=1", uri=True)
names = dict(db.execute("select id,name from teams"))
at = defaultdict(set); rows = defaultdict(list)
for mid, src, lg, h, a, k in db.execute("select match_id,source,league,home_team_id,away_team_id,kickoff_utc from matches where league in ('英冠','法乙','巴甲') and status!='cancelled' and kickoff_utc>='2026-10-25'"):
    t = int(D.datetime.fromisoformat(k.replace("Z", "+00:00")).timestamp()); at[lg, t].add((h, a)); rows[lg, t].append((mid, src, h, a))
cand = {}; seen = Counter(); label = {}
for r in fx.values():
    lg = LG[r["lg"]]; pairs = at.get((lg, r["when"]), set())
    for i, (pid, nm) in enumerate((r["h"], r["a"])):
        label[lg, pid] = nm
        if not pairs: continue
        s = {p[i] for p in pairs}; seen[lg, pid] += 1
        cand[lg, pid] = cand[lg, pid] & s if (lg, pid) in cand else s
back = defaultdict(set)
for k, s in cand.items():
    if len(s) == 1: back[k[0], next(iter(s))].add(k[1])
for lg in LG.values():
    ps = sorted(p for l, p in label if l == lg); ok = [(p, names[next(iter(cand[lg, p]))], seen[lg, p]) for p in ps if (lg, p) in cand and len(cand[lg, p]) == 1 and len(back[lg, next(iter(cand[lg, p]))]) == 1]
    print(f"\n{lg}：页里 {len(ps)} 支，认准 {len(ok)} 支"); print("  ", "、".join(f"{label[lg, p]}({p})={n}[{c}场]" for p, n, c in ok))
    for p in ps:
        if p not in {x[0] for x in ok}: print("   没认准", p, label[lg, p], [names[t] for t in cand.get((lg, p), [])][:6], seen[lg, p])
miss = [r for r in fx.values() if not at.get((LG[r["lg"]], r["when"]))]
print("\n库里同一时刻没有比赛的：", len(miss), Counter((LG[r["lg"]], r["st"]) for r in miss)); print([(LG[r["lg"]], D.datetime.fromtimestamp(r["when"], D.timezone.utc).isoformat()[:16], r["h"][1], r["a"][1], r["st"]) for r in sorted(miss, key=lambda r: r["when"])][:14])
