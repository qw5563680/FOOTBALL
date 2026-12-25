"""T210-3 单子引的每一处（写单时主干 18974cf1）拿到新主干里找：没变／挪到哪／原文变了。
用法：map.py <仓库> <旧> <新> <cites.json> <out.json>"""
import subprocess, sys, json, collections
repo, old, new, cp, outp = sys.argv[1:6]
C = json.load(open(cp, encoding="utf-8"))
cache = {}
def show(rev, p):
    if (rev, p) not in cache:
        r = subprocess.run(["git", "-C", repo, "show", f"{rev}:{p}"], capture_output=True, text=True)
        cache[(rev, p)] = r.stdout.split("\n") if r.returncode == 0 else None
    return cache[(rev, p)]
res = []; cnt = collections.Counter(); seen = set()
for c in C:
    p, a, b = c["file"], c["a"], c["b"]
    o, n = show(old, p), show(new, p); name = p.replace("src/zucai/", "")
    key = (p, a, b); dup = key in seen; seen.add(key)
    if o is None or n is None: st, to = "取不到", None
    else:
        seg = o[a - 1:b]
        if n[a - 1:b] == seg: st, to = "没变", (a, b)
        else:
            hits = [k + 1 for k in range(len(n) - len(seg) + 1) if n[k:k + len(seg)] == seg]
            if len(hits) == 1: st, to = "挪了", (hits[0], hits[0] + len(seg) - 1)
            elif len(hits) > 1:
                near = min(hits, key=lambda h: abs(h - a)); st, to = f"挪了（同文 {len(hits)} 处，取最近的）", (near, near + len(seg) - 1)
            else:
                h = [k + 1 for k, x in enumerate(n) if x == seg[0] and x.strip()]; t = [k + 1 for k, x in enumerate(n) if x == seg[-1] and x.strip()]
                st, to = f"原文变了；头行在 {h[:3]}，尾行在 {t[:3]}；旧头行：{seg[0].strip()[:50]}", None
    if not dup: cnt[st.split("；")[0].split("（")[0]] += 1
    res.append(dict(c, status=st, to=to, dup=dup))
json.dump(res, open(outp, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print("行号段", len(res), "；不重复的", len(seen), dict(cnt))
for r in res:
    if r["status"] != "没变" and not r["dup"]: print(f"  单子第 {r['tl']} 行 {r['file'].replace('src/zucai/', '')} {r['a']}–{r['b']} → {r['to'] and f'{r['to'][0]}–{r['to'][1]}'} {r['status'][:110]}")
