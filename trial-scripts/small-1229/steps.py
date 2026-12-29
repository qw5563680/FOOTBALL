"""How many steps does one descent take on the made-up samples of the new test? (offline)"""
import sys, time
sys.path.insert(0, "tests")
import test_t157_fit_reaches_the_bottom as t
from zucai.predict.goal_pricing import t157_model as m
real = m.minimize
log = []
def spy(objective, start, **kw):
    r = real(objective, start, **kw); log.append((int(r.nit), int(r.nfev), bool(r.success), str(r.message)[:40])); return r
m.minimize = spy
for variant in ("t157-a", "t157-b"):
    for rows, seeds in ((1500, range(60)), (20000, range(6))):
        worst = (0, 0); passes = []; failed = 0; began = time.time()
        for seed in seeds:
            log.clear(); t._changes(t._sample(seed, rows=rows), variant)
            passes.append(len(log)); worst = max(worst, max((a, b) for a, b, *_ in log)); failed += not log[0][2]
        print(variant, "行", rows, "份", len(passes), "最多一趟步数", worst[0], "次算", worst[1], "最多几趟", max(passes), "头一趟失败", failed, "用时", round(time.time() - began, 1))
