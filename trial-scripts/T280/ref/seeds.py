import sys, numpy as np
sys.path.insert(0, sys.argv[1])  # <源码副本>/tests
import test_t280_national_width as T
from zucai.predict.goal_pricing import model
for seed in range(12):
    rng = np.random.default_rng(seed); rows = []
    for step in range(1, 5):
        for i, home in enumerate(T.NATIONS):
            away = T.NATIONS[(i + 3 * step) % 16]; gap = (T.STRENGTH[home] - T.STRENGTH[away]) / 2
            rows.append(T._game(("世预赛欧洲区", "国际友谊赛")[step % 2], home, away, 30 + 40 * step + i, rng.poisson(np.exp([0.35 + gap, 0.1 - gap]))))
    data = model.prepare(rows, T.CUT); same, apart = (model.fit(data, T.CUT, p) for p in (T.SAME, T.APART)); truth = np.array([T.STRENGTH[t] for t in T.NATIONS]) / 2
    a, b = T._strength(same, T.NATIONS), T._strength(apart, T.NATIONS); f = dict(league="世预赛欧洲区", home_id=T.NATIONS[0], away_id=T.NATIONS[-1])
    print(seed, round(np.std(b) / np.std(a), 2), round(np.abs(b - truth).mean() / np.abs(a - truth).mean(), 2), [round(m.predict(f)["probabilities"]["had"]["h"], 3) for m in (same, apart)])
