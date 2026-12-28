"""把队名大单的草稿合成最后要装的两份：① 先装的「改名」小 PR，② 后装的 T237-3 大的那个（接口条目里还写着英文正式名的，一律换成改名以后的中文名）。只写草稿文件。
用法：python3 -I mk_final.py <drafts> <仓库> <d2> <out 文件夹>"""
import collections, glob, json, os, sys
dr, repo, d, out = sys.argv[1:]; J = lambda p: json.load(open(p, encoding='utf-8')); os.makedirs(out, exist_ok=True)
W = lambda f, x: open(f'{out}/{f}', 'w', encoding='utf-8').write(json.dumps(x, ensure_ascii=False, indent=2) + '\n')
fd = collections.defaultdict(dict); REN = {}
for p in (dr + '/zh50/fd_names_50.json', dr + '/c43/fd_names_5.json'):
    for lg, v in J(p).items():
        for en, e in v.items():
            assert en not in fd[lg]; fd[lg][en] = e; assert REN.setdefault(en, e['canonical']) == e['canonical'], en
main = J(repo + '/data/team_aliases/football_data_co_uk.json'); clash = [(lg, en, main[lg][en].get('status'), main[lg][en].get('canonical')) for lg, v in fd.items() for en in v if en in main.get(lg, {})]
W('1_football_data_co_uk_add.json', fd); print('① 改名：', len(REN), '家', sum(map(len, fd.values())), '条；主干里已经有占位条目的', clash)
adj = J(repo + '/data/model/league_adjustments.json'); hits = []
def walk(x, path):
    if isinstance(x, dict):
        for k, v in x.items(): x[k] = walk(v, path + [k])
    elif isinstance(x, list): x = [walk(v, path + [i]) for i, v in enumerate(x)]
    elif isinstance(x, str) and x in REN: hits.append(('/'.join(map(str, path)), x, REN[x])); return REN[x]
    return x
walk(adj, []); print('league_adjustments.json 里要换的', len(hits), hits); W('1_league_adjustments_changes.json', [dict(path=a, old=b, new=c) for a, b, c in hits])
api = J(repo + '/data/team_aliases/api_football.json'); change = [dict(league=lg, provider_team_id=q, name=e.get('name'), status=e.get('status'), old=e['canonical'], new=REN[e['canonical']]) for lg, v in api.items() for q, e in v.items() if isinstance(e, dict) and e.get('canonical') in REN]
W('2_api_football_change.json', change); print('② 主干接口条目里要跟着换中文的', len(change), collections.Counter(c['status'] for c in change), len({c['old'] for c in change}), '家')
add = collections.defaultdict(dict); src = {}; turned = 0
for p in sorted(glob.glob(dr + '/**/entr*.json', recursive=True)):
    if '/final/' in p: continue
    for lg, v in J(p).items():
        for q, e in v.items():
            assert q not in add[lg], (lg, q, p, src.get((lg, q))); src[lg, q] = p; e = dict(e)
            if e['canonical'] in REN: e['canonical'] = REN[e['canonical']]; turned += 1
            add[lg][q] = e
W('2_api_football_add.json', {k: dict(sorted(v.items(), key=lambda z: int(z[0]))) for k, v in sorted(add.items())})
byid = collections.defaultdict(set)
for lg, v in add.items():
    for q, e in v.items(): byid[q].add(e['canonical'])
for lg, v in api.items():
    for q, e in v.items():
        if isinstance(e, dict) and e.get('status') in ('approved', 'auto_verified'): byid[q].add(REN.get(e['canonical'], e['canonical']))
bad = {q: sorted(v) for q, v in byid.items() if len(v) > 1}; print('新条目', sum(map(len, add.values())), '条，', len(add), '个赛事；草稿里英文换中文', turned, '条；同一编号两个正式名', bad)
dec = [];
for p in sorted(glob.glob(dr + '/*/first_teams*.json')):
    if '/final/' not in p: dec += J(p)['decisions']
keys = collections.Counter(x['provider_team_id'] for x in dec); names = collections.Counter(x['canonical'] for x in dec); assert max(keys.values()) == 1 and max(names.values()) == 1
T = [json.loads(l) for l in open(d + '/teams.jsonl', encoding='utf-8')]; own = {t[1] for t in T} | set(REN.values()); assert not [n for n in names if n in own], [n for n in names if n in own]
for x in dec: assert add_ok(x) if False else any(x['provider_team_id'] in v and v[x['provider_team_id']]['canonical'] == x['canonical'] for v in add.values()), x['canonical']
W('2_first_teams.json', dict(version=1, decisions=dec)); han = lambda s: any('\u3400' <= c <= '\u9fff' for c in s)
print('建队', len(dec), '支，其中没有中文名的', [x['canonical'] for x in dec if not han(x['canonical'])])
formal = {t[1] for t in T if not t[1].startswith(('apif:team:', 'fdorg:team:'))}; left = sorted(n for n in formal if not han(n) and n not in REN); print('库里正式球队装完还是英文名的', len(left), left)
