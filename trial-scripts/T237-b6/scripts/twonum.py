"""接口把同一支队编成两个号的：同一个国家、英文名归一以后一样、编号不同的组。每个编号印：哪些赛事哪几季、场数、主场城市／球场、最早最晚。只读。
用法：python3 -I twonum.py <venues.jsonl> <探路 rows.jsonl> <ref 的 pages.jsonl（借国家）> <out.json>"""
import collections, json, re, sys, unicodedata
V = [json.loads(l) for l in open(sys.argv[1], encoding='utf-8')]; Q = [json.loads(l) for l in open(sys.argv[2], encoding='utf-8')]
CT = {}; LN = {}
for l in open(sys.argv[3], encoding='utf-8'):
    r = json.loads(l); CT[r[1]] = r[3]; LN[r[1]] = r[2]
def norm(n):
    n = unicodedata.normalize('NFKD', n).encode('ascii', 'ignore').decode().lower(); n = re.sub(r'[^a-z0-9 ]', ' ', n)
    w = [x for x in n.split() if x not in ('fc', 'cf', 'afc', 'sc', 'ac', 'cd', 'ud', 'club', 'if', 'fk', 'ff', 'bk', 'il', 'sk', 'the', 'de', 'cp', 'ca', 'as', 'ss', 'us')]
    return ' '.join(w)
class C:
    def __init__(s): s.names = collections.Counter(); s.seas = collections.defaultdict(set); s.home = collections.Counter(); s.n = 0; s.lo = '9'; s.hi = ''
T = collections.defaultdict(C)
def add(lg, name, country, season, date, tid, tname, venue, city, home):
    c = T[tid, country]; c.names[tname] += 1; c.seas[name].add(season); c.n += 1; c.lo = min(c.lo, date[:10]); c.hi = max(c.hi, date[:10])
    if home and (venue or city): c.home[(venue or '?') + '｜' + (city or '?')] += 1
seen = set()
for r in V:
    if CT.get(r[1]) in (None, 'World'): continue
    seen.add(r[0])
    for i, n, h in ((r[5], r[6], 1), (r[7], r[8], 0)): add(r[1], LN[r[1]], CT[r[1]], r[2], r[4], i, n, r[9], r[10], h)
for r in Q:
    if r[0] in seen or r[2] in (None, 'World'): continue
    if re.search(r'women|femen|feminin|frauen|u1\d|u2\d|youth|junior|reserve|primavera', (r[3] or '').lower()): continue
    for i, n, h in ((r[7], r[8], 1), (r[9], r[10], 0)): add(r[1], '探路 ' + r[3], r[2], r[4], r[6], i, n, r[11], r[12], h)
G = collections.defaultdict(set)
for (i, ct), c in T.items():
    for n in c.names:
        k = norm(n)
        if k: G[ct, k].add(i)
out = []
for (ct, k), ids in G.items():
    if len(ids) > 1: out.append(dict(country=ct, name=k, ids=[dict(id=i, names=dict(T[i, ct].names.most_common(3)), n=T[i, ct].n, first=T[i, ct].lo, last=T[i, ct].hi, seasons={a: sorted(b) for a, b in T[i, ct].seas.items()}, home=T[i, ct].home.most_common(3)) for i in sorted(ids)]))
out.sort(key=lambda o: (o['country'], o['name'])); json.dump(out, open(sys.argv[4], 'w', encoding='utf-8'), ensure_ascii=False, indent=1); print('组', len(out))
