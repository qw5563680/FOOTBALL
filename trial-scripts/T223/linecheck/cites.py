"""列出 T223 单子里「文件 + 第 N 行」的引用，并把旧主干那几行的原文拿到新主干里找，报新行号。
用法：cites.py <单子> <旧主干目录> <新主干目录>（旧文件用 git show 取）"""
import re, subprocess, sys
ticket, repo, old, new = sys.argv[1:5]
T = open(ticket, encoding="utf-8").read().split("\n")
def show(rev, path):
    r = subprocess.run(["git", "-C", repo, "show", f"{rev}:{path}"], capture_output=True, text=True)
    return r.stdout.split("\n") if r.returncode == 0 else None
def find_path(name):
    r = subprocess.run(["git", "-C", repo, "ls-tree", "-r", "--name-only", new], capture_output=True, text=True).stdout.split("\n")
    c = [p for p in r if p.endswith("/" + name) or p == name]
    return c
seen = []
pat = re.compile(r"`([A-Za-z0-9_/\.]+\.(?:py|md|yml|json))`[^`\n]{0,40}?第 ([0-9]+)(?:[–-]([0-9]+))?(?:、([0-9]+)(?:[–-]([0-9]+))?)? 行")
for i, l in enumerate(T):
    for m in pat.finditer(l):
        name = m.group(1); rngs = [(m.group(2), m.group(3))]
        if m.group(4): rngs.append((m.group(4), m.group(5)))
        for a, b in rngs:
            seen.append((i + 1, name, int(a), int(b or a)))
print("引用", len(seen))
cache = {}
for tl, name, a, b in seen:
    ps = find_path(name) if "/" not in name or not name.startswith(("src/", "docs/", "tests/", ".github/")) else [name]
    ps = [p for p in ps if p]
    if len(ps) != 1:
        print(f"单子第{tl}行 {name} {a}-{b}: 路径 {ps[:3]}"); continue
    p = ps[0]
    o = cache.setdefault((old, p), show(old, p)); n = cache.setdefault((new, p), show(new, p))
    if o is None or n is None:
        print(f"单子第{tl}行 {p} {a}-{b}: 取不到"); continue
    seg = o[a - 1:b]
    if n[a - 1:b] == seg:
        st = "没变"
    else:
        hits = [k + 1 for k in range(len(n) - len(seg) + 1) if n[k:k + len(seg)] == seg]
        if hits:
            st = f"挪到 {hits[0]}-{hits[0] + len(seg) - 1}" + (f"（另有 {len(hits) - 1} 处同文）" if len(hits) > 1 else "")
        else:
            h1 = [k + 1 for k, x in enumerate(n) if x == seg[0] and x.strip()]
            st = f"原文变了；头一行在新主干第 {h1[:3]} 行" if h1 else "原文变了；头一行也找不到"
    print(f"单子第{tl}行 {p.replace('src/zucai/', '')} {a}-{b}: {st}")
