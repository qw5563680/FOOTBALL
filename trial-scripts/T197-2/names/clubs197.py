"""T197-2 两批 241 个赛事里，编号已经有正式名字的球队（赛事×编号）。只读：探路的当季球队表、大单试装过「全部」的仓库副本、球队表。
用法：python3 -I clubs197.py <run589/teams.json> <batch.json> <试装过「全部」的仓库副本> <d2> <out.json>"""
import collections, json, sys
tj, bj, x, d, out = sys.argv[1:6]
O = lambda p: json.load(open(p, encoding='utf-8'))
teams = O(tj); B = {b['code']: b for b in O(bj)}; A = O(x + '/data/team_aliases/api_football.json')
via = collections.defaultdict(lambda: collections.defaultdict(list)); eng = collections.defaultdict(set)
for lg, v in A.items():
    if not isinstance(v, dict): continue
    for q, e in v.items():
        if isinstance(e, dict) and e.get('status') in ('approved', 'auto_verified') and e.get('canonical'): via[q][e['canonical']].append(lg); eng[q].add(e.get('name') or '')
db = {}
for l in open(d + '/teams.jsonl', encoding='utf-8'):
    i, n, a = json.loads(l)[:3]; a = json.loads(a) if isinstance(a, str) else (a or [])
    if ':team:' in n: continue
    for s in a:
        if s.startswith('apif:') and ':team:' in s: db.setdefault(s.rsplit(':', 1)[1], {}).setdefault(n, []).append(s.split(':')[1])
rows = []; both = []
for q, rs in teams.items():
    for r in rs:
        if r['league_id'] not in B: continue
        b = B[r['league_id']]; nm = dict(via.get(q, {}))
        if len(nm) > 1: both.append((q, nm))
        if nm: rows.append(dict(code=b['code'], comp=b['name'], country=b['country'], kind=b['kind'], batch=b['batch'], number=q, canonical=sorted(nm), via=sorted({z for v in nm.values() for z in v}), eng=sorted(eng[q]), matches=r['matches'], season=r['season']))
        elif q in db: rows.append(dict(code=b['code'], comp=b['name'], country=b['country'], kind=b['kind'], batch=b['batch'], number=q, canonical=sorted(db[q]), via=['库:' + z for v in db[q].values() for z in v], eng=[], matches=r['matches'], season=r['season']))
json.dump(rows, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
c = {r['number'] for r in rows}
print('组', len(rows), '支', len(c), '第一批', len({r['number'] for r in rows if r['batch'] == 1}), '第二批', len({r['number'] for r in rows if r['batch'] == 2}), '只在库里有的', sum(1 for r in rows if r['via'][0].startswith('库:')))
print('一个编号两个名字', both[:5]); print('一支名字两个编号', [(k, sorted(v)) for k, v in __import__('itertools').groupby([]) ][:1])
nn = collections.defaultdict(set)
for r in rows: nn[r['canonical'][0]].add(r['number'])
print('同名两号', {k: sorted(v) for k, v in nn.items() if len(v) > 1}); lands = collections.defaultdict(set)
for r in rows: lands[r['number']].add(r['country'])
print('跨国', {(k, tuple(sorted(next(r['canonical'] for r in rows if r['number'] == k)))): sorted(v) for k, v in lands.items() if len(v) > 1})
