"""裁判那一栏：按开球年份、按赛事数有几场有名字。用法：python3 -I count.py <pages.jsonl> <league_map.json> [从哪年起]"""
import collections, json, sys
P = [json.loads(l) for l in open(sys.argv[1], encoding='utf-8')]
lm = json.load(open(sys.argv[2], encoding='utf-8'))['providers']['apif']; zh = {}
for k, v in lm.items(): zh[int(k)] = v.get('mode'), (v.get('config') or {}).get('league') or k
since = sys.argv[3] if len(sys.argv) > 3 else '2022'
DONE = {'FT', 'AET', 'PEN'}
fin = [r for r in P if r[7] in DONE]
print('全部页', len(P), '踢完的', len(fin), '有名字', sum(1 for r in fin if r[8]))
y = collections.defaultdict(lambda: [0, 0])
for r in fin: y[r[6][:4]][0] += 1; y[r[6][:4]][1] += bool(r[8])
print(' '.join('%s:%d/%d=%.0f%%' % (k, b, a, 100 * b / a) for k, (a, b) in sorted(y.items())))
L = collections.defaultdict(lambda: [0, 0])
for r in fin:
    if r[6][:4] >= since: L[r[1]][0] += 1; L[r[1]][1] += bool(r[8])
T = [sum(v[0] for v in L.values()), sum(v[1] for v in L.values())]
print('自', since, '起踢完', T[0], '有名字', T[1], '%.1f%%' % (100 * T[1] / T[0]), '赛事', len(L))
rows = sorted(((a - b, a, b, k) for k, (a, b) in L.items()), reverse=True)
for miss, a, b, k in rows[:22]: print('  缺 %d／%d（有 %.0f%%） %s %s' % (miss, a, 100 * b / a, k, zh.get(k, ('?', '?'))[1]))
print('比例不到一半的：', '、'.join('%s %d/%d' % (zh.get(k, ('?', '?'))[1], b, a) for miss, a, b, k in sorted(rows, key=lambda x: x[2] / x[1]) if b / a < .5))
