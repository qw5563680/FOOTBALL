"""上半场进球、下半场进球分开看，哪一半更说明以后进几个球。只用进球，只看 2025-08-01 以前开球的场。
用法：python -B split.py <zucai.db>"""
import sys, sqlite3, collections, math, time, datetime as dt
import numpy as np
t0 = time.time(); db = sqlite3.connect(f'file:{sys.argv[1]}?mode=ro&immutable=1', uri=True)
R = db.execute("select m.league,m.kickoff_utc,r.home_goals,r.away_goals,r.ht_home_goals,r.ht_away_goals,m.home_team_id,m.away_team_id from matches m join results r on r.match_id=m.match_id where m.status='finished' and r.ht_home_goals is not null and m.kickoff_utc<'2025-08-01' and m.kickoff_utc>='2015-07-01' order by m.kickoff_utc").fetchall()
seen = set(); Q = []
for r in R:
    if r[4] > r[2] or r[5] > r[3]: continue
    k = (r[1][:10], r[6], r[7])
    if k in seen: continue
    seen.add(k); Q.append(r)
day = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp() / 86400
for HL in (120, 240, 480):
    lam = math.log(2) / HL; T = collections.defaultdict(lambda: np.zeros(5)); last = {}; G = collections.defaultdict(lambda: np.zeros(5)); rows = []
    def get(x, key, t):
        if key in last: x[key] *= math.exp(-lam * (t - last[key]))
        last[key] = t; return x[key]
    for lg, ko, hg, ag, hh, ha, h, a in Q:
        t = day(ko); g = get(G, ('L', lg), t); H = get(T, (lg, h), t); A = get(T, (lg, a), t)
        if ko >= '2018-08-01' and g[4] > 60 and H[4] > 4 and A[4] > 4:
            m = g[:4] / g[4]
            r = lambda x: (x[:4] + 6 * m[[0, 1, 2, 3]]) / (x[4] + 6) - m
            # T: 进上、进下、丢上、丢下；联赛平均用 (主+客)/2 的进和丢
            x, y = r(H), r(A)
            rows.append((ko, 1, hg, (g[0] + g[1]) / g[4], x[0], x[1], y[2], y[3])); rows.append((ko, 0, ag, (g[0] + g[1]) / g[4], y[0], y[1], x[2], x[3]))
        for x, f1, f2, a1, a2 in ((H, hh, hg - hh, ha, ag - ha), (A, ha, ag - ha, hh, hg - hh)): x += np.array([f1, f2, a1, a2, 1.])
        g += np.array([(hh + ha) / 2, (hg + ag - hh - ha) / 2, (hh + ha) / 2, (hg + ag - hh - ha) / 2, 1.])
    Z = np.array([r[1:] for r in rows], float); ks = np.array([r[0] for r in rows]); tr, te = ks < '2023-08-01', ks >= '2023-08-01'
    y = Z[:, 1]; base = np.log(Z[:, 2])
    def poisson(X, m):
        b = np.zeros(X.shape[1])
        for _ in range(60):
            mu = np.exp(base[m] + X[m] @ b); g = X[m].T @ (y[m] - mu); H = (X[m] * mu[:, None]).T @ X[m]; d = np.linalg.solve(H, g); b += d
            if abs(d).max() < 1e-10: break
        return b, np.sqrt(np.diag(np.linalg.inv(H)))
    loss = lambda X, b, m: float((np.exp(base[m] + X[m] @ b) - y[m] * (base[m] + X[m] @ b)).mean())
    one = np.c_[np.ones(len(Z)), Z[:, 0]]
    S = np.c_[one, Z[:, 3] + Z[:, 4], Z[:, 5] + Z[:, 6]]; D = np.c_[one, Z[:, 3], Z[:, 4], Z[:, 5], Z[:, 6]]
    bs, _ = poisson(S, tr); bd, sd = poisson(D, tr)
    print(f'半衰期{HL}：合着看 {bs[2]:.2f} {bs[3]:.2f}；分开看 进攻 上{bd[2]:.2f}±{sd[2]:.2f} 下{bd[3]:.2f}±{sd[3]:.2f}，防守 上{bd[4]:.2f}±{sd[4]:.2f} 下{bd[5]:.2f}±{sd[5]:.2f}｜以后两年每队每场损失 合 {loss(S, bs, te):.5f} 分 {loss(D, bd, te):.5f}｜{tr.sum()} {te.sum()} 队次')
print(round(time.time() - t0), '秒')
