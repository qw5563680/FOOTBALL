import json, pickle, sys
import numpy as np, pandas as pd
exec(open(sys.argv[1].replace("merge.pkl", "look.py"), encoding="utf-8").read().split("dh, da =")[0])
P = json.load(open(sys.argv[2], encoding="utf-8")); league = d.league.values; season = np.where(day.dt.month >= 7, day.dt.year, day.dt.year - 1); moved = np.zeros(len(d), int)
for x in P:
    c = set(x["clubs"]); s = season if x["kind"] == "欧" else day.dt.year.values; m = (league == x["league"]) & (s == x["season"]) & np.array([(a in c) or (b in c) for a, b in zip(d.h1, d.a1)]); moved[m] |= 1 if x["what"].startswith("刚升") else 2
SOLD = "英超 英冠 英甲 德甲 德乙 意甲 西甲 法甲 法乙 荷甲 荷乙 葡超 挪超 瑞超 芬超 日职 日乙 韩职 澳超 美职 巴甲 沙职 欧冠 欧罗巴 欧协联 英足总杯 英联赛杯 英锦标赛 德国杯 意大利杯 西国王杯 法国杯 葡萄牙杯 荷兰杯 日天皇杯 日联赛杯 解放者杯".split()
for k in ("正式", "新模型里层"):
    print("=====", k)
    for lg in SOLD: line(league == lg, lg, k)
    e = league == "英冠"; line(e & (moved == 0), "英冠 两边都没升降", k); line(e & (moved > 0), "英冠 有刚升降的", k); line(moved > 0, "全部 有刚升降的", k); line(moved == 0, "全部 没有刚升降的", k)
    line(np.isin(league, SOLD), "竞彩常卖的赛事合起来", k)
    # 新近一季单看
    for s in (2023, 2024): line(season == s, f"{s}-{s+1-2000} 赛季", k)
