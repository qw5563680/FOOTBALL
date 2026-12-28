"""拿官方赛果页对出来的「竞彩队 ↔ 接口编号」去核现有的对照表：同一支队，竞彩的简称在库里认到哪一行、接口编号在对照表里写的是哪一行，是不是同一行。另分好认不出的各是哪一种。
用法：PYTHONPATH=<仓库>/src python3 -B jc_cross.py <jc_ids.json> <d2> <api_football.json> <drafts 文件夹> <sold.json> <out.json>"""
import collections, glob, json, sys
from zucai.sources.teams import normalize_team
from zucai.sources.sporttery_aliases import approved_canonical, load_aliases
ip, d, al, dr, sp, outp = sys.argv[1:7]; J = lambda p: json.load(open(p, encoding='utf-8')); L = lambda n: (json.loads(l) for l in open(d + '/' + n, encoding='utf-8'))
rows = list(L('teams.jsonl')); T = {r[0]: r[1] for r in rows}; idx = collections.defaultdict(set)
for i, n, a in rows:
    idx[n.casefold()].add(i)
    for x in json.loads(a):
        try: idx[normalize_team(x).casefold()].add(i)
        except ValueError: pass
A = collections.defaultdict(lambda: collections.defaultdict(set)); SJ = load_aliases()
for tag, D in [('主干', J(al))] + [('草稿', J(f)) for f in glob.glob(dr + '/**/entr*.json', recursive=True)]:
    if isinstance(D, dict):
        for lg, es in D.items():
            if isinstance(es, dict):
                for p, x in es.items():
                    if isinstance(x, dict) and x.get('canonical') and x.get('status') in ('approved', 'auto_verified', 'proposed') and p.isdigit(): A[int(p)][x['canonical']].add((tag, lg))
by = {n: i for i, n in T.items()}; sold = {o['jc']: o['pid'] for o in J(sp) if o['pid']}; good = 0; wrong = []; miss = []
C = collections.defaultdict(collections.Counter)
for r in L('matches.jsonl'):
    if r[7] != 'cancelled':
        for t in (r[3], r[4]): C[t][r[2]] += 1
for o in J(ip):
    p = o['pid'] or sold.get(o['jc']); hit = set()
    for lg in o['leagues']:
        hit |= idx.get(normalize_team(approved_canonical(SJ, lg, o['short']) or o['short']).casefold(), set())
    want = {by[c] for c in A.get(p, {}) if c in by} if p else set()
    if hit and want:
        if hit == want: good += 1
        else: wrong.append((o['short'], o['leagues'], p, o['english'], [T[i] for i in hit], [T[i] for i in want]))
    elif not hit:
        tmp = by.get('apif:team:%s' % p); kind = '没对到编号' if not p else '正式名是别的写法' if want else '库里只有临时行' if tmp is not None else '库里没有这一行'
        miss.append(dict(o, pid=p, kind=kind, formal=[T[i] for i in want], row=tmp, stored=dict(C[tmp].most_common(6)) if tmp is not None else {}))
    else: wrong.append((o['short'], o['leagues'], p, o['english'], [T[i] for i in hit], '编号没登记'))
json.dump(miss, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('两边认到同一行', good, '｜认到两行或没登记', len(wrong)); [print('  ', *x) for x in wrong]
print('认不出的', len(miss), collections.Counter(x['kind'] for x in miss))
NAT = {'国际赛', '世界杯', '世预赛', '非洲杯', '亚洲杯23', '女亚洲杯', '亚运男足', '亚运女足', '欧国联'}
for k in ('正式名是别的写法', '库里没有这一行', '没对到编号'):
    print('==', k); [print('  ', x['short'], x['full'], x['leagues'], x['pid'], x['english'], x['formal']) for x in miss if x['kind'] == k]
print('== 库里只有临时行', collections.Counter('国家队' if set(x['leagues']) & NAT else '俱乐部' for x in miss if x['kind'] == '库里只有临时行'))
