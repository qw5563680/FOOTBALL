import sys, numpy as np, itertools, json
sys.path.insert(0, sys.argv[1])
from lib import *

def upset_tickets(probs, budget, tau, max_tickets=8, min_lines=1, both=True):
    """One ticket per favourite: that favourite does NOT win (draw+loss, or only the likelier one), every other
    favourite wins, remaining matches covered by the best rectangle for the ticket's budget.
    Budget split across tickets by knapsack maximising total model probability."""
    fav = favourites(probs, tau); fi = sorted(fav); oi = [i for i in range(14) if i not in fav]
    allp = 1.0
    for i in fi: allp *= probs[i][O[fav[i]]]
    fr = frontier([probs[i] for i in oi], budget)
    env = []; best = 0
    for c in sorted(fr):
        if fr[c][0] > best + 1e-15: best = fr[c][0]; env.append((c, fr[c][0], fr[c][1]))
    items = []
    for i in fi:
        p = probs[i]; k = O[fav[i]]
        others = sorted([o for o in O if o != k], key=p.get, reverse=True)
        opts = [(others[:1], p[others[0]])] + ([(others, p[others[0]] + p[others[1]])] if both else [])
        cand = []
        for outs, pf in opts:
            base = allp / p[k] * pf
            for c, cov, sel in env:
                cost = c * len(outs)
                if min_lines <= cost <= budget: cand.append((cost, base * cov, outs, sel))
        items.append((i, cand))
    # dp over (tickets used, budget)
    NEG = -1.0
    dp = np.full((max_tickets + 1, budget + 1), NEG); dp[0, 0] = 0
    back = []
    for i, cand in items:
        nd = dp.copy(); bk = np.full((max_tickets + 1, budget + 1), -1, dtype=np.int32)
        for ci, (cost, val, outs, sel) in enumerate(cand):
            src = dp[:-1, :budget + 1 - cost]
            cnd = np.where(src >= 0, src + val, NEG)
            tgt = nd[1:, cost:]
            better = cnd > tgt + 1e-18
            nd[1:, cost:] = np.where(better, cnd, tgt)
            bk[1:, cost:] = np.where(better, ci, bk[1:, cost:])
        dp = nd; back.append(bk)
    t, w = np.unravel_index(np.argmax(dp), dp.shape); total = float(dp[t, w]); used = int(w)
    tickets = []
    for (i, cand), bk in zip(reversed(items), reversed(back)):
        ci = int(bk[t, w])
        if ci >= 0:
            cost, val, outs, sel = cand[ci]
            full = [None] * 14
            for j in fi: full[j] = O[fav[j]]
            full[i] = "".join(outs)
            for j, m in enumerate(oi): full[m] = "".join(sel[j])
            tickets.append((val, cost, i, full)); t -= 1; w -= cost
    tickets.sort(key=lambda x: -x[0])
    return total, used, tickets

def mask_of(tickets):
    m = np.zeros(N14, dtype=bool)
    for t in tickets: m |= rect_mask(t[3])
    return m

if __name__ == "__main__":
    probs = probs26183(); lp = logp_all(probs); P = np.exp(lp)
    for mt in (4, 6, 7):
        for ml in (1, 100):
            total, used, tk = upset_tickets(probs, 1500, 0.55, max_tickets=mt, min_lines=ml)
            m = mask_of(tk); q13, _ = p13(m, lp)
            print(f"最多{mt}张 每张至少{ml}注: {len(tk)} 张 {used} 注 全中 {total:.2%} (核 {P[m].sum():.2%}) 只中13 {q13:.2%}")
            if mt == 6 and ml == 100:
                for val, cost, i, full in tk:
                    print(f"   {cost:4d} 注 放冷 {N26183[i]:10s} 机会 {val:.2%} |", " ".join(full))
    # settled periods, mechanical
    rows = load_settled(sys.argv[2])
    print("期号 | 正路场数 实际打不出 | 大复式1500: 注 全中率 实际对几场 | 防冷6张: 注 全中率 实际对几场 | 单式防冷1500: 全中率 实际对几场")
    for r in rows:
        ms = sorted(r["rows"], key=lambda m: m["seq"])
        if any(not m.get("probabilities") or m.get("actual") is None for m in ms) or len(ms) != 14:
            print(r["issue_no"], "缺概率或赛果，跳过"); continue
        pr = []
        for m in ms:
            p = m["probabilities"]; s = sum(p.values()); pr.append({k: p[k] / s for k in O})
        act = [m["actual"] for m in ms]; ac = code_of(act)
        lpx = logp_all(pr); Px = np.exp(lpx)
        fav = favourites(pr, 0.55); nfail = sum(1 for i, k in fav.items() if act[i] != O[k])
        d = digits()
        def best_hits(mask):
            codes = np.flatnonzero(mask)
            return int((d[codes] == d[ac]).sum(axis=1).max())
        lines, cov, sel = best_rect(pr, 1500); m1 = rect_mask(sel)
        total, used, tk = upset_tickets(pr, 1500, 0.55, max_tickets=6, min_lines=100) if len(fav) else (0, 0, [])
        m2 = mask_of(tk) if tk else np.zeros(N14, dtype=bool)
        f = failures_all(pr, 0.55); m3 = top_mask(lpx, 1500, f >= 1)
        print(r["issue_no"], f"| {len(fav)} {nfail} | {lines} {cov:.2%} {best_hits(m1)} | {used} {total:.2%} {best_hits(m2) if tk else '-'} | {Px[m3].sum():.2%} {best_hits(m3)}")
