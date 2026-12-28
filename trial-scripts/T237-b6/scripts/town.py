"""同城两支（名字第一个词一样、编号不同）用过同一个主场的：多半有几场记到了另一支头上。只读。
用法：python3 -I town.py <venues.jsonl> <rows.jsonl> <ref 的 pages.jsonl（借国家）>"""
import collections, json, re, sys, unicodedata
CT, LN = {}, {}
for l in open(sys.argv[3], encoding='utf-8'):
    r = json.loads(l); CT[r[1]] = r[3]; LN[r[1]] = r[2]
def nv(v):
    v = unicodedata.normalize('NFKD', v or '').encode('ascii', 'ignore').decode().lower(); v = re.sub(r'\(.*?\)', ' ', v)
    return ' '.join(w for w in re.sub(r'[^a-z0-9 ]', ' ', v).split() if w not in ('the', 'stadium', 'stade', 'estadio', 'municipal', 'stadion', 'arena', 'ground', 'park', 'de', 'do', 'da', 'del', 'field', 'ip', 'road', 'lane', '1', '2'))
H = collections.defaultdict(collections.Counter); EX = collections.defaultdict(list); NM = collections.defaultdict(collections.Counter); seen = set()
def add(i, n, ct, v, row):
    NM[ct, i][n] += 1; k = nv(v)
    if k: H[ct, i][k] += 1; EX[ct, i, k].append(row)
for l in open(sys.argv[1], encoding='utf-8'):
    r = json.loads(l); seen.add(r[0])
    if CT.get(r[1]) in (None, 'World'): continue
    add(r[5], r[6], CT[r[1]], r[9], (r[4][:10], LN[r[1]], r[2], r[3], r[0]))
for l in open(sys.argv[2], encoding='utf-8'):
    r = json.loads(l)
    if r[0] in seen or r[2] in (None, 'World') or re.search(r'women|femen|femin|frauen|u1\d|u2\d|youth|junior|reserve|primavera|juniores', r[3].lower()): continue
    add(r[7], r[8], r[2], r[11], (r[6][:10], '探' + r[3], r[4], r[5], r[0]))
def tok(n):
    w = re.sub(r'[^a-z0-9 ]', ' ', unicodedata.normalize('NFKD', n).encode('ascii', 'ignore').decode().lower()).split()
    return {x for x in w if len(x) >= 4 and x not in ('town', 'city', 'united', 'club', 'sport', 'sporting', 'athletic', 'rovers', 'football', 'atletico', 'real', 'union', 'racing', 'deportivo', 'saint', 'north', 'south', 'west', 'east', 'reserves', 'football', 'olympique', 'stade', 'entente', 'avenir', 'jeunesse')}
by = collections.defaultdict(set)
for (ct, i), c in H.items():
    for g in c: by[ct, g].add(i)
out = set()
for (ct, g), ids in by.items():
    ids = sorted(ids)
    for x in range(len(ids)):
        for y in range(x + 1, len(ids)):
            a, b = ids[x], ids[y]
            if tok(NM[ct, a].most_common(1)[0][0]) & tok(NM[ct, b].most_common(1)[0][0]): out.add((ct, a, b, g))
print('对', len(out))
for ct, a, b, g in sorted(out):
    na, nb = NM[ct, a].most_common(1)[0][0], NM[ct, b].most_common(1)[0][0]; ha, hb = H[ct, a], H[ct, b]
    if re.search(r'\b(ii|iii|b|u\d\d|res|2)\b', (na + ' ' + nb).lower()): continue
    # 一家在这个场很少、另一家主要在这个场
    for i, n, h, o, on, oh in ((a, na, ha, b, nb, hb), (b, nb, hb, a, na, ha)):
        if h[g] <= .5 * sum(h.values()) and oh[g] >= .4 * sum(oh.values()):
            print('%s %s %s 在「%s」%d/%d 场；%s %s 主要在这（%d/%d）｜' % (ct, i, n, g, h[g], sum(h.values()), o, on, oh[g], sum(oh.values())), '；'.join('%s %s %s %s %s' % e for e in EX[ct, i, g][:4]))
