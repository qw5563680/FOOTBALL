"""T237 补充五第 2、3 条、补充六第 6 条两张表里「记错队」的比赛：在不在库、哪年、真正踢球的那支队在库里有没有、装完大单有没有正式名。只读存档文件。
用法：python3 -I misfiled.py <d2> <试装过「全部」的仓库副本> <T237 单子>"""
import collections, json, re, sys
d, x, tk = sys.argv[1:4]
L = lambda n: (json.loads(l) for l in open(d + '/' + n, encoding='utf-8'))
M = {r[0]: r for r in L('matches.jsonl')}; T = {r[0]: r for r in L('teams.jsonl')}; prov = {r[1][10:]: r[0] for r in T.values() if r[1].startswith('apif:team:')}
A = json.load(open(x + '/data/team_aliases/api_football.json', encoding='utf-8')); name = collections.defaultdict(set)
for lg, v in A.items():
    if isinstance(v, dict):
        for q, e in v.items():
            if isinstance(e, dict) and e.get('status') in ('approved', 'auto_verified') and e.get('canonical'): name[q].add(e['canonical'])
played = collections.Counter(); last = {}
for r in M.values():
    for t in r[3:5]: played[t] += 1; last[t] = max(last.get(t, ''), r[5][:10])
rows = []
for l in open(tk, encoding='utf-8'):
    c = [z.strip() for z in l.strip().strip('|').split(' | ')] if l.lstrip().startswith('| ') else []
    if len(c) < 3 or not re.search(r'／\d+|^9852$', c[0]): continue
    ids = re.findall(r'`(\d{5,7})`', c[1])
    if not ids and '见补充一' not in c[1]: continue
    rows.append((c[0], ids, c[2], c[3] if len(c) > 3 else ''))
tot = 0; seen = set()
for who, ids, real, other in rows:
    q = re.search(r'\d{3,5}', other); q = q[0] if q else None
    inn = [i for i in ids if 'apif:' + i in M]; new = [i for i in ids if i not in seen]; seen |= set(ids); tot += len(new)
    print(who[:30], '| 场', len(ids), '在库', len(inn), '年', sorted({M['apif:' + i][5][:4] for i in inn}), '| 真', real[:26], '号', q, '| 库里行', prov.get(q), '场', played.get(prov.get(q), 0), last.get(prov.get(q)), '| 装完正式名', sorted(name.get(q, [])))
print('列了', len(rows), '行', tot, '场')
