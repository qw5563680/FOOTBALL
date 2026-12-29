"""对着「一样都不加」和「全加」两种底，逐项比。用法：cmp_folds.py <fold.jsonl>…"""
import json, math, sys
from collections import defaultdict
rows = [json.loads(l) for f in sys.argv[1:] for l in open(f, encoding="utf-8")]
shapes = list(dict.fromkeys(r["shape"] for r in rows)); variants = sorted({r["variant"] for r in rows})
weeks = sorted({r["week"] for r in rows})
print("周", weeks, "样子", shapes)
def total(v, s): return {r["week"]: r for r in rows if r["variant"] == v and r["shape"] == s}
for v in variants:
    print("==", v)
    base = {s: total(v, s) for s in shapes}
    n = sum(r["n"] for r in base["none"].values())
    print("场数", n)
    for s in shapes:
        print(f"  {s:10s} 每场胜平负 {sum(r['had'] for r in base[s].values())/n:.5f} 每场进球 {sum(r['goals'] for r in base[s].values())/n:.5f}")
    for a, b in [("all", "none")] + [(s, "all") for s in shapes if s.startswith("-")]:
        if a not in base or b not in base: continue
        for key in ("had", "goals"):
            d = [(base[a][w][key] - base[b][w][key]) / base[a][w]["n"] for w in weeks if w in base[a] and w in base[b]]
            t = sum((base[a][w][key] - base[b][w][key]) for w in weeks if w in base[a]) / n
            up = sum(x < 0 for x in d)
            print(f"  {a} 减 {b} {key}: 每场 {t:+.5f}；{up}/{len(d)} 周变小；逐周 " + " ".join(f"{x:+.4f}" for x in d))
