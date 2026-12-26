"""积分榜探路报告（standings_probe.json）长什么样：顶层键、季数、每季的键、每张表每支队的键。只读。
用法 shape.py <standings_probe.json>"""
import json, sys
from collections import Counter
d = json.load(open(sys.argv[1], encoding="utf-8"))
print("顶层", {k: (type(v).__name__, len(v) if hasattr(v, "__len__") else v) for k, v in d.items()})
S = d["seasons"]; print("季", len(S), "联赛", len({s["league"] for s in S}))
print("季的键", Counter(tuple(sorted(s.keys())) for s in S).most_common(3))
s = S[0]; print("头一季", {k: (v if not isinstance(v, (list, dict)) else type(v).__name__ + str(len(v))) for k, v in s.items()})
if s.get("tables"):
    t = s["tables"][0]; print("表的键", sorted(t.keys())); print("头一支队", t["teams"][0])
print("状态", Counter(s.get("status") or s.get("outcome") for s in S))
print("表数分布", sorted(Counter(len(s.get("tables") or []) for s in S).items()), "表合计", sum(len(s.get("tables") or []) for s in S))
