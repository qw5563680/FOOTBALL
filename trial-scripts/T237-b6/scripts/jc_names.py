"""竞彩这一年（官网赛果页）印过的每一个队名简称：照项目自己的认名规矩（normalize_team、别名、sporttery.json），今天能不能认出库里的正式球队。认不出的，下回竞彩一卖就会另建一支没有历史的新队。
用法：PYTHONPATH=<仓库>/src python3 -B jc_names.py <jcres.json> <d2> <sold.json> <api_football.json> <drafts 文件夹> <out.json>（用项目的 normalize_team，断网跑）"""
import collections, glob, json, sys
from zucai.sources.teams import normalize_team
from zucai.sources.sporttery_aliases import approved_canonical, load_aliases
jp, d, sp, al, dr, outp = sys.argv[1:7]; J = lambda p: json.load(open(p, encoding='utf-8')); L = lambda n: (json.loads(l) for l in open(d + '/' + n, encoding='utf-8'))
rows = list(L('teams.jsonl')); T = {r[0]: r[1] for r in rows}; idx = collections.defaultdict(set); by = {r[1]: r[0] for r in rows}
for i, n, a in rows:
    idx[n.casefold()].add(i)
    for x in json.loads(a):
        try: idx[normalize_team(x).casefold()].add(i)
        except ValueError: pass
SJ = load_aliases(); R = J(jp); C = collections.defaultdict(collections.Counter); F = {}; ID = {}; last = {}
for r in R:
    for s in ('home', 'away'):
        n = r[s + 'Team']; C[n][r['leagueNameAbbr']] += 1; F[n] = r['all' + s.capitalize() + 'Team']; ID[n] = r[s + 'TeamId']; last[n] = max(last.get(n, ''), r['matchDate'])
sold = {o['jc']: o for o in J(sp)}; A = collections.defaultdict(set)
for D in [J(al)] + [J(f) for f in glob.glob(dr + '/**/entr*.json', recursive=True)]:
    if isinstance(D, dict):
        for es in D.values():
            if isinstance(es, dict):
                for p, x in es.items():
                    if isinstance(x, dict) and x.get('canonical') and x.get('status') in ('approved', 'auto_verified', 'proposed') and p.isdigit(): A[int(p)].add(x['canonical'])
out = []
for n in C:
    bad = []
    for lg in C[n]:
        look = approved_canonical(SJ, lg, n) or n; hit = idx.get(normalize_team(look).casefold(), set())
        if len(hit) != 1: bad.append(lg)
    if not bad: continue
    o = sold.get(ID[n]); p = o and o['pid']
    out.append(dict(short=n, full=F[n], jc_team_id=ID[n], leagues=dict(C[n]), bad=bad, last=last[n], pid=p, formal=sorted(A.get(p, ())) if p else []))
json.dump(out, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('印过的简称', len(C), '认不出的', len(out), '场次', sum(sum(x['leagues'].values()) for x in out)); W = collections.Counter()
for x in out:
    for lg, k in x['leagues'].items(): W[lg] += 1
print(dict(W.most_common()))
print([(x['short'], x['leagues'], x['pid'], x['formal']) for x in out if not x['pid']])
