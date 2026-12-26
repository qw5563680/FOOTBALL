"""看覆盖清单里和补采停下来有关的键：顶层键；名字里带 tail、stop、people、request、quota 的小键值。只读。用法 cov_keys.py <清单>"""
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
print("顶层键", sorted(m.keys()))
def walk(o, path, depth=0):
    if isinstance(o, dict):
        for k, v in o.items():
            p = path + "/" + str(k)
            if any(w in str(k).lower() for w in ("tail", "stop", "people", "request", "quota", "remaining", "limit")):
                s = json.dumps(v, ensure_ascii=False)
                print(p, "=", s[:260])
            elif depth < 2:
                walk(v, p, depth + 1)
walk(m, "")
