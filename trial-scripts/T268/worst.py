"""哪些场让「主场不收」吃了大亏：按赛事加总 乙 减 壬10 的损失，再列最离谱的几场。用法：worst.py <目录>"""
import collections, glob, json, math, sys
P, Q, W = {}, {}, {}
for names, box in (("p", P), ("q", Q)):
    for path in glob.glob(f"{sys.argv[1]}/{names}[123].jsonl"):
        for l in open(path, encoding="utf-8"):
            r = json.loads(l)
            if "month" in r: W[r["month"], names] = r
            else: box[r["id"]] = r
def loss(p, real): return -math.log(max(1e-15, p["hda".index(real)]))
C = collections.defaultdict(lambda: [0, 0.0])
rows = []
for k, r in Q.items():
    d = loss(r["p"]["乙"], r["real"]) - loss(r["p"]["壬10"], r["real"]); C[r["league"]][0] += 1; C[r["league"]][1] += d; rows.append((loss(P[k]["p"]["甲"], r["real"]), d, r["league"], r["at"][:16], k, r["real"], [round(x * 100, 1) for x in P[k]["p"]["甲"]], [round(x * 100, 1) for x in r["p"]["乙"]], [round(x * 100, 1) for x in r["p"]["壬10"]]))
print("省得最多的赛事"); [print(" ", l, n, round(s, 2)) for l, (n, s) in sorted(C.items(), key=lambda x: -x[1][1])[:14]]
print("亏的"); [print(" ", l, n, round(s, 2)) for l, (n, s) in sorted(C.items(), key=lambda x: x[1][1])[:10]]
print("甲（现在的样子）最离谱的场：")
for x in sorted(rows, reverse=True)[:16]:
    m = x[3][:7]; h = W[m, "p"]["home"]["甲"].get(x[2]); print(" ", x[2], x[3], x[4], "真", x[5], "甲", x[6], "乙", x[7], "壬10", x[8], "当时主场倍数", h, "练的分量", W[m, "p"]["weight"].get(x[2]))
