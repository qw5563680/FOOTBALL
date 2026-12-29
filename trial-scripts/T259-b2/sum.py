"""把 effect.py 的结果合起来：三种喂法各和正式那一份（没名单）比。用法：sum.py <e1.jsonl> …"""
import collections, json, sys
import numpy as np
rows, weeks = [], []
for p in sys.argv[1:]:
    for l in open(p, encoding="utf-8"):
        r = json.loads(l); (rows if "id" in r else weeks).append(r)
BIG = {"英超", "西甲", "意甲", "德甲", "法甲"}
from zucai.predict.goal_pricing.same_level_form import competition_kind
print("周", len(weeks), "场", len(rows))
for w in weeks: print(w["week"], w["matches"], w["changed"], "带名单的训练行", w["with_roster"], "/", w["trained"], "强弱差平均", round(w["spread"], 4), {k: {a: round(b, 3) for a, b in v.items() if a.startswith("expected") or a.endswith("own_known") and a.startswith("lineup")} for k, v in w["personnel"].items()})
def show(name, part):
    if len(part) < 15: return
    out = f"{name:<10} {len(part):>5} 场"
    for mode in ("全", "只记号", "只强弱"):
        d = np.array([[r[mode][0] - r["official"][0], r[mode][1] - r["official"][1]] for r in part]); by = collections.defaultdict(list)
        for r, x in zip(part, d): by[r["week"]].append(x)
        s = np.array([np.sum(v, 0) for v in by.values()]); n = np.array([len(v) for v in by.values()]); m = d.mean(0)
        se = np.sqrt((((s - n[:, None] * m) ** 2).sum(0)) * len(by) / max(1, len(by) - 1)) / n.sum()
        out += f"  {mode} {m[0]:+.4f}±{se[0]:.4f}／{m[1]:+.4f}±{se[1]:.4f}"
    move = np.array([abs(r["全"][4] - r["official"][4]) * 100 for r in part]); goals = np.array([[sum(r["goals"]), r["official"][2] + r["official"][3], r["全"][2] + r["全"][3]] for r in part]).mean(0)
    print(out, f"  主胜动 平均 {move.mean():.2f} 最多 {move.max():.2f} 点；总进球 真 {goals[0]:.2f} 没名单 {goals[1]:.2f} 有名单 {goals[2]:.2f}")
kind = lambda r: competition_kind(r["league"])
show("全部", rows); show("联赛", [r for r in rows if kind(r) == "league"]); show("五大联赛", [r for r in rows if r["league"] in BIG]); show("联赛以外", [r for r in rows if kind(r) != "league"])
show("国内杯赛", [r for r in rows if kind(r) == "cup"]); show("欧战", [r for r in rows if kind(r) == "uefa"])
miss = lambda r: sum((r["missing"][s] or {}).get("missing_n") or 0 for s in ("home", "away"))
show("缺 0-5 人", [r for r in rows if miss(r) <= 5]); show("缺 6-10 人", [r for r in rows if 6 <= miss(r) <= 10]); show("缺 11 人起", [r for r in rows if miss(r) >= 11])
d = np.array([[x if x is not None else np.nan for x in (*r["delta"]["home"], *r["delta"]["away"])] for r in rows], float); print("强弱差（主攻、主守、客攻、客守）平均", np.round(np.nanmean(d, 0), 4), "标准差", np.round(np.nanstd(d, 0), 4), "没算出来的", np.isnan(d).sum(0))
