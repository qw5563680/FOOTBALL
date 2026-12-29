"""几趟量的逐场并起来，各种做法和基准比。用法：sum8.py <基准> <做法,做法…> <文件…>"""
import collections, datetime as dt, json, math, sys
import numpy as np
BASE, KEYS = sys.argv[1], sys.argv[2].split(","); box = {}; H = collections.defaultdict(dict); seen = 0.0
for path in sys.argv[3:]:
    for l in open(path, encoding="utf-8"):
        r = json.loads(l)
        if "month" in r: H[r["month"]].update(r["home"]); continue
        old = box.setdefault(r["id"], dict(r, p={}, s={}))
        for k in r["p"]:
            if k in old["p"]: seen = max(seen, *(abs(x - y) for x, y in zip(r["p"][k], old["p"][k])))
            old["p"][k], old["s"][k] = r["p"][k], r["s"][k]
rows = [r for r in box.values()]; assert all(k in r["p"] for r in rows for k in (BASE, *KEYS)); print("场", len(rows), "几趟里同名的做法最多差", seen)
def week(r): d = dt.datetime.fromisoformat(r["at"]).date(); return d - dt.timedelta(days=d.weekday())
def loss(r, k): return -math.log(max(1e-15, r["p"][k]["hda".index(r["real"])]))
def show(name, part):
    if len(part) < 20: return
    weeks = sorted({week(r) for r in part}); at = {w: i for i, w in enumerate(weeks)}; idx = np.array([at[week(r)] for r in part]); draws = np.random.default_rng(3301).integers(0, len(weeks), size=(2000, len(weeks))); cnt = np.bincount(idx, minlength=len(weeks))
    a = {k: np.array([loss(r, k) for r in part]) for k in (BASE, *KEYS)}; s = {k: np.array([r["s"][k] for r in part]) for k in (BASE, *KEYS)}
    print(f"【{name}】{len(part)} 场，真的主胜 {sum(r['real'] == 'h' for r in part) / len(part) * 100:.1f}；{BASE} 主胜 {np.mean([r['p'][BASE][0] for r in part]) * 100:.1f} 胜平负 {a[BASE].mean():.4f} 比分 {s[BASE].mean():.4f}")
    for k in KEYS:
        out = f"  {k:<4} 主胜 {np.mean([r['p'][k][0] for r in part]) * 100:5.1f}"
        for v in (a, s):
            d = np.bincount(idx, weights=v[k] - v[BASE], minlength=len(weeks)); b = d[draws].sum(1) / np.maximum(cnt[draws].sum(1), 1)
            out += f"  {(v[k] - v[BASE]).mean():+.4f} [{np.quantile(b, .025):+.4f}, {np.quantile(b, .975):+.4f}]"
        print(out)
show("全部", rows); show("国内杯赛一共", [r for r in rows if r["group"].startswith("杯")]); show("女东亚锦以外", [r for r in rows if r["league"] != "女东亚锦"]); show("杯赛里两队都有国内联赛记录的", [r for r in rows if r["group"] in ("杯·同联赛", "杯·不同联赛")]); show("杯赛里有一队或两队没有的", [r for r in rows if r["group"].startswith("杯·有")])
G = collections.defaultdict(list)
for r in rows: G[r["group"]].append(r)
for g in ("杯·同联赛", "杯·不同联赛", "杯·有一队没联赛（主队没有）", "杯·有一队没联赛（客队没有）", "杯·有一队没联赛（都没有）", "league", "uefa", "national", "other"): show(g, G[g])
show("五大联赛", [r for r in rows if r["league"] in {"英超", "西甲", "意甲", "德甲", "法甲"}]); show("欧冠", [r for r in rows if r["league"] == "欧冠"])
m = max(H); print("截点", m, "主场倍数")
for l in ("德国杯", "西国王杯", "意大利杯", "法国杯", "日天皇杯", "挪威杯", "英足总杯", "德甲", "西甲", "英超"): print(" ", l, *(f"{k} {H[m][k][l]:.2f}" for k in (BASE, *KEYS) if l in H[m].get(k, {})))
