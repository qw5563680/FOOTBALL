"""三个联赛：从存下来的每日赛程页认接口编号，再和现有对照表、比分比。只读。
用法：python3 -I agree.py <three.jsonl> <matches.jsonl> <teams.jsonl> <results.jsonl> <api_football.json>
规矩：开球时刻一模一样、同一边；一支接口球队的每一场都落在同一支库里的队上，两边互相唯一。"""
import json, sys, datetime as D
from collections import defaultdict, Counter
LG = {40: "英冠", 62: "法乙", 71: "巴甲"}
pages, mf, tf, rf, af = sys.argv[1:6]
fx = {}
for line in open(pages, encoding="utf-8"):
    r = json.loads(line)
    if r["id"] not in fx or fx[r["id"]]["cap"] < r["cap"]: fx[r["id"]] = r
names = {}; tokens = defaultdict(set)
for line in open(tf, encoding="utf-8"):
    i, n, a = json.loads(line); names[i] = n
    for t in json.loads(a):
        if t.startswith("apif:"): tokens[i].add(t)
at = defaultdict(list); score = {}
for line in open(mf, encoding="utf-8"):
    m = json.loads(line)
    if m[2] in LG.values() and m[7] != "cancelled" and m[5] >= "2026-10-25":
        at[m[2], int(D.datetime.fromisoformat(m[5].replace("Z", "+00:00")).timestamp())].append(m)
for line in open(rf, encoding="utf-8"):
    r = json.loads(line); score[r[0]] = (r[1], r[2])
cand, seen, label, back = {}, Counter(), {}, defaultdict(set)
for r in fx.values():
    lg = LG[r["lg"]]; rows = at.get((lg, r["when"]), [])
    for i, (pid, nm) in enumerate((r["h"], r["a"])):
        label[lg, pid] = nm
        if rows:
            s = {m[3 + i] for m in rows}; seen[lg, pid] += 1
            cand[lg, pid] = cand[lg, pid] & s if (lg, pid) in cand else s
for k, s in cand.items():
    if len(s) == 1: back[k[0], next(iter(s))].add(k[1])
proved = {k: next(iter(s)) for k, s in cand.items() if len(s) == 1 and len(back[k[0], next(iter(s))]) == 1}
print("接口球队", Counter(l for l, _ in label), "认准", Counter(l for l, _ in proved))
al = json.load(open(af, encoding="utf-8")); byname = defaultdict(set); byid = defaultdict(set)
for lg, es in al.items():
    if not isinstance(es, dict): continue
    for pid, e in es.items():
        if isinstance(e, dict) and e.get("canonical"):
            byname[e["canonical"]].add((int(pid), lg, e["status"], tuple(e.get("binding_scope", {}).get("leagues", ())))); byid[int(pid)].add(e["canonical"])
kind = Counter(); bad = []
for (lg, pid), t in sorted(proved.items()):
    n = names[t]; old = byname.get(n, set()); ids = {o[0] for o in old}; other = byid.get(pid, set()) - {n}
    if other: bad.append((lg, pid, label[lg, pid], n, "这个编号在表里写着", other))
    if ids and ids != {pid}: bad.append((lg, pid, label[lg, pid], n, "表里同名的编号是", ids))
    open_ = any(not o[3] and o[2] in ("approved", "auto_verified") for o in old)
    kind[lg, "现在就能用" if open_ else "有编号，只许别的赛事用" if ids else "没有编号"] += 1
print("对照表", dict(kind)); print("对不上的", bad)
ok = Counter(); diff = []; nolink = []
for r in fx.values():
    lg = LG[r["lg"]]; h, a = proved.get((lg, r["h"][0])), proved.get((lg, r["a"][0]))
    rows = [m for m in at.get((lg, r["when"]), []) if (m[3], m[4]) == (h, a)]
    if not rows: nolink.append((lg, r["id"], r["st"], r["h"][1], r["a"][1])); continue
    ok[lg, "对上库里的行", len(rows)] += 1
    if r["st"] in ("FT",):
        s = {score.get(m[0]) for m in rows} - {None}
        if not s: ok[lg, "库里还没比分"] += 1
        elif s != {(r["ft"]["home"], r["ft"]["away"])}: diff.append((lg, r["id"], r["h"][1], r["a"][1], r["ft"], s))
        else: ok[lg, "比分一样"] += 1
print("比赛", dict(ok)); print("比分不一样", diff); print("没对上", nolink[:12], len(nolink))
json.dump({f"{l}:{p}": [label[l, p], names[t], seen[l, p]] for (l, p), t in proved.items()}, open(sys.argv[6], "w", encoding="utf-8"), ensure_ascii=False, indent=0) if len(sys.argv) > 6 else None
