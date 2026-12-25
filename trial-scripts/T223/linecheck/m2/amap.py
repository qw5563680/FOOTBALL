import sys
o = open(sys.argv[1], encoding="utf-8").read().split("\n"); n = open(sys.argv[2], encoding="utf-8").read().split("\n")
for a, b in ((768, 768), (789, 790)):
    seg = o[a - 1:b]; hits = [k + 1 for k in range(len(n) - len(seg) + 1) if n[k:k + len(seg)] == seg]
    print(a, b, "旧：", seg[0][:70], "→ 新主干在", [(h, h + len(seg) - 1) for h in hits])
print(len(o), len(n))
