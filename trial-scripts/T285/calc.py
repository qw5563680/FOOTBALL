"""每月复盘要的数。用法：calc.py <放数据的文件夹> <出口.json>。挑场次和每月战绩表同一套（竞彩、开球前最后一版正式预测）。"""
import json, sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
D, OUT = sys.argv[1], sys.argv[2]
T = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")); BJ = timezone(timedelta(hours=8)); O = ("h", "d", "a")
rows = json.load(open(D + "/rows.json", encoding="utf-8")); mk = {}
for l in open(D + "/markets.jsonl", encoding="utf-8"): r = json.loads(l); mk[r["record_id"]] = r
names = {}
for r in rows:
    p = D + "/fc/" + r["forecast_path"].replace("/", "_"); names.setdefault(p, None)
for p in names: names[p] = {x["match_id"]: x for x in json.load(open(p, encoding="utf-8"))["predictions"]}
want = {r["match_id"]: r for r in rows}; price = defaultdict(dict)
for m in ("2026-11", "2026-12"):
    for l in open(f"{D}/odds-{m}.jsonl", encoding="utf-8"):
        _, mid, pool, line, sel, p, at = json.loads(l)
        if mid in want and pool in ("crs", "ttg", "hafu") and p:
            at = T(at)
            if at <= T(want[mid]["generated_utc"]):
                old = price[mid].setdefault(pool, {}).get(sel)
                if old is None or at >= old[1]: price[mid][pool][sel] = (p, at)
def low(mid, pool):
    q = price.get(mid, {}).get(pool)
    if not q: return None
    last = max(a for _, a in q.values()); q = {k: p for k, (p, a) in q.items() if a == last}
    return q
games = []
for r in rows:
    f = names[D + "/fc/" + r["forecast_path"].replace("/", "_")][r["match_id"]]; m = mk.get(r["record_id"], {}); k = T(r["kickoff_utc"]).astimezone(BJ)
    P = r["model_probabilities"]; c = max(O, key=P.__getitem__); Q = (r.get("market") or {}).get("probabilities"); fav = max(O, key=Q.__getitem__) if Q else None
    g = dict(id=r["match_id"], month=k.strftime("%Y-%m"), kick=k.strftime("%m-%d %H:%M"), league=r["league"], home=f["home"], away=f["away"], hg=r["home_goals"], ag=r["away_goals"], actual=r["actual"], pick=c, p=P[c], P=P, hit=c == r["actual"], fav=fav, fp=Q[fav] if Q else None, qp=Q[c] if Q else None, fhit=fav == r["actual"] if Q else None, model=r["model_name"])
    s, t = m.get("score"), m.get("total_goals"); hf = m.get("half_full_time"); hf = hf if hf and hf.get("model_hit") is not None else None
    g.update(score=s["model_hit"] if s else None, five=bool(s.get("top_five_hit")) if s else None, goals=t["model_hit"] if t else None, hf=hf["model_hit"] if hf else None, blind={"hit": r["actual"] == "h", "score": s and s["baseline_hit"], "goals": t and t["baseline_hit"], "hf": hf and hf["baseline_hit"]})
    pr = ((r.get("half_full_time") or {}).get("probabilities")) or ((f.get("half_full_time") or {}).get("probabilities"))
    if hf and pr:
        half = {x: sum(v for a, v in pr.items() if a[0] == x) for x in O}; g["half"] = max(O, key=half.__getitem__) == hf["actual"][0]; g["half_pick"] = max(O, key=half.__getitem__); g["half_actual"] = hf["actual"][0]
        full = {x: sum(v for a, v in pr.items() if a[1] == x) for x in O}; assert max(abs(full[x] - P[x]) for x in O) < .02, (g["id"], full, P)
    else: g["half"] = None
    q = low(g["id"], "crs")
    if q and s:
        real = f'{g["hg"]}:{g["ag"]}'; real = real if real in q else "5+" if g["hg"] > g["ag"] else "away_other" if g["hg"] < g["ag"] else "draw_other"; g["o_score"] = min(q, key=q.__getitem__) == real
    q = low(g["id"], "ttg")
    if q and t: n = g["hg"] + g["ag"]; g["o_goals"] = min(q, key=q.__getitem__) == ("7+" if n >= 7 else str(n))
    q = low(g["id"], "hafu")
    if q and hf:
        g["o_hf"] = min(q, key=q.__getitem__) == hf["actual"]; h = {x: sum(1 / p for a, p in q.items() if a[0] == x) for x in O}; g["o_half"] = max(O, key=h.__getitem__) == hf["actual"][0]
    games.append(g)
