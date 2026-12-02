import json, sys, sqlite3
from collections import Counter, defaultdict
sys.path.insert(0, "/tmp/claude-0/-home-user-FOOTBALL/74d8e85b-803c-5b48-9c14-b3fca2ca2435/scratchpad/wf4/error-map/scripts")
from lib import WORK, DB, History, parse, ll, boot_mean_ci, comp_type
H = History()
val = [json.loads(l) for l in open(WORK + "/t100x/extract/validation.jsonl")]
val = [r for r in val if not r["excluded"] and r["official"] and r["rating"]]
c = sqlite3.connect(f"file:{DB}?mode=ro&immutable=1", uri=True)
pref = {"B365": 0, "PS": 1, "Avg": 2}
co = {}
for mid, bk, h, d, a in c.execute("select match_id,bookmaker,h,d,a from closing_odds where bookmaker in ('B365','PS','Avg')"):
    if mid not in co or pref[bk] < co[mid][0]:
        co[mid] = (pref[bk], (h, d, a))
# jc odds: last had snapshot before kickoff
jc = {}
for mid, sel, price, snap in c.execute("select match_id, selection, price, snapshot_utc from odds where pool='had' and line=0 order by snapshot_utc"):
    jc.setdefault(mid, {}).setdefault(snap, {})[sel] = price
def market(mid):
    if mid in co:
        h, d, a = co[mid][1]
    elif mid in jc:
        m = H.match.get(mid)
        ko = m[4] if m else None
        snaps = [s for s in sorted(jc[mid]) if (ko is None or s < ko) and len(jc[mid][s]) == 3]
        if not snaps:
            return None
        q = jc[mid][snaps[-1]]
        ks = list(q)
        h, d, a = [q[k] for k in sorted(ks, key=lambda k: {"h": 0, "d": 1, "a": 2, "3": 0, "1": 1, "0": 2}.get(k, 9))]
    else:
        return None
    s = 1 / h + 1 / d + 1 / a
    return [1 / h / s, 1 / d / s, 1 / a / s]
print("jc selections sample", list(jc.values())[0] if jc else None)
rows = []
for r in val:
    mid = r["match_id"]
    m = H.match.get(mid)
    cp = m[5] if m else None
    k = market(mid) or (market(cp) if cp else None)
    ko = parse(r["kickoff_utc"])
    lg = r["league"]
    home, away = (m[2], m[3]) if m else (None, None)
    hist = min(H.count(home, ko, 365, league=lg), H.count(away, ko, 365, league=lg)) if m else None
    rows.append(dict(mid=mid, lg=lg, o=r["official"], e=r["rating"], k=k, y=r["actual"], hist=hist, ko=ko))
print("n", len(rows), "with market", sum(1 for x in rows if x["k"]))
def summ(name, rs):
    if not rs: return
    o = [ll(x["o"], x["y"]) for x in rs]; e = [ll(x["e"], x["y"]) for x in rs]
    d = [a - b for a, b in zip(o, e)]
    lo, hi = boot_mean_ci(d)
    line = f"{name}: n={len(rs)} official {sum(o)/len(o):.4f} elo {sum(e)/len(e):.4f} diff(off-elo) {sum(d)/len(d):+.4f} [{lo:+.4f},{hi:+.4f}]"
    km = [x for x in rs if x["k"]]
    if km:
        ok = [ll(x["o"], x["y"]) - ll(x["k"], x["y"]) for x in km]
        ek = [ll(x["e"], x["y"]) - ll(x["k"], x["y"]) for x in km]
        line += f" | with mkt n={len(km)} off-mkt {sum(ok)/len(ok):+.4f} elo-mkt {sum(ek)/len(ek):+.4f}"
    print(line)
summ("ALL", rows)
for ct in ("国内联赛", "洲际俱乐部", "国家队"):
    summ(ct, [x for x in rows if comp_type(x["lg"]) == ct])
dom = [x for x in rows if comp_type(x["lg"]) == "国内联赛"]
summ("dom hist<10", [x for x in dom if x["hist"] is not None and x["hist"] < 10])
summ("dom hist>=10", [x for x in dom if x["hist"] is not None and x["hist"] >= 10])
for lg in ("欧国联", "欧冠", "欧罗巴", "欧协联"):
    summ(lg, [x for x in rows if x["lg"] == lg])
# model-only calibration of favourite for national teams and cups
for grp in ("国家队", "洲际俱乐部", "国内联赛"):
    rs = [x for x in rows if comp_type(x["lg"]) == grp]
    for lo, hi in ((0, 0.45), (0.45, 0.6), (0.6, 0.75), (0.75, 1.01)):
        sel = [x for x in rs if lo <= max(x["o"]) < hi]
        if not sel: continue
        f = [max(range(3), key=lambda i: x["o"][i]) for x in sel]
        mp = sum(x["o"][i] for x, i in zip(sel, f)) / len(sel)
        act = sum(1 for x, i in zip(sel, f) if x["y"] == i) / len(sel)
        ep = sum(x["e"][i] for x, i in zip(sel, f)) / len(sel)
        print(grp, f"model fav [{lo},{hi}) n={len(sel)} model {mp:.3f} elo {ep:.3f} actual {act:.3f}")
    n = len(rs)
    print(grp, "mean p_draw model", round(sum(x["o"][1] for x in rs)/n, 3), "elo", round(sum(x["e"][1] for x in rs)/n, 3), "actual", round(sum(1 for x in rs if x["y"] == 1)/n, 3))
json.dump([{**x, "ko": x["ko"].isoformat()} for x in rows], open(WORK + "/t100_rows.json", "w"), ensure_ascii=False)
