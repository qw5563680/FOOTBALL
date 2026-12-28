"""国内赛事里的编号，本季在别的国家踢联赛（一个编号两家用）。拿存档季页（国内联赛、杯赛）对探路页（各国联赛、杯赛）。只读。
用法：python3 -I natcup.py <venues.jsonl> <rows.jsonl> <ref 的 pages.jsonl（借国家）>"""
import collections, json, sys
CT, LN = {}, {}
for l in open(sys.argv[3], encoding='utf-8'):
    r = json.loads(l); CT[r[1]] = r[3]; LN[r[1]] = r[2]
A = collections.defaultdict(list); N = collections.defaultdict(collections.Counter)      # (编号, 国家) → 比赛
def add(i, n, ct, row): A[i, ct].append(row); N[i, ct][n] += 1
seen = set()
for l in open(sys.argv[1], encoding='utf-8'):
    r = json.loads(l); ct = CT.get(r[1]); seen.add(r[0])
    if ct in (None, 'World'): continue
    for i, n in ((r[5], r[6]), (r[7], r[8])): add(i, n, ct, ('季页', LN[r[1]], r[2], r[4][:10], r[0]))
for l in open(sys.argv[2], encoding='utf-8'):
    r = json.loads(l)
    if r[0] in seen or r[2] in (None, 'World'): continue
    for i, n in ((r[7], r[8]), (r[9], r[10])): add(i, n, r[2], ('探路', r[3], r[4], r[6][:10], r[0]))
by = collections.defaultdict(set)
for i, ct in A: by[i].add(ct)
OK = [{'England', 'Wales'}, {'France', 'Monaco'}, {'Switzerland', 'Liechtenstein'}, {'USA', 'Canada'}, {'Australia', 'New-Zealand'}, {'Ireland', 'Northern-Ireland'}, {'Italy', 'San-Marino'}, {'Spain', 'Andorra'}, {'Spain', 'Gibraltar'}, {'Singapore', 'Brunei'}, {'Malaysia', 'Brunei'}]
out = [(i, sorted(c)) for i, c in by.items() if len(c) > 1 and not any(c <= o for o in OK)]
print('一个编号出现在两个国家的国内赛事里：', len(out))
for i, cs in sorted(out):
    print('##', i, ' ｜ '.join('%s %s：%d 场 %s–%s（%s）' % (c, '／'.join(n for n, _ in N[i, c].most_common(2)), len(A[i, c]), min(x[3] for x in A[i, c]), max(x[3] for x in A[i, c]), '、'.join(sorted({x[0][0] + x[1] for x in A[i, c]}))[:70]) for c in cs))
