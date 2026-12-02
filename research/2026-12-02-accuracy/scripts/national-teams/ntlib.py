"""Offline national-team experiment helpers (no network, no market inputs).

Dixon-Coles with neutral-venue flag + ridge, World-Football-Elo style ratings,
ordered-logit mapping. Pure numpy/scipy; meant to be exec'd by run scripts.
"""

import math

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import poisson

LN2 = math.log(2)


def load_results(path):
    df = pd.read_csv(path)
    df["date"] = pd.to_datetime(df["date"])
    df["neutral"] = df["neutral"].astype(str).str.upper().eq("TRUE")
    df = df.dropna(subset=["home_score", "away_score"]).copy()
    df["home_score"] = df.home_score.astype(int)
    df["away_score"] = df.away_score.astype(int)
    df = df.sort_values(["date", "home_team", "away_team"], kind="mergesort").reset_index(drop=True)
    return df


# ---------------------------------------------------------------- Dixon-Coles
class DC:
    def __init__(self, half_life=730.0, ridge=1.0, use_neutral=True, max_goals=10):
        self.half_life = half_life
        self.ridge = ridge
        self.use_neutral = use_neutral
        self.max_goals = max_goals

    def fit(self, train, cutoff, weight_col=None):
        t = train.loc[train.date < cutoff]
        teams = pd.Index(sorted(set(t.home_team) | set(t.away_team)))
        self.teams = teams
        n = len(teams)
        hi = teams.get_indexer(t.home_team)
        ai = teams.get_indexer(t.away_team)
        x = t.home_score.to_numpy(float)
        y = t.away_score.to_numpy(float)
        days = (cutoff.normalize() - t.date.dt.normalize()).dt.days.to_numpy(float)
        w = np.exp(-LN2 / self.half_life * days)
        if weight_col is not None:
            w = w * t[weight_col].to_numpy(float)
        nh = (~t.neutral.to_numpy()).astype(float) if self.use_neutral else np.ones(len(t))
        m00 = (x == 0) & (y == 0)
        m01 = (x == 0) & (y == 1)
        m10 = (x == 1) & (y == 0)
        m11 = (x == 1) & (y == 1)
        ridge = self.ridge

        def f(p):
            mu, home, rho = p[0], p[1], p[2]
            att = p[3 : 3 + n]
            de = p[3 + n :]
            ll_ = mu + home * nh + att[hi] + de[ai]
            lm_ = mu + att[ai] + de[hi]
            lam = np.exp(ll_)
            mmu = np.exp(lm_)
            tau = np.ones_like(lam)
            tau[m00] = 1 - lam[m00] * mmu[m00] * rho
            tau[m01] = 1 + lam[m01] * rho
            tau[m10] = 1 + mmu[m10] * rho
            tau[m11] = 1 - rho
            tau = np.maximum(tau, 1e-10)
            ll = w * (x * ll_ - lam + y * lm_ - mmu + np.log(tau))
            # derivatives of log tau
            dl = np.zeros_like(lam)
            dm = np.zeros_like(lam)
            dr = np.zeros_like(lam)
            dl[m00] = -lam[m00] * mmu[m00] * rho / tau[m00]
            dm[m00] = dl[m00]
            dr[m00] = -lam[m00] * mmu[m00] / tau[m00]
            dl[m01] = lam[m01] * rho / tau[m01]
            dr[m01] = lam[m01] / tau[m01]
            dm[m10] = mmu[m10] * rho / tau[m10]
            dr[m10] = mmu[m10] / tau[m10]
            dr[m11] = -1 / tau[m11]
            gl = w * (x - lam + dl)
            gm = w * (y - mmu + dm)
            g = np.empty_like(p)
            g[0] = gl.sum() + gm.sum()
            g[1] = (gl * nh).sum()
            g[2] = (w * dr).sum()
            g[3 : 3 + n] = np.bincount(hi, gl, n) + np.bincount(ai, gm, n)
            g[3 + n :] = np.bincount(ai, gl, n) + np.bincount(hi, gm, n)
            obj = -ll.sum() + ridge * (att @ att + de @ de)
            grad = -g
            grad[3 : 3 + n] += 2 * ridge * att
            grad[3 + n :] += 2 * ridge * de
            return obj, grad

        p0 = np.zeros(3 + 2 * n)
        p0[0] = math.log(max(np.average(np.r_[x, y], weights=np.r_[w, w]), 0.1))
        p0[1] = 0.2
        p0[2] = -0.05
        bounds = [(None, None), (None, None), (-0.25, 0.25)] + [(None, None)] * (2 * n)
        res = minimize(f, p0, jac=True, method="L-BFGS-B", bounds=bounds,
                       options=dict(maxiter=5000, ftol=1e-10, gtol=1e-6))
        self.res = res
        p = res.x
        self.mu, self.home, self.rho = p[0], p[1], p[2]
        self.att = dict(zip(teams, p[3 : 3 + n]))
        self.de = dict(zip(teams, p[3 + n :]))
        # effective weighted sample per team
        wsum = np.bincount(hi, w, n) + np.bincount(ai, w, n)
        self.wsum = dict(zip(teams, wsum))
        self.nmatch = dict(zip(teams, np.bincount(hi, None, n) + np.bincount(ai, None, n)))
        return self

    def known(self, team):
        return team in self.att

    def probs(self, home, away, neutral=False):
        a_h = self.att.get(home, 0.0)
        d_h = self.de.get(home, 0.0)
        a_a = self.att.get(away, 0.0)
        d_a = self.de.get(away, 0.0)
        nh = 0.0 if (neutral and self.use_neutral) else 1.0
        lam = math.exp(self.mu + self.home * nh + a_h + d_a)
        mu_ = math.exp(self.mu + a_a + d_h)
        g = np.arange(self.max_goals + 1)
        m = np.outer(poisson.pmf(g, lam), poisson.pmf(g, mu_))
        r = self.rho
        m[0, 0] *= 1 - lam * mu_ * r
        m[0, 1] *= 1 + lam * r
        m[1, 0] *= 1 + mu_ * r
        m[1, 1] *= 1 - r
        m = np.clip(m, 0, None)
        m /= m.sum()
        ph = np.tril(m, -1).sum()
        pd_ = np.trace(m)
        pa = np.triu(m, 1).sum()
        return np.array([ph, pd_, pa])


