# 两份体检输出逐项比，去掉用时、内存、提交号、archive（审计文件在不在）
import json, sys
a, b = (json.load(open(f + "/health.json", encoding="utf-8")) for f in sys.argv[1:3])
skip = {"resources", "code_commit", "archive"}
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
d = list(walk(a, b)); print("不同的项", len(d)); [print(*map(lambda v: str(v)[:200], r)) for r in d[:40]]
