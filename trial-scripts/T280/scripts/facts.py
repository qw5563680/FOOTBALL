"""facts.py <table.npz>：国家队的比赛和联赛的比，大比分有多少、一支队一年踢几场。只用 2023-08 到 2025-07。"""
import sys, json, numpy as np
from collections import Counter
from zucai.predict.goal_pricing.same_level_form import between_national_sides, competition_kind
T = np.load(sys.argv[1]); comp = T["competition"].astype(str); day = T["day"].astype("datetime64[D]"); t = T["truth"].reshape(-1, 2); w = (day >= np.datetime64("2023-08-01")) & (day < np.datetime64("2025-08-01"))
nat = np.array([between_national_sides(c) for c in comp]); kind = np.array([competition_kind(c) for c in comp]); gap = np.abs(t[:, 0] - t[:, 1])
for name, m in (("国家队", nat), ("  成年男子", kind == "national"), ("联赛", kind == "league"), ("五大联赛", np.isin(comp, ["英超", "西甲", "意甲", "德甲", "法甲"]))):
    q = m & w; teams = Counter(np.r_[T["home"][q].astype(str), T["away"][q].astype(str)]); print(name, int(q.sum()), "场，赢四个以上 %.1f%%，赢三个以上 %.1f%%" % (100 * (gap[q] >= 4).mean(), 100 * (gap[q] >= 3).mean()), "；队", len(teams), "一支队一年中位 %.1f 场" % (np.median(list(teams.values())) / 2))
q = nat; print("全部年份国家队", int(q.sum()), "全表", len(comp), str(day.min()), str(day.max()))
