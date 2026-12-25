# 改前改后的差：t218_diff.py <before.pkl> <after.pkl> <seasons.json> <arc>
import glob, json, pickle, sys
from collections import Counter
b, a, sj, arc = sys.argv[1:5]
(sb, fb), (sa, fa) = pickle.load(open(b, "rb")), pickle.load(open(a, "rb")); page = json.load(open(sj))
assert sb.keys() == sa.keys()
c = Counter(); w = Counter()
for m, (st, l, k, s0) in sb.items():
    s1 = sa[m][3]; p = page.get(m); p = p[1] if p else None
    c[(st, "改前" + ("对" if p and s0 == p else "错" if p and s0 else "认不出" if not s0 else "没原件"), "改后" + ("对" if p and s1 == p else "错" if p and s1 else "认不出" if not s1 else "没原件"))] += 1
    if p and s0 and s0 != p: w[(l, s0, p)] += 1
    if not p: assert s0 == s1, m
for k, v in sorted(c.items(), key=lambda x: -x[1]): print(v, k)
print("改前认错的", sum(w.values()), w.most_common(20))
new = {f: v for f, v in fa.items() if f not in fb}; gone = {f: v for f, v in fb.items() if f not in fa}
chg = {f: (fb[f], fa[f]) for f in fa.keys() & fb.keys() if fa[f] != fb[f]}
print("排队里多出来", len(new), "按赛季", sorted(Counter(v[1] for v in new.values()).items()), "主客队号齐的", sum(v[5] for v in new.values()))
print("  2023 起按赛事", Counter(v[2] for v in new.values() if v[1] >= 2023).most_common(30))
print("排队里少掉", len(gone), Counter((v[2], v[1]) for v in gone.values()), "少掉的例子", list(gone.items())[:2])
print("还在、赛季变了", len(chg), list(chg.items())[:5])
left = [m for m in sa if sa[m][3] is None]; print("改后还认不出", len(left), Counter((sa[m][1], sa[m][0]) for m in left), sorted((sa[m][2][:10], m) for m in left if sa[m][0] == "finished"))
# 少掉的、变了的以前问过没有
keys = set()
for f in glob.glob(arc + "/state/stats_backfill_cursor/apif-*.json"):
    d = json.load(open(f, encoding="utf-8")); keys |= {k.split(":")[4] for k in d.get("records", d) if len(k.split(":")) > 5}
print("少掉的里问过的", len(gone.keys() & keys), "变了的里问过的", len(chg.keys() & keys), "多出来的里问过的", len(new.keys() & keys))
