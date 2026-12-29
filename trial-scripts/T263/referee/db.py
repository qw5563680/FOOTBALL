"""库里的比赛（踢完的）有几场能补出裁判名字。用法：python3 -I db.py <pages.jsonl> <matches.jsonl> <apif_fixture_index.jsonl> <league_map.json> <从哪天起>"""
import collections, json, sys
P = {str(r[0]): r for r in (json.loads(l) for l in open(sys.argv[1], encoding='utf-8'))}
lm = json.load(open(sys.argv[4], encoding='utf-8'))['providers']['apif']
cup = {(v.get('config') or {}).get('league'): (v.get('config') or {}).get('scope') or (v.get('config') or {}).get('kind') for v in lm.values()}
ix = {}
for l in open(sys.argv[3], encoding='utf-8'):
    r = json.loads(l); ix.setdefault(r[3], str(r[0]))
since = sys.argv[5]; tot = collections.Counter(); have = collections.Counter(); nopage = collections.Counter(); src = collections.Counter()
for l in open(sys.argv[2], encoding='utf-8'):
    r = json.loads(l)
    if r[7] != 'finished' or r[5][:10] < since: continue
    n = r[0][5:] if r[0].startswith('apif:') else ix.get(r[0]); src[r[1], n is not None] += 1
    if n is None: continue
    tot[r[2]] += 1; p = P.get(n)
    if p is None: nopage[r[2]] += 1
    elif p[8]: have[r[2]] += 1
A, B, N = sum(tot.values()), sum(have.values()), sum(nopage.values())
print('来源／有没有接口编号', dict(src)); print('有接口编号的', A, '有名字', B, '%.1f%%' % (100 * B / A), '没有季页的', N)
rows = sorted(((tot[k] - have[k], tot[k], have[k], nopage[k], k) for k in tot), reverse=True)
print('缺得最多：', '；'.join('%s 缺 %d/%d（没季页 %d）' % (k, m, a, n) for m, a, b, n, k in rows[:24]))
print('有八成五以上的赛事', sum(1 for m, a, b, n, k in rows if b / a >= .85), '共', len(rows))
