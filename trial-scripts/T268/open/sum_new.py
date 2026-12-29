"""新模型在老周次上那张表，写成单子里的一段。用法：mk_new.py <n*.jsonl…>（同一周只能出现一次）"""
import json, sys, warnings
import numpy as np
allrows = [r for p in sys.argv[1:] for r in map(json.loads, open(p, encoding="utf-8"))]
rows = [r for r in allrows if "id" in r]; weeks = [r["week"] for r in allrows if "week" in r and "id" not in r]
assert len(weeks) == len(set(weeks)) and len(rows) == len({r["id"] for r in rows}), (weeks, len(rows))
BIG = {"英超", "西甲", "意甲", "德甲", "法甲"}; rng = np.random.default_rng(0)
f = lambda v: f"{v:+.4f}".replace("-", "−").replace("+0.0000", "0.0000").replace("−0.0000", "0.0000")
def cell(part, key, base, j, ci=False):
    d = np.array([r["m"][key][j] - r["m"][base][j] for r in part])
    if not ci: return f(d.mean())
    w = np.array([(np.datetime64(r["at"][:10], "D").astype(int) + 3) // 7 for r in part]); u, inv = np.unique(w, return_inverse=True)
    draw = rng.integers(0, len(u), (4000, len(u))); cnt = np.bincount(inv).astype(float); s = np.bincount(inv, weights=d); boot = s[draw].sum(1) / cnt[draw].sum(1)
    return f"{f(d.mean())} [{f(np.quantile(boot, .025))}, {f(np.quantile(boot, .975))}]"
parts = [("全部", rows), ("联赛", [r for r in rows if r["kind"] == "league"]), ("其中五大联赛", [r for r in rows if r["league"] in BIG]), ("国内杯赛", [r for r in rows if r["kind"] == "cup"]), ("三个欧战", [r for r in rows if r["kind"] == "uefa"])]
print("周次", len(weeks), sorted(weeks)); print("场", len(rows), {k: len(v) for k, v in parts}, "别的", len(rows) - sum(len(v) for k, v in parts if k in ("联赛", "国内杯赛", "三个欧战")))
print("| 哪些比赛 | 场 | 候选 b | 候选 b，近况、动力、对手修正全开 |\n| --- | ---: | --- | --- |")
for t, p in parts:
    if len(p) < 50: continue
    print(f"| {t} | {len(p):,} | " + " | ".join(f"{cell(p, f'{c}|0.1/不', f'{c}|现/不', 0)}／{cell(p, f'{c}|0.1/不', f'{c}|现/不', 1, True)}／{cell(p, f'{c}|0.1/不', f'{c}|现/不', 2)}" for c in ("b", "b全")) + " |")
one = lambda way, base, t, c="b": f"{cell(dict(parts)[t], f'{c}|{way}', f'{c}|{base}', 0)}／{cell(dict(parts)[t], f'{c}|{way}', f'{c}|{base}', 1, True)}"
for title, way, base in (("0.07 比 0.1", "0.07/不", "0.1/不"), ("拆 比 不拆（都收 0.1）", "0.1/拆", "0.1/不"), ("拆 比 不拆（都不收）", "现/拆", "现/不")):
    print(title, "｜", "；".join(f"{t} b {one(way, base, t)}，b全 {one(way, base, t, 'b全')}" for t in ("全部", "联赛", "其中五大联赛", "国内杯赛")))
move = np.array([abs(sum(r["m"]["b|0.1/不"][3:5]) - sum(r["m"]["b|现/不"][3:5])) for r in rows])
print("每场猜的总进球动多少：平均", round(float(move.mean()), 3), "九成在", round(float(np.quantile(move, .9)), 3), "最多", round(float(move.max()), 2))
by = {}
for r in rows: by.setdefault((np.datetime64(r["at"][:10], "D").astype(int) + 3) // 7, []).append(r["m"]["b|0.1/不"][1] - r["m"]["b|现/不"][1])
assert len(by) == len(weeks), (len(by), len(weeks))
print("按周变准的", sum(np.mean(v) < 0 for v in by.values()), "/", len(by), {str(np.datetime64(int(k) * 7 - 3, "D")): round(float(np.mean(v)), 4) for k, v in sorted(by.items())})
