# 两份体检输出逐项比（去掉用时、内存、代码提交号、路径）
import json, sys
a, b = (json.load(open(f + "/health.json", encoding="utf-8")) for f in sys.argv[1:3])
skip = {"resources", "code_commit"}
def walk(x, y, p=""):
    if type(x) is not type(y): yield p, x, y; return
    if isinstance(x, dict):
        for k in sorted(set(x) | set(y)):
            if not p and k in skip: continue
            if k not in x or k not in y: yield p + "/" + k, x.get(k, "缺"), y.get(k, "缺")
            else: yield from walk(x[k], y[k], p + "/" + k)
    elif isinstance(x, list):
        if len(x) != len(y): yield p, len(x), len(y)
        for i, (u, v) in enumerate(zip(x, y)): yield from walk(u, v, f"{p}[{i}]")
    elif x != y: yield p, x, y
d = list(walk(a, b)); print("不同的项", len(d)); [print(*map(lambda v: str(v)[:120], r)) for r in d[:20]]
print("训练比赛", a["training_matches"], b["training_matches"], "重复", a["duplicates"], b["duplicates"], "库", a["database_sha256"][:12], b["database_sha256"][:12])
