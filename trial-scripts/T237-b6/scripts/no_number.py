"""反过来查一遍：库里每一支正式球队（名字不是临时编号），接口编号认得了没有（主干对照表、全部草稿、库里自带的 apif 别名、索引行里挂过的编号）。认不得的列出来：踢过哪些赛事、多少场、最近一场。只读。
用法：python3 -I no_number.py <数据文件夹 d2> <api_football.json> <drafts 文件夹>"""
import collections, glob, json, sys
d, al, dr = sys.argv[1:4]; L = lambda n: (json.loads(l) for l in open(d + '/' + n, encoding='utf-8'))
T = {r[0]: (r[1], json.loads(r[2])) for r in L('teams.jsonl')}
num = collections.defaultdict(set)
def take(D):
    for lg, es in D.items():
        if isinstance(es, dict):
            for p, x in es.items():
                if isinstance(x, dict) and x.get('canonical') and p.isdigit() and x.get('status') in ('approved', 'proposed', 'auto_verified'): num[x['canonical']].add(int(p))
take(json.load(open(al, encoding='utf-8')))
for f in glob.glob(dr + '/**/entr*.json', recursive=True):
    D = json.load(open(f, encoding='utf-8'))
    if isinstance(D, dict): take(D)
for i, (n, a) in T.items():
    for x in a:
        if x.startswith('apif:') and ':team:' in x: num[n].add(int(x.rsplit(':', 1)[1]))
C = collections.defaultdict(collections.Counter); last = {}; src = collections.defaultdict(collections.Counter)
for r in L('matches.jsonl'):
    if r[7] == 'cancelled': continue
    for t in (r[3], r[4]): C[t][r[2]] += 1; last[t] = max(last.get(t, ''), r[5][:10]); src[t][r[1]] += 1
out = [t for t, (n, a) in T.items() if ':team:' not in n and n not in num and C.get(t)]
print('正式球队', sum(':team:' not in n for n, _ in T.values()), '有比赛的', sum(':team:' not in T[t][0] for t in C), '没有编号的', len(out))
for t in sorted(out, key=lambda t: (-max(C[t].values()), t)): print(t, T[t][0], dict(C[t].most_common(5)), last[t], dict(src[t]), T[t][1][:3])
