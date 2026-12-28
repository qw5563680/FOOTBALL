"""英足总杯：一支队每一季从哪一轮进来；同一季里又在更晚的一轮「重新进来」的（前一次出场已经输球出局）；和前后两季比早了三轮以上的。只读。
用法：python3 -I fa_entry.py <venues.jsonl>"""
import collections, json, re, sys
V = [r for r in (json.loads(l) for l in open(sys.argv[1], encoding='utf-8')) if r[1] == 45]
def rk(s):
    s = s.lower()
    for k, v in (('extra prel', 0), ('preliminary', 1), ('1st round q', 2), ('2nd round q', 3), ('3rd round q', 4), ('4th round q', 5)):
        if k in s: return v
    m = re.match(r'(\d)\w\w round', s); return 5 + int(m[1]) if m else 12
S = collections.defaultdict(list); NM = {}
for r in V:
    for i, n, o in ((r[5], r[6], r[7]), (r[7], r[8], r[5])): S[i, r[2]].append((rk(r[3]), r[4][:10], r)); NM[i] = n
E = collections.defaultdict(dict)
for (i, y), ms in S.items(): E[i][y] = min(m[0] for m in ms)
out = 0
for i, ys in sorted(E.items()):
    for y, k in sorted(ys.items()):
        near = [ys[z] for z in ys if z != y and abs(z - y) <= 3]
        if near and k <= 1 and min(near) - k >= 2: out += 1; print('早', i, NM[i], y, '第', k, '轮起；前后三年', {z: ys[z] for z in sorted(ys) if abs(z - y) <= 3}, [m[2][0] for m in sorted(S[i, y])][:3])
print('早进来的', out)
# 输了还接着踢：某一轮（含重赛）输掉以后，同一季又在后面的轮次出场
n = 0
for (i, y), ms in sorted(S.items()):
    byr = collections.defaultdict(list)
    for k, d, r in ms: byr[k].append((d, r))
    ks = sorted(byr)
    for a, b in zip(ks, ks[1:]):
        last = max(byr[a], key=lambda x: x[0])[1]
        if last[11] in ('FT', 'AET', 'PEN') and last[12] is not None:
            me, op = (last[12], last[13]) if last[5] == i else (last[13], last[12])
            if last[11] != 'PEN' and me < op: n += 1; print('输了又出场', i, NM[i], y, '第', a, '轮', last[0], last[6], last[12], last[13], last[8], '→ 第', b, '轮', [x[1][0] for x in byr[b]][:2])
        if b - a > 1: n += 1; print('跳了轮', i, NM[i], y, a, '→', b, [x[1][0] for x in byr[a]][-1:], [x[1][0] for x in byr[b]][:1])
print('输了又出场、跳轮', n)
