"""T210-3 单子里每一处「第 N 行」：找出它指的文件（旧主干里），把（单子行、文件、起、止）列出来。
认法：前面最近的反引号名字——带 .py 的按文件名尾巴找；「模块.函数」按模块找；光函数名的，在旧主干里找 def，取行号落在函数附近的那个文件。
认不出的打「？」，手工补在 OVERRIDE 里。用法：cites.py <仓库> <旧提交> <单子路径> <out.json>"""
import re, subprocess, sys, json
repo, old, ticket, outp = sys.argv[1:5]
git = lambda *a: subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True).stdout
files = [f for f in git("ls-tree", "-r", "--name-only", old).split("\n") if f.startswith("src/zucai/") and f.endswith(".py")]
src = {f: git("show", f"{old}:{f}").split("\n") for f in files}
def by_suffix(name):
    hits = [f for f in files if f.endswith("/" + name)]
    return hits
def by_def(fn, a):
    hits = []
    for f, L in src.items():
        for k, x in enumerate(L, 1):
            if re.match(rf"\s*(?:def|class) {re.escape(fn)}\b", x) and k - 3 <= a <= k + 260: hits.append(f)
    return sorted(set(hits))
OVERRIDE = {}   # (单子行, 第几个) -> 文件
try: OVERRIDE = {tuple(map(int, k.split(","))): v for k, v in json.load(open(outp + ".override", encoding="utf-8")).items()}
except FileNotFoundError: pass
L = open(ticket, encoding="utf-8").read().split("\n")
out = []; bad = 0
for j, l in enumerate(L, 1):
    for n, m in enumerate(re.finditer(r"第 ?([0-9]+(?:[–-][0-9]+)?(?:、[0-9]+(?:[–-][0-9]+)?)*) ?行", l)):
        ids = re.findall(r"`([^`]+)`", l[:m.start()]); name = ids[-1] if ids else ""
        ranges = [tuple(int(x) for x in re.split("[–-]", r)) for r in m.group(1).split("、")]
        ranges = [(r[0], r[-1]) for r in ranges]
        f = OVERRIDE.get((j, n)); how = "手工"
        if not f:
            if name.endswith(".py"): c = by_suffix(name); how = "文件名"
            elif "." in name and re.fullmatch(r"[A-Za-z_][\w.]*", name):
                mod, fn = name.rsplit(".", 1); c = [x for x in by_suffix(mod + ".py") if x in by_def(fn, ranges[0][0])] or by_suffix(mod + ".py"); how = "模块.函数"
            elif re.fullmatch(r"[A-Za-z_]\w*", name): c = by_def(name, ranges[0][0]) or by_suffix(name + ".py"); how = "函数名"
            else: c = []
            f = c[0] if len(c) == 1 else None
            if f is None: how = f"？候选 {c[:4]}"; bad += 1
        for a, b in ranges: out.append(dict(tl=j, n=n, name=name, file=f, a=a, b=b, how=how))
json.dump(out, open(outp, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print("行号段", len(out), "；没认出的", bad)
for o in out:
    if o["file"] is None: print("  ？", o["tl"], o["n"], o["name"], o["a"], o["b"], o["how"])
