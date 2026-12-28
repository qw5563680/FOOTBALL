"""草稿全装上以后，竞彩这一年印过的每一支队，程序认不认得、认到的是不是接口的那一支。照程序自己的认法（赛事别名 → 国家队备用写法 → 正式名或别名，按 normalize_team）。只读。
用法：PYTHONPATH=<仓库>/src python3 -B jc_after.py <jc_ids.json> <jcres.json> <d2> <仓库> <草稿文件夹> [空＝今天]"""
import collections, copy, glob, json, sys
from zucai.sources.teams import normalize_team
from zucai.sources.sporttery_aliases import approved_canonical, load_aliases
from zucai.national_team_scope import jc_national_competitions
from zucai import nations
ip, jp, d, repo, dr = sys.argv[1:6]; today = len(sys.argv) > 6
J = lambda p: json.load(open(p, encoding='utf-8')); L = lambda p: (json.loads(l) for l in open(p, encoding='utf-8')); N = lambda x: normalize_team(x).casefold()
rows = {t[0]: {t[1], *(t[2] if isinstance(t[2], list) else json.loads(t[2] or '[]'))} for t in L(d + '/teams.jsonl')}; name = {t[0]: t[1] for t in L(d + '/teams.jsonl')}
api = collections.defaultdict(set); al = J(repo + '/data/team_aliases/api_football.json'); jc = load_aliases(repo + '/data/team_aliases/sporttery.json')
for lg, v in al.items():
    for q, e in v.items():
        if isinstance(e, dict) and e.get('status') in ('approved', 'auto_verified'): api[q].add(e['canonical'])
doc = copy.deepcopy(nations.senior_approval_document()); sig = dict(status='approved', approved_by='qw5563680', approved_utc='2026-12-28T00:00:00Z', approval_pr='https://github.com/qw5563680/FOOTBALL/pull/567')
new = {}
if not today:
    first = {x: i for i, x in name.items()}
    for p in sorted(glob.glob(dr + '/zh50/fd_names_50.json') + glob.glob(dr + '/c43/fd_names_5.json')):
        for lg, v in J(p).items():
            for en, e in v.items():
                r = [first[normalize_team(en)]]; tgt = [i for i, x in name.items() if x == e['canonical']]
                if r[0] not in name: continue
                if tgt and tgt[0] != r[0]: rows[tgt[0]] |= rows.pop(r[0]); name.pop(r[0])
                elif not tgt: name[r[0]] = e['canonical']; rows[r[0]].add(e['canonical'])
    for p in glob.glob(dr + '/*/first_teams*.json'):
        for x in J(p)['decisions']:
            i = 'new:' + x['canonical']; assert not [k for k, v in rows.items() if N(x['canonical']) in map(N, v)], x['canonical']; rows[i] = {x['canonical']}; name[i] = x['canonical']; new[x['canonical']] = i
    for p in glob.glob(dr + '/**/entr*.json', recursive=True):
        for lg, v in J(p).items():
            for q, e in v.items(): api[q].add(e['canonical'])
    for e in J(dr + '/official/nations_official.json'): doc['senior_approvals'].append(dict(e, **sig))
    for lg, v in J(dr + '/jcalias/sporttery_add.json').items():
        for s, e in v.items(): jc.setdefault(lg, {})[s] = dict(e, status='approved')
nations.senior_approval_document = lambda: doc
ok, held = nations.senior_approval_records(); other = {n: e['canonical'] for e in ok.values() for n in e.get('other_jc_names', ())}
prov = {next(iter(x.split(':team:')[1:2])): i for i, x in name.items() if x.startswith('apif:team:')}
for q, e in ok.items():
    api[q].add(e['canonical'])
    if q in prov and e['canonical'] not in {name[i] for i in name}: name[prov[q]] = e['canonical']; rows[prov[q]].add(e['canonical'])
own = collections.defaultdict(set)
for i, v in rows.items():
    for x in v: own[N(x)].add(i)
LG = collections.defaultdict(collections.Counter)
for r in J(jp):
    for s in ('home', 'away'): LG[r[s + 'TeamId']][r['leagueNameAbbr']] += 1
res = collections.Counter(); out = []
for o in J(ip):
    for lg, n in LG[o['jc']].items():
        c = approved_canonical(jc, lg, o['short']) or (other.get(o['short']) if lg in jc_national_competitions() else None); hit = own.get(N(c or o['short']), set())
        want = {name[i] for i in hit}; q = str(o['pid']) if o['pid'] else None; formal = api.get(q, set()) if q else set()
        if not hit: k = '认不得：会新建一支空队'
        elif len(hit) > 1: k = '撞了两行'
        elif q is None: k = '认到一支正式队（接口编号没查到，没法对）'
        elif want & formal: k = '认到，和接口是同一支'
        elif formal: k = '认到，可和接口登记的不是同一支'
        else: k = '认到一支，接口编号还没登记'
        res[k] += 1
        if not k.startswith('认到，和'): out.append((k, lg, o['short'], o['full'], q, sorted(want), sorted(formal)))
import os
if os.environ.get('JC_OUT'): json.dump(out, open(os.environ['JC_OUT'], 'w', encoding='utf-8'), ensure_ascii=False)
print('（球队 × 赛事）', sum(res.values()), dict(res)); print('不同的球队', len(J(ip)))
for k in sorted({x[0] for x in out}):
    xs = [x for x in out if x[0] == k]; print('\n【%s】%d：' % (k, len(xs)), '；'.join('%s %s（%s）%s%s' % (x[1], x[2], x[4], '/'.join(x[5]), ' ≠ ' + '/'.join(x[6]) if x[6] and x[5] else '') for x in xs)[:3500])
