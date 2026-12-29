"""往年伤停：接口目录说哪些联赛哪些季有；库里已经问过哪些季；还差几次请求。
用法：python3 -I inj.py <目录原件 apif-raw.json> <league_map.json> <stats_coverage.json>"""
import collections, json, sys
C = {r['league']['id']: r for r in json.load(open(sys.argv[1], encoding='utf-8'))['response']}
lm = json.load(open(sys.argv[2], encoding='utf-8'))['providers']['apif']; cov = json.load(open(sys.argv[3], encoding='utf-8'))
reg = {int(k): ((v.get('config') or {}).get('league') or k, v.get('mode')) for k, v in lm.items()}
done = collections.defaultdict(dict)
for r in cov['injuries']['rows']: done[r['league']][r['season']] = r['total_rows']
asked = collections.defaultdict(set)
for r in cov['rows']:
    if r['endpoint'] == 'injuries' and r['fetched']: asked[r['league']].add(r['season'])
yes, todo, never = {}, [], []
for lid, (zh, mode) in sorted(reg.items()):
    c = C.get(lid)
    if not c: continue
    ys = [s['year'] for s in c['seasons'] if s['year'] >= 2022 and (s['coverage'] or {}).get('injuries')]
    if ys: yes[zh] = ys
    else: never.append(zh)
    todo += [(zh, y) for y in ys if y not in done[zh] and y not in asked[zh]]
print('登记的赛事', len(reg), '目录说有伤停的', len(yes), '从来没有的', len(never))
print('有的：', '；'.join('%s %s' % (k, '、'.join(str(y)[2:] for y in v)) for k, v in yes.items()))
print('库里已有行的赛事季', sum(len(v) for v in done.values()), '行', sum(sum(v.values()) for v in done.values()), '；', '、'.join('%s %s' % (k, '/'.join(str(y)[2:] for y in sorted(v))) for k, v in done.items()))
print('还没问的赛事季（一季一次）', len(todo), '；', '、'.join('%s%s' % (a, str(b)[2:]) for a, b in todo))
print('从来没有的：', '、'.join(never))
