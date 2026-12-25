"""照 T236 第一部分第 1–5 条写的试做（和 level_strength.py 的差别：并列取最近踢过的；没见过的队不进 team_index；记迭代次数）。"""
from collections import Counter, defaultdict
import numpy as np
from scipy.optimize import minimize
from zucai.predict.goal_pricing import model as M
from zucai.predict.goal_pricing.same_level_form import competition_kind

ORIGINAL, LAST = M._fit_strength, {}

def team_groups(data, recent_days=400):
    games = len(data.leagues) // 2; names = list(data.league_index); days = data.weight_inputs[0]
    recent, latest, anything = defaultdict(Counter), {}, defaultdict(Counter); newest = {}
    for row in np.argsort(-days, kind="stable"):                      # 从最早的踢到最近的
        league = names[data.leagues[row]]
        for team in (data.attack[row], data.attack[games + row]):
            anything[team][league] += 1; newest[team, league] = -days[row]
            if competition_kind(league) == "league":
                latest[team] = league
                if days[row] <= recent_days: recent[team][league] += 1
    out, ties, how = {}, 0, Counter()
    for team in range(len(data.team_index)):
        pool = recent[team] or None
        if pool: kind = "近 400 天"
        elif team in latest: out[team] = latest[team]; how["以前的联赛"] += 1; continue
        else: pool, kind = anything[team], "踢得最多的赛事"
        top = max(pool.values()); best = [l for l, n in pool.items() if n == top]
        ties += len(best) > 1; how[kind] += 1
        out[team] = max(best, key=lambda l: newest[team, l])
    return out, ties, how

def level_fit(level_sd, maxiter=3000):
    def fit(data, parameters, weights):
        teams, leagues = len(data.team_index), len(data.league_index)
        groups, ties, how = team_groups(data)
        names = sorted(set(groups.values())); size = len(names); place = {n: i for i, n in enumerate(names)}
        own = np.array([place[groups[t]] for t in range(teams)])
        goal = M.mix_targets(data.actual, data.earned, parameters.mix).T.ravel(); total = weights.sum()
        cuts = np.cumsum([teams, teams, size, size, leagues, leagues])
        ridge = np.r_[np.full(2 * teams, parameters.shrink**-2), np.full(2 * size, level_sd**-2), np.zeros(2 * leagues)]
        weighted = np.bincount(data.leagues, weights=weights, minlength=leagues)
        means = np.bincount(data.leagues, weights=weights * goal, minlength=leagues) / weighted
        start = np.r_[np.zeros(cuts[3]), np.log(np.maximum(means, 1e-5)), np.zeros(leagues)]
        ga, gd = own[data.attack], own[data.defense]
        def strengths(c): return c[: cuts[0]] + c[cuts[1]: cuts[2]][own], c[cuts[0]: cuts[1]] + c[cuts[2]: cuts[3]][own]
        def log_rates(c):
            a, d = strengths(c)
            return a[data.attack] + d[data.defense] + c[cuts[3]: cuts[4]][data.leagues] + data.home * c[cuts[4]:][data.leagues]
        def sums(v):
            return np.r_[np.bincount(data.attack, weights=v, minlength=teams), np.bincount(data.defense, weights=v, minlength=teams), np.bincount(ga, weights=v, minlength=size), np.bincount(gd, weights=v, minlength=size), np.bincount(data.leagues, weights=v, minlength=leagues), np.bincount(data.leagues, weights=data.home * v, minlength=leagues)]
        scales = np.sqrt(total / np.maximum(sums(weights * np.exp(log_rates(start))) + ridge, 1e-12))
        def loss(z):
            c = z * scales; lr = log_rates(c); rate = np.exp(lr)
            return (weights @ (rate - goal * lr) + 0.5 * (ridge @ (c * c))) / total, (sums(weights * (rate - goal)) + ridge * c) * scales / total
        low = np.r_[np.full(cuts[3], -6.0), np.full(leagues, -14.0), np.full(leagues, -6.0)]; up = np.r_[np.full(cuts[3], 6.0), np.full(leagues, 5.0), np.full(leagues, 6.0)]
        r = minimize(loss, start / scales, jac=True, method="L-BFGS-B", bounds=np.c_[low, up] / scales[:, None], options={"maxiter": maxiter, "ftol": 1e-12, "gtol": 1e-8, "maxfun": 100000})
        if not r.success or not np.isfinite(r.fun): raise ValueError(f"球队攻防拟合失败：{r.message}")
        c = r.x * scales; a, d = strengths(c)
        LAST.update(levels={n: (float(c[cuts[1] + i]), float(c[cuts[2] + i])) for n, i in place.items()}, nit=int(r.nit), nfev=int(r.nfev), message=str(r.message), ties=ties, how=dict(how), size=size)
        return a, d, c[cuts[3]: cuts[4]], c[cuts[4]:], log_rates(c)
    return fit
