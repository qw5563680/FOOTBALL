"""猜的总进球比同赛事平均高最多／低最多的那十分之一，真的进了几个。用法：buckets.py <jsonl> … 档=现在,o10"""
import collections, json, sys
import numpy as np
keys = next(a.split("=")[1] for a in sys.argv[1:] if a.startswith("档=")).split(",")
rows = [r for p in sys.argv[1:] if not p.startswith("档=") for r in map(json.loads, open(p, encoding="utf-8")) if "id" in r]
real = np.array([sum(r["goals"]) for r in rows], float); lg = np.array([r["league"] for r in rows])
for k in keys:
    T = np.array([r["m"][k][3] + r["m"][k][4] for r in rows]); mean = {l: T[lg == l].mean() for l in set(lg)}; up = T - np.array([mean[l] for l in lg])
    order = np.argsort(up); n = len(rows) // 10
    print(k, len(rows), "场；" + "；".join(f"{t}{n}场 猜 {T[i].mean():.2f} 真 {real[i].mean():.2f}" for t, i in (("最低的", order[:n]), ("最高的", order[-n:]), ("最高的百分之一", order[-n // 10:]))))
    order = np.argsort(T); print("   按猜的总数排：" + "；".join(f"{t} 猜 {T[i].mean():.2f} 真 {real[i].mean():.2f}" for t, i in (("最低十分之一", order[:n]), ("最高十分之一", order[-n:]))))
