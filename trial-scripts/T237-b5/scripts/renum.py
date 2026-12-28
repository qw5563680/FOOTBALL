"""洲际赛里同一个英文名、两个接口编号的：是换过号（季错开），还是两家同名（同一季都有）。连同 845 页里的国内赛事、探路里的联赛一起列它们各在哪儿。
用法：python3 -I renum.py <venues.jsonl> <rows.jsonl 探路>"""
import collections, json, re, sys, unicodedata
V = [json.loads(l) for l in open(sys.argv[1], encoding='utf-8')]; R = [json.loads(l) for l in open(sys.argv[2], encoding='utf-8')]
INT = {3, 848, 531, 17, 18, 13, 16, 15, 1168, 2}; N = lambda s: re.sub(r'\b(fc|cf|sc|ac|afc|club|al)\b', '', re.sub(r'[^a-z0-9 ]', ' ', unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower())).replace(' ', '')
S = collections.defaultdict(lambda: collections.defaultdict(collections.Counter)); nm = {}
for v in V:
    for p, n in ((v[5], v[6]), (v[7], v[8])):
        nm.setdefault(p, n)
        if v[1] in INT: S[N(n)][p][(v[1], v[2])] += 1
C = collections.defaultdict(collections.Counter)
for r in R:
    for p in (r[7], r[9]): C[p][r[2]] += 1
D = collections.defaultdict(collections.Counter)
for v in V:
    if v[1] not in INT:
        for p in (v[5], v[7]): D[p][v[1]] += 1
for k, P in sorted(S.items()):
    if len(P) < 2: continue
    same = set.intersection(*({s for _, s in c} for c in P.values())) if len(P) == 2 else None
    print(k, '｜'.join(f"{p} {nm[p]} {dict(sorted(((f'{l}/{s}'), n) for (l, s), n in c.items()))} 国内库里 {dict(D[p].most_common(3))} 探路 {dict(C[p].most_common(2))}" for p, c in P.items()), '同一季都有' if same else '')