# ---------------------------------------------------------------- Elo
def k_factor(tournament):
    t = tournament
    if t == "FIFA World Cup":
        return 60
    if t in {"UEFA Euro", "Copa América", "African Cup of Nations", "AFC Asian Cup", "Gold Cup",
             "Confederations Cup", "CONCACAF Championship", "Oceania Nations Cup"}:
        return 50
    if "qualification" in t or t in {"UEFA Nations League", "CONCACAF Nations League"}:
        return 40
    if t == "Friendly":
        return 20
    return 30


def elo_pass(df, home_adv=100.0, start=1500.0):
    """Online Elo. Returns arrays of pre-match (day-start) ratings for each row."""
    rating = {}
    pre_h = np.empty(len(df))
    pre_a = np.empty(len(df))
    ngames = {}
    pre_nh = np.empty(len(df))
    pre_na = np.empty(len(df))
    dates = df.date.to_numpy()
    H = df.home_team.to_numpy()
    A = df.away_team.to_numpy()
    X = df.home_score.to_numpy()
    Y = df.away_score.to_numpy()
    NEU = df.neutral.to_numpy()
    K = np.array([k_factor(t) for t in df.tournament])
    i = 0
    N = len(df)
    while i < N:
        j = i
        while j < N and dates[j] == dates[i]:
            j += 1
        # snapshot (day start) for this date's matches
        for k in range(i, j):
            pre_h[k] = rating.get(H[k], start)
            pre_a[k] = rating.get(A[k], start)
            pre_nh[k] = ngames.get(H[k], 0)
            pre_na[k] = ngames.get(A[k], 0)
        delta = {}
        for k in range(i, j):
            dr = pre_h[k] - pre_a[k] + (0.0 if NEU[k] else home_adv)
            we = 1.0 / (10 ** (-dr / 400.0) + 1.0)
            gd = abs(X[k] - Y[k])
            G = 1.0 if gd <= 1 else (1.5 if gd == 2 else (11.0 + gd) / 8.0)
            W = 1.0 if X[k] > Y[k] else (0.5 if X[k] == Y[k] else 0.0)
            ch = K[k] * G * (W - we)
            delta[H[k]] = delta.get(H[k], 0.0) + ch
            delta[A[k]] = delta.get(A[k], 0.0) - ch
            ngames[H[k]] = ngames.get(H[k], 0) + 1
            ngames[A[k]] = ngames.get(A[k], 0) + 1
        for t, d in delta.items():
            rating[t] = rating.get(t, start) + d
        i = j
    return pre_h, pre_a, pre_nh, pre_na, rating


def outcome_index(x, y):
    return np.where(x > y, 0, np.where(x == y, 1, 2))


def fit_ordered_logit(dr, outcome, w=None):
    """P(away)=sig(t1 - s*dr); P(away or draw)=sig(t2 - s*dr)."""
    if w is None:
        w = np.ones_like(dr)

    def sig(z):
        return 1 / (1 + np.exp(-z))

    def nll(p):
        s, t1, gap = p
        t2 = t1 + math.exp(gap)
        z = s * dr
        pa = sig(t1 - z)
        pad = sig(t2 - z)
        pr = np.where(outcome == 2, pa, np.where(outcome == 1, pad - pa, 1 - pad))
        return -(w * np.log(np.clip(pr, 1e-12, 1))).sum()

    r = minimize(nll, [0.005, -0.8, math.log(1.0)], method="Nelder-Mead",
                 options=dict(maxiter=4000, xatol=1e-7, fatol=1e-9))
    return r.x


def ologit_probs(params, dr):
    s, t1, gap = params
    t2 = t1 + math.exp(gap)
    z = s * np.asarray(dr, float)
    pa = 1 / (1 + np.exp(-(t1 - z)))
    pad = 1 / (1 + np.exp(-(t2 - z)))
    return np.stack([1 - pad, pad - pa, pa], axis=-1)


# ---------------------------------------------------------------- metrics
def logloss(P, o):
    P = np.asarray(P)
    return -np.log(np.clip(P[np.arange(len(o)), o], 1e-12, 1))


def brier(P, o):
    P = np.asarray(P)
    Y = np.zeros_like(P)
    Y[np.arange(len(o)), o] = 1
    return ((P - Y) ** 2).sum(1)


def boot_ci(d, n=4000, seed=7, clusters=None):
    rng = np.random.default_rng(seed)
    d = np.asarray(d)
    if clusters is None:
        idx = rng.integers(0, len(d), size=(n, len(d)))
        m = d[idx].mean(1)
    else:
        cl = pd.Series(d).groupby(np.asarray(clusters))
        sums = cl.sum().to_numpy()
        cnt = cl.size().to_numpy()
        k = len(sums)
        idx = rng.integers(0, k, size=(n, k))
        m = sums[idx].sum(1) / cnt[idx].sum(1)
    return float(np.mean(d)), float(np.quantile(m, 0.025)), float(np.quantile(m, 0.975))
