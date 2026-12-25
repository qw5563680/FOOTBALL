"""T210-3 要改的文件（单子第 34 行反引号里的名字）和各开着的 PR 改的文件对一遍。用法：overlap.py <单子> <files 目录> <仓库> <提交>"""
import re, sys, os, subprocess
t = open(sys.argv[1], encoding="utf-8").read().split("\n")[33]
names = [n for n in re.findall(r"`([^`]+)`", t) if n.endswith(".py") or n.endswith(".md")]
tree = subprocess.run(["git", "-C", sys.argv[3], "ls-tree", "-r", "--name-only", sys.argv[4]], capture_output=True, text=True).stdout.split("\n")
full = {}
for n in names:
    hits = [f for f in tree if f == n or f.endswith("/" + n)]
    full[n] = hits
print("单子第 34 行的文件", len(names), "；找不到或不唯一的：", {n: h for n, h in full.items() if len(h) != 1})
want = {h[0] for h in full.values() if len(h) == 1}
for fn in sorted(os.listdir(sys.argv[2])):
    fs = {l.split("\t")[-1].strip() for l in open(os.path.join(sys.argv[2], fn), encoding="utf-8") if l.strip()}
    print(fn, len(fs), "撞：", sorted(want & fs))
