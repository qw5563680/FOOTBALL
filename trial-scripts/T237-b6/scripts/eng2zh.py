"""库里名字还是英文的正式球队里，官方印过中文名的：写哪个中文名、现有对照表里有多少条写着英文名要跟着改。只读。
用法：PYTHONPATH=<仓库>/src python3 -B eng2zh.py <仓库> <d2> <drafts> <hist_2004.json> <jc_missing.json> <out.json>"""
import collections, glob, json, re, sys
from zucai.sources.teams import normalize_team
repo, d, dr, hp, mp, outp = sys.argv[1:7]; J = lambda p: json.load(open(p, encoding='utf-8')); L = lambda n: (json.loads(l) for l in open(d + '/' + n, encoding='utf-8')); zh = re.compile('[一-鿿]')
R = {r[0]: (r[1], json.loads(r[2])) for r in L('teams.jsonl')}; T = {i: n for i, (n, a) in R.items()}; by = {n: i for i, n in T.items()}
own = collections.defaultdict(set)
for i, (n, a) in R.items():
    for x in (n, *a):
        try: own[normalize_team(x).casefold()].add(i)
        except ValueError: pass
num = collections.defaultdict(set)
for D in [J(repo + '/data/team_aliases/api_football.json')] + [J(f) for f in glob.glob(dr + '/**/entr*.json', recursive=True)]:
    if isinstance(D, dict):
        for es in D.values():
            if isinstance(es, dict):
                for p, x in es.items():
                    if isinstance(x, dict) and x.get('canonical') and x.get('status') in ('approved', 'auto_verified', 'proposed') and p.isdigit(): num[x['canonical']].add(int(p))
H = J(hp); pr = collections.defaultdict(list)
for k, v in H.items():
    for who, ms in v['evidence'].items(): pr[who].append((len(ms), k))
JC = {x['pid']: x for x in J(mp) if x['kind'] == '正式名是别的写法'}
fd = J(repo + '/data/team_aliases/football_data_co_uk.json'); fo = J(repo + '/data/team_aliases/football_data_org.json'); ap = J(repo + '/data/team_aliases/api_football.json')
five = J(dr + '/c43/fd_names_5.json'); done = {s: e['canonical'] for lg, es in five.items() for s, e in es.items()} if isinstance(five, dict) else {}
E = sorted((i for i, n in T.items() if ':team:' not in n and not zh.search(n)), key=lambda i: T[i]); src = collections.defaultdict(collections.Counter)
for r in L('matches.jsonl'):
    for t in (r[3], r[4]):
        if t in E: src[t][r[1], r[2]] += 1
out = []
for i in E:
    n = T[i]; ids = num.get(n, set()); c = sorted(pr.get(n, []) + [z for p in ids for z in pr.get('apif:team:%d' % p, [])], reverse=True); jc = next((JC[p] for p in ids if p in JC), None)
    name = normalize_team(jc['short']) if jc else normalize_team(c[0][1]) if c else done.get(n)
    use = {f: [(lg, k) for lg, es in D.items() if isinstance(es, dict) for k, x in es.items() if isinstance(x, dict) and x.get('canonical') == n] for f, D in (('接口', ap), ('fd', fd), ('fdorg', fo))}
    clash = [T[x] for x in own.get(name.casefold(), ()) if x != i] if name else []
    out.append(dict(row=i, english=n, ids=sorted(ids), name=name, jc=jc and (jc['short'], jc['full']), printed=c[:3], use=use, fd_leagues=sorted({lg for (s, lg) in src[i] if s == 'fd'}), sources={'%s %s' % k: v for k, v in src[i].items()}, clash=clash, already=done.get(n)))
json.dump(out, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('英文名', len(out), '有官方中文名', sum(bool(o['name']) and not o['already'] for o in out), '已在 5 个里', sum(bool(o['already']) for o in out), '没有', [o['english'] for o in out if not o['name']])
print('撞名', [(o['english'], o['name'], o['clash']) for o in out if o['clash']])
print('要跟着改的现有条目', {f: sum(len(o['use'][f]) for o in out if o['name'] and not o['already']) for f in ('接口', 'fd', 'fdorg')}); print('没有 fd 比赛的行', [(o['english'], o['sources']) for o in out if o['name'] and not o['fd_leagues']])
print('；'.join('%s→%s%s' % (o['english'], o['name'], '（竞彩）' if o['jc'] else '') for o in out if o['name'] and not o['already']))
