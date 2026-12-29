"""一支球队上半场进球（丢球）的占比，和联赛平均差多少，能不能拿来把以后的半场猜准一点。只用进球，只看 2025-08-01 以前开球的场。
用法：python -B share.py <zucai.db>"""
import sys, sqlite3, collections, math, time
import numpy as np
t0 = time.time(); db = sqlite3.connect(f'file:{sys.argv[1]}?mode=ro&immutable=1', uri=True)
R = db.execute("select m.league,m.kickoff_utc,r.home_goals,r.away_goals,r.ht_home_goals,r.ht_away_goals,m.home_team_id,m.away_team_id from matches m join results r on r.match_id=m.match_id where m.status='finished' and r.ht_home_goals is not null and m.kickoff_utc<'2025-08-01' and m.kickoff_utc>='2015-07-01' order by m.kickoff_utc").fetchall()
seen = set(); Q = []
for r in R:
    if r[4] > r[2] or r[5] > r[3]: continue
    k = (r[1][:10], r[6], r[7])
    if k in seen: continue
    seen.add(k); Q.append(r)
print('场', len(Q))
day = lambda s: __import__('datetime').datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp() / 86400
logit = lambda p: math.log(p / (1 - p))
def fit(X, a, n, base, ridge=0.0):
    b = np.zeros(X.shape[1])
    for _ in range(50):
        eta = base + X @ b; p = 1 / (1 + np.exp(-eta)); g = X.T @ (a - n * p) - ridge * b; H = (X * (n * p * (1 - p))[:, None]).T @ X + ridge * np.eye(X.shape[1])
        d = np.linalg.solve(H, g); b += d
        if abs(d).max() < 1e-9: break
    return b, np.sqrt(np.diag(np.linalg.inv(H)))
for HL in (365, 730, 1460):
    for K in (20, 60, 200):
        lam = math.log(2) / HL
        L = collections.defaultdict(lambda: [0., 0., None]); A = collections.defaultdict(lambda: [0., 0., None]); D = collections.defaultdict(lambda: [0., 0., None]); G = [0., 0., None]
        def dec(x, t):
            if x[2] is not None:
                f = math.exp(-lam * (t - x[2])); x[0] *= f; x[1] *= f
            x[2] = t
        rows = []
        for lg, ko, hg, ag, hh, ha, h, a in Q:
            t = day(ko)
            for x in (L[lg], G, A[h], A[a], D[h], D[a]): dec(x, t)
            g0 = G[0] / G[1] if G[1] > 100 else .44
            s = (L[lg][0] + 500 * g0) / (L[lg][1] + 500)
            dev = lambda x: (x[0] + K * s) / (x[1] + K) - s
            if ko >= '2022-08-01':
                rows.append((ko, 1, hh, hg, logit(s), dev(A[h]), dev(D[a]))); rows.append((ko, 0, ha, ag, logit(s), dev(A[a]), dev(D[h])))
            L[lg][0] += hh + ha; L[lg][1] += hg + ag; G[0] += hh + ha; G[1] += hg + ag
            A[h][0] += hh; A[h][1] += hg; A[a][0] += ha; A[a][1] += ag; D[a][0] += hh; D[a][1] += hg; D[h][0] += ha; D[h][1] += ag
        Z = np.array([r[1:] for r in rows], float); ks = np.array([r[0] for r in rows])
        tr, te = ks < '2024-08-01', ks >= '2024-08-01'
        X = np.c_[np.ones(len(Z)), Z[:, 0], Z[:, 4] * 4, Z[:, 5] * 4]
        b, se = fit(X[tr], Z[tr, 1], Z[tr, 2], Z[tr, 3])
        def ll(eta, m): p = 1 / (1 + np.exp(-eta)); return -(Z[m, 1] * np.log(p) + (Z[m, 2] - Z[m, 1]) * np.log(1 - p)).sum() / m.sum() * 2
        b1, _ = fit(X[tr][:, :2], Z[tr, 1], Z[tr, 2], Z[tr, 3])
        print(f'半衰期{HL} 往回拉{K}：本队进攻 {b[2]:.2f}±{se[2]:.2f}，对手防守 {b[3]:.2f}±{se[3]:.2f}｜以后一年每场损失 联赛占比 {ll(Z[te,3],te):.5f} 加主客 {ll(Z[te,3]+X[te][:,:2]@b1,te):.5f} 再加两队 {ll(Z[te,3]+X[te]@b,te):.5f}｜行 {tr.sum()} {te.sum()}')
print(round(time.time() - t0), '秒')
