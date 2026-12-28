"""审查窗口 12-28 重数的 226 场（加时的球算进 90 分钟比分）：哪几项赛事、哪年、几场带着有正式名字的球队、库里有没有别的来源的同一场。只读存档文件。
用法：python3 -I c76_facts.py <c76.json> <d2>"""
import collections, datetime as dt, json, sys
C = json.load(open(sys.argv[1])); d = sys.argv[2]
L = lambda n: (json.loads(l) for l in open(d + '/' + n, encoding='utf-8'))
M = {r[0]: r for r in L('matches.jsonl')}; T = {r[0]: r[1] for r in L('teams.jsonl')}; R = {r[0]: r for r in L('results.jsonl')}
t = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00')); formal = lambda i: ':team:' not in T[i]
by = collections.defaultdict(list)
for r in M.values(): by[r[3], r[4]].append(r)
other = []; two = collections.Counter(); names = collections.Counter(); yr = collections.defaultdict(collections.Counter)
for k, (kind, old, new) in C.items():
    r = M['apif:' + k]; n = formal(r[3]) + formal(r[4]); two[kind if kind else '甲没', n] += 1; yr[kind][r[5][:4]] += 1
    for x in by[r[3], r[4]]:
        if x[1] != 'apif' and abs((t(x[5]) - t(r[5])).total_seconds()) <= 36 * 3600: other.append((k, x[0], R.get(x[0], [None] * 3)[1:3], old, new))
    if n:
        for i in r[3:5]:
            if formal(i): names[T[i]] += 1
print('几边有正式名字', sorted(two.items())); print('别的来源也有同一场', len(other), other[:20]); print('涉及正式球队', len(names), names.most_common(30)); print({k: dict(sorted(v.items())) for k, v in yr.items()})
print('有配对（counterpart）的', sum(1 for k in C if M['apif:' + k][10]))
for k in ('212855', '1651664', '128190', '208473'): print(k, M.get('apif:' + k), R.get('apif:' + k), [T[i] for i in M['apif:' + k][3:5]] if 'apif:' + k in M else '')
