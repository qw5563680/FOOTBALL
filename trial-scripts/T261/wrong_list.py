"""T237 补充五第 3 条、补充六第 6 条两张表：逐场在不在库、错的是哪一边、库里现在叫什么、状态。只读。
用法：python3 -I wrong_list.py <T237 单子> <d2> [out.json]"""
import collections, json, re, sys
t = open(sys.argv[1], encoding='utf-8').read().splitlines(); d = sys.argv[2]
L = lambda n: (json.loads(l) for l in open(d + '/' + n, encoding='utf-8'))
M = {r[0]: r for r in L('matches.jsonl')}; T = {r[0]: r for r in L('teams.jsonl')}; R = {r[0]: r for r in L('results.jsonl')}
a5 = next(i for i, l in enumerate(t) if l.startswith('3. **记错了、可是那个编号今天没有正式名字的')); b5 = next(i for i, l in enumerate(t) if l.startswith('4. **「改挂」那张单'))
a6 = next(i for i, l in enumerate(t) if l.startswith('6. **又查出 6 个记错的编号')); b6 = next(i for i, l in enumerate(t) if l.startswith('7. **要登记的排除改成'))
SPLIT = {'9852': None}; out = []
for lo, hi in ((a5, b5), (a6, b6)):
    for l in t[lo:hi]:
        c = [x.strip() for x in l.strip().strip('|').split('|')]
        if len(c) != 4 or c[0].startswith(('赛事', '---')): continue
        if c[0].startswith('9852'):
            for comp, ids in re.findall(r'(\S+?) \d+ 场（(.*?)）', c[1]): out += [(comp.lstrip('、'), '9852', i, c[2]) for i in re.findall(r'`(\d+)`', ids)]
            continue
        comp, num = re.match(r'([^／]+)／(\d+)', c[0]).groups()
        ids = re.findall(r'`(\d+)`', c[1]); out += [(comp, num, i, c[2]) for i in ids]
        if not ids: print('整段', c[0], c[1])
alias_of = lambda x: json.loads(T[x][2]) if isinstance(T[x][2], str) else T[x][2]
alias = collections.defaultdict(list)
for r in T.values():
    for x in json.loads(r[2]) if isinstance(r[2], str) else r[2]: alias[x].append(r[0])
# 2937：三届全部
for r in M.values():
    if r[1] == 'apif' and r[2] == '亚冠精英' and any(T[x][1] == 'apif:team:2937' or 'apif:亚冠精英:team:2937' in alias_of(x) for x in r[3:5]) and r[5][:4] in ('2017', '2018', '2019'): out.append(('亚冠精英', '2937', r[0].split(':')[1], '阿布扎比 Al Wahda'))
out.append(('美职', '1605', '128190', 'LAFC')); rows = []; miss = []; cnt = collections.Counter()
for comp, num, i, who in out:
    m = M.get('apif:' + i)
    if not m: miss.append(i); continue
    ids = alias[f'apif:{comp}:team:{num}'] + [x for x in m[3:5] if T[x][1] == 'apif:team:' + num]; side = [s for s, x in zip(('home', 'away'), m[3:5]) if x in ids]
    if len(side) != 1: print('哪一边没认出', comp, num, i); continue
    side = side[0]; rows.append(dict(match='apif:' + i, comp=m[2], num=num, side=side, name=T[m[3 if side == 'home' else 4]][1], who=who, status=m[7], kickoff=m[5], score=R.get('apif:' + i, [0, None, None])[1:3])); cnt[comp + '/' + num] += 1
print('条', len(out), '不在库', miss, '认出', len(rows), '场', len({r['match'] for r in rows})); print(dict(cnt)); print('状态', collections.Counter(r['status'] for r in rows)); print('一场两边', [k for k, n in collections.Counter(r['match'] for r in rows).items() if n > 1])
if len(sys.argv) > 3: json.dump(rows, open(sys.argv[3], 'w'), ensure_ascii=False, indent=0)
