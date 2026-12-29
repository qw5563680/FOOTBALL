"""open1.py 的结果：每一档减「现在」的对数损失（胜平负／31 档比分／总进球 8 档），按整周抽样估误差；再看总进球、两队差的斜率。用法：sum.py <jsonl> … [底=现在]"""
import collections, json, sys
import numpy as np
base = next((a.split("=")[1] for a in sys.argv[1:] if a.startswith("底=")), "现在")
drop = {x for a in sys.argv[1:] if a.startswith("去掉=") for x in a.split("=")[1].split(",")}
rows = [r for p in sys.argv[1:] if not p.startswith(("底=", "去掉=")) for r in map(json.loads, open(p, encoding="utf-8")) if "id" in r and r["league"] not in drop]
BIG = {"英超", "西甲", "意甲", "德甲", "法甲"}; rng = np.random.default_rng(0); keys = list(rows[0]["m"])
def week(r): return np.datetime64(r["at"][:10], "D").astype(int) // 7
def show(title, part):
    if len(part) < 60: return
    M = {k: np.array([r["m"][k] for r in part]) for k in keys}; g = np.array([r["goals"] for r in part], float); w = np.array([week(r) for r in part]); u, inv = np.unique(w, return_inverse=True)
    draw = rng.integers(0, len(u), (1000, len(u))); cnt = np.bincount(inv).astype(float)
    print(f"—— {title} {len(part)} 场，{base}：" + "／".join(f"{x:.4f}" for x in M[base][:, :3].mean(0)) + f"　真 {g.sum(1).mean():.3f}")
    for k in keys:
        d = M[k][:, :3] - M[base][:, :3]; cells = []
        for j in range(3):
            s = np.bincount(inv, weights=d[:, j]); boot = s[draw].sum(1) / cnt[draw].sum(1); cells.append(f"{d[:, j].mean():+.4f} [{np.quantile(boot, .025):+.4f},{np.quantile(boot, .975):+.4f}]")
        T, D = M[k][:, 3] + M[k][:, 4], M[k][:, 3] - M[k][:, 4]; slope = lambda x, y: np.cov(x, y)[0, 1] / x.var(ddof=1)
        print(f"  {k:<4} 胜平负 {cells[0]} 比分 {cells[1]} 总进球 {cells[2]} ｜猜总数 {T.mean():.3f} 散 {T.std():.2f} 斜率 {slope(T, g.sum(1)):.2f}；差 散 {D.std():.2f} 斜率 {slope(D, g[:, 0] - g[:, 1]):.2f}")
show("全部", rows); K = {"league": "联赛", "cup": "国内杯赛", "uefa": "欧战", "national": "国家队", "other": "别的"}
for k, t in K.items(): show(t, [r for r in rows if r["kind"] == k])
show("五大", [r for r in rows if r["league"] in BIG])
if len({r["at"][:7] for r in rows}) > 3:
    print("逐月（全部，比分）")
    for m in sorted({r["at"][:7] for r in rows}):
        part = [r for r in rows if r["at"][:7] == m]; print("  ", m, len(part), " ".join(f"{k} {np.mean([r['m'][k][1] - r['m'][base][1] for r in part]):+.4f}" for k in keys if k != base))
