"""英冠、法乙、巴甲 2023 赛季起出场过、现在不在的球队里，哪些编号今天还不能用（没有「不限赛事」的批准，也没有本联赛的批准或草稿）。只读。
用法：python3 -I older_need.py <数据文件夹 d2> <api_football.json> <drafts 文件夹>"""
import collections, glob, json, sys
d, al, dr = sys.argv[1:4]; L = lambda n: (json.loads(l) for l in open(d + '/' + n, encoding='utf-8')); J = lambda p: json.load(open(p, encoding='utf-8'))
T = {r[0]: r[1] for r in L('teams.jsonl')}; A = J(al); OK = ('approved', 'auto_verified')
free = {}; num = collections.defaultdict(lambda: collections.defaultdict(list)); here = collections.defaultdict(set)
def take(D, tag, formal):
    for lg, es in D.items():
        if not isinstance(es, dict): continue
        for p, x in es.items():
            if not (isinstance(x, dict) and x.get('canonical') and p.isdigit()): continue
            if formal and x.get('status') not in OK: continue
            num[x['canonical']][p].append((tag, lg, 'binding_scope' in x)); here[lg].add(p)
            if formal and 'binding_scope' not in x: free[p] = x['canonical']
take(A, '主干', True)
for f in glob.glob(dr + '/**/entr*.json', recursive=True):
    D = J(f)
    if isinstance(D, dict): take(D, '草稿 ' + f[len(dr) + 1:], False)
S = collections.defaultdict(set)
for r in L('matches.jsonl'):
    if r[2] in ('英冠', '法乙', '巴甲') and r[7] != 'cancelled':
        y, m = int(r[5][:4]), int(r[5][5:7]); s = y if r[2] == '巴甲' or m >= 7 else y - 1
        if s >= 2023: S[r[2], r[3]].add(s); S[r[2], r[4]].add(s)
need = []
for (lg, t), ss in sorted(S.items()):
    n = T[t]; ids = num.get(n, {}); assert len(ids) <= 1, (n, ids)
    p = next(iter(ids), None); cur = 2026 in ss
    if p in free or p in here[lg]: continue
    need.append((lg, n, p, sorted(ss), cur, ids.get(p)))
for x in need: print(*x)
print(len(S), len(need), collections.Counter((x[0], x[4]) for x in need))
