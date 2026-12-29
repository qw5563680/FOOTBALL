"""收主场那一项的导数对不对（数值差分）。用法：gradcheck.py   （在带草稿改法的树里跑）"""
import numpy as np
from types import SimpleNamespace
from zucai.predict.goal_pricing import model as M
names = ["英超", "西甲", "德国杯", "欧冠", "国际友谊赛", "德甲"]; data = SimpleNamespace(league_index={n: i for i, n in enumerate(names)})
x = np.random.default_rng(1).normal(0.2, 0.3, len(names))
for flag in (False, True):
    M.ONLY_OTHERS = flag; f, g = M._pull(x, 0.1, data); e = 1e-6
    num = np.array([(M._pull(x + e * np.eye(len(x))[i], 0.1, data)[0] - M._pull(x - e * np.eye(len(x))[i], 0.1, data)[0]) / (2 * e) for i in range(len(x))])
    print(flag, round(f, 4), np.abs(num - g).max())