json.dump(games, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)
def rate(gs, key):
    v = [g[key] for g in gs if g.get(key) is not None]; return f"{sum(v)}/{len(v)}={100 * sum(v) / len(v):.1f}" if v else "—"
for mon in ("2026-11", "2026-12"):
    gs = [g for g in games if g["month"] == mon]; print("====", mon, len(gs))
    for name, key, o in (("胜平负", "hit", "fhit"), ("上半场", "half", "o_half"), ("半全场", "hf", "o_hf"), ("比分", "score", "o_score"), ("前五比分", "five", None), ("总进球", "goals", "o_goals")):
        both = [g for g in gs if o and g.get(key) is not None and g.get(o) is not None]; b = {"hit": "hit", "score": "score", "goals": "goals", "hf": "hf"}.get(key); bl = [g["blind"][b] for g in gs if b and g.get(key) is not None and g["blind"][b] is not None]
        print(name, rate(gs, key), "| 同场：我们", rate(both, key), "赔率", rate(both, o) if o else "", "| 闭眼", f"{sum(bl)}/{len(bl)}" if bl else "")
    hot = [g for g in gs if g["fp"] and g["fp"] > .5]; cold = [g for g in hot if not g["fhit"]]; lost = [g for g in cold if g["actual"] != "d"]
    against = [g for g in hot if g["pick"] != g["fav"]]
    print("一边倒", len(hot), "爆冷", len(cold), f"{100 * len(cold) / len(hot):.1f}%", "其中输球", len(lost), "赔率自己算该冷", round(sum(1 - g["fp"] for g in hot), 1), "我们猜中的冷门", sum(g["hit"] for g in cold), "我们没选热门的场", len(against), "其中真冷", sum(not g["fhit"] for g in against), "对", sum(g["hit"] for g in against))
    print("打平", sum(g["actual"] == "d" for g in gs), "报平", sum(g["pick"] == "d" for g in gs), "报平对", sum(g["pick"] == "d" and g["hit"] for g in gs), "错的里平局", sum(not g["hit"] and g["actual"] == "d" for g in gs), "方向反了", sum(not g["hit"] and g["actual"] != "d" and g["pick"] != "d" for g in gs))
    for a, b in ((.6, 2), (.5, .6), (.4, .5), (0, .4)): x = [g for g in gs if a <= g["p"] < b]; print("把握", a, len(x), "该中", round(sum(g["p"] for g in x), 1), "真中", sum(g["hit"] for g in x))
    dis = [g for g in gs if g["fav"] and g["fav"] != g["pick"]]; print("不一样", len(dis), "我们", sum(g["hit"] for g in dis), "赔率", sum(g["fhit"] for g in dis))
    print("报主胜", sum(g["pick"] == "h" for g in gs), "真主胜", sum(g["actual"] == "h" for g in gs), "报客胜", sum(g["pick"] == "a" for g in gs), "真客胜", sum(g["actual"] == "a" for g in gs))
    by = defaultdict(list)
    for g in gs: by[g["league"]].append(g)
    for lg, x in sorted(by.items(), key=lambda t: -len(t[1])):
        h = [g for g in x if g["fp"] and g["fp"] > .5]
        print(lg, len(x), "|", *(rate(x, k) for k in ("hit", "half", "hf", "score", "goals", "fhit")), "| 一边倒", len(h), "冷", sum(not g["fhit"] for g in h), "| 平", sum(g["actual"] == "d" for g in x))
