"""C67 试做：球队攻防 = 它那一组（通常是国内联赛）的平均水平 + 它自己比平均强多少。

只替换 zucai.predict.goal_pricing.model._fit_strength，别的步骤一个字不动。
- 自己强多少：照旧往 0 收，标准差还是 parameters.shrink（现在 0.3）。
- 组的平均水平：攻、防各一个数，也往 0 收，标准差 level_sd（要选的就是它；0 = 现在的程序）。
- 一支队算哪一组：截点前 400 天里踢得最多的国内联赛；400 天里没踢过，就用最后踢过的那个；
  从没在库里踢过国内联赛的：others=False 时不分组（照旧往 0 收），others=True 时按它踢得最多的赛事分组。
- 库里没见过的队（team_index 里没有）：预测时用那个联赛的平均水平，不用 0。见 with_unseen。
赔率不进来；只用 _visible 之后的训练行，截点以后的东西一样也看不到。
"""

from collections import Counter, defaultdict
from dataclasses import replace

import numpy as np
from scipy.optimize import minimize

from zucai.predict.goal_pricing import model as M
from zucai.predict.goal_pricing.same_level_form import competition_kind

ORIGINAL = M._fit_strength
LAST = {}


def team_groups(data, *, others=False, recent_days=400):
    games = len(data.leagues) // 2
    names = list(data.league_index)
    days = data.weight_inputs[0]
    recent, latest, anything = defaultdict(Counter), {}, defaultdict(Counter)
    for row in np.argsort(-days, kind="stable"):  # 从最早的踢到最近的
        league = names[data.leagues[row]]
        for team in (data.attack[row], data.attack[games + row]):
            anything[team][league] += 1
            if competition_kind(league) == "league":
                latest[team] = league
                if days[row] <= recent_days:
                    recent[team][league] += 1
    groups = {}
    for team in range(len(data.team_index)):
        if recent[team]:
            groups[team] = recent[team].most_common(1)[0][0]
        elif team in latest:
            groups[team] = latest[team]
        elif others and anything[team]:
            groups[team] = anything[team].most_common(1)[0][0]
    return groups


def level_fit(level_sd, *, others=False):
    if not level_sd:
        return ORIGINAL

    def fit(data, parameters, weights):
        teams, leagues = len(data.team_index), len(data.league_index)
        groups = team_groups(data, others=others)
        names = sorted(set(groups.values()))
        size = len(names)
        place = {name: index for index, name in enumerate(names)}
        own = np.array([place[groups[t]] if t in groups else size for t in range(teams)])
        goal = M.mix_targets(data.actual, data.earned, parameters.mix).T.ravel()
        total = weights.sum()
        own_ridge, level_ridge = parameters.shrink**-2, level_sd**-2
        cuts = np.cumsum([teams, teams, size, size, leagues, leagues])
        ridge = np.r_[
            np.full(2 * teams, own_ridge), np.full(2 * size, level_ridge), np.zeros(2 * leagues)
        ]
        weighted = np.bincount(data.leagues, weights=weights, minlength=leagues)
        means = np.bincount(data.leagues, weights=weights * goal, minlength=leagues) / weighted
        start = np.r_[np.zeros(cuts[3]), np.log(np.maximum(means, 1e-5)), np.zeros(leagues)]
        attack_group, defense_group = own[data.attack], own[data.defense]

        def strengths(c):
            attack = c[: cuts[0]] + np.r_[c[cuts[1] : cuts[2]], 0.0][own]
            defense = c[cuts[0] : cuts[1]] + np.r_[c[cuts[2] : cuts[3]], 0.0][own]
            return attack, defense

        def log_rates(c):
            attack, defense = strengths(c)
            return (
                attack[data.attack]
                + defense[data.defense]
                + c[cuts[3] : cuts[4]][data.leagues]
                + data.home * c[cuts[4] :][data.leagues]
            )

        def sums(v):
            return np.r_[
                np.bincount(data.attack, weights=v, minlength=teams),
                np.bincount(data.defense, weights=v, minlength=teams),
                np.bincount(attack_group, weights=v, minlength=size + 1)[:size],
                np.bincount(defense_group, weights=v, minlength=size + 1)[:size],
                np.bincount(data.leagues, weights=v, minlength=leagues),
                np.bincount(data.leagues, weights=data.home * v, minlength=leagues),
            ]

        scales = np.sqrt(
            total / np.maximum(sums(weights * np.exp(log_rates(start))) + ridge, 1e-12)
        )

        def loss(z):
            c = z * scales
            log_rate = log_rates(c)
            rate = np.exp(log_rate)
            value = weights @ (rate - goal * log_rate) + 0.5 * (ridge @ (c * c))
            return value / total, (sums(weights * (rate - goal)) + ridge * c) * scales / total

        limits = np.r_[np.full(cuts[3], 6.0), np.full(leagues, 14.0), np.full(leagues, 6.0)]
        upper = np.r_[np.full(cuts[3], 6.0), np.full(leagues, 5.0), np.full(leagues, 6.0)]
        result = minimize(
            loss,
            start / scales,
            jac=True,
            method="L-BFGS-B",
            bounds=np.c_[-limits, upper] / scales[:, None],
            options={"maxiter": 1500, "ftol": 1e-12, "gtol": 1e-8},
        )
        if not result.success or not np.isfinite(result.fun):
            raise ValueError(f"球队攻防拟合失败：{result.message}")
        c = result.x * scales
        attack, defense = strengths(c)
        LAST["levels"] = {
            name: (float(c[cuts[1] + i]), float(c[cuts[2] + i])) for name, i in place.items()
        }
        return attack, defense, c[cuts[3] : cuts[4]], c[cuts[4] :], log_rates(c)

    return fit


def with_unseen(fitted, fixtures, levels):
    """库里没见过的队，按这场所在的联赛给平均水平；别的不动。"""
    index, attack, defense = dict(fitted.team_index), list(fitted.attack), list(fitted.defense)
    for fixture in fixtures:
        level = levels.get(fixture["league"])
        for team in (fixture["home_id"], fixture["away_id"]):
            if level is not None and team not in index:
                index[team] = len(attack)
                attack.append(level[0])
                defense.append(level[1])
    return replace(fitted, team_index=index, attack=np.array(attack), defense=np.array(defense))
