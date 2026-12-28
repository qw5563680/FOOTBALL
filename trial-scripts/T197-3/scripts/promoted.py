"""在采的联赛里，这一季踢着、上一季却一场国内联赛都查不到的球队（多半是从没采的下一级升上来的）。按赛季数。
用法：python3 -I promoted.py <数据文件夹 names6/d2> <仓库 data 目录> <草稿条目，逗号隔开> <teams.json 探路> <summary.json 探路> [从哪季]"""
import collections, json, sys
d, cfg, drafts, tj, sj = sys.argv[1:6]; J = lambda p: json.load(open(p, encoding='utf-8')); L = lambda p: map(json.loads, open(p, encoding='utf-8'))
CAL = {'韩职', '韩职K2', '日职', '日乙', '瑞超', '瑞典超甲', '挪超', '挪甲', '芬超', '巴甲', '美职', '中超'}
cats = {v['league']: v['category'] for v in J(cfg + '/identity_categories.json')['competitions'].values()}
reg = J(cfg + '/league_map.json'); league = set('丹超 中超 德丙 葡甲 瑞典超甲 挪甲 韩职K2'.split())
for c in reg['competitions']:
    if c['master_fields']['赛事类型'] in ('欧洲联赛及升降级', '欧洲以外联赛及升降级') and '附加赛' not in c['project_name']: league.add(c['project_name'])
names = {}; pid = collections.defaultdict(set)
for i, n, al in L(d + '/teams.jsonl'):
    names[i] = n
    for x in (n, *json.loads(al)):
        if x.startswith('apif:') and ':team:' in x: pid[i].add(int(x.rsplit(':', 1)[1]))
by = {n: i for i, n in names.items()}
for D in [J(cfg + '/team_aliases/api_football.json')] + [J(p) for p in drafts.split(',') if p]:
    for e in D.values():
        for p, v in e.items():
            if isinstance(v, dict) and v.get('canonical') in by: pid[by[v['canonical']]].add(int(p))
root = {i: i for i in names}
def f(x):
    while root[x] != x: root[x] = root[root[x]]; x = root[x]
    return x
first = {}
for i in sorted(names, key=lambda i: (':' in names[i], i)):
    for p in pid[i]:
        if p in first: root[f(i)] = f(first[p])
        else: first[p] = i
allp = collections.defaultdict(set); best = {}
for i in names:
    allp[f(i)] |= pid[i]
    if f(i) not in best or (':' in best[f(i)] and ':' not in names[i]): best[f(i)] = names[i]
S = collections.defaultdict(set); early = {}
for r in L(d + '/matches.jsonl'):
    if r[2] not in league or r[7] == 'cancelled': continue
    y, m = int(r[5][:4]), int(r[5][5:7]); s = y if r[2] in CAL else (y if m >= 7 else y - 1)
    for t in (f(r[3]), f(r[4])): S[(r[2], s)].add(t)
played = collections.defaultdict(set)
for (l, s), T in S.items():
    for t in T: played[t].add((l, s))
W = collections.defaultdict(list)
for a in J(sj)['leagues']: W[a['league_id']] = a
T = J(tj)
since = int(sys.argv[6]) if len(sys.argv) > 6 else 2023
for l in sorted(league):
    row = []
    for s in range(since, 2028):
        if (l, s) not in S or (l, s - 1) not in S: continue
        gap = [t for t in S[(l, s)] if not any(y == s - 1 or (y == s and x in CAL and l not in CAL) for x, y in played[t])]
        row.append(f"{s}:{len(gap)}/{len(S[(l, s)])}" + ('（' + '、'.join(best[t] for t in gap) + '）' if s >= 2025 else ''))
    print(l, ' '.join(row))
print('\n上一季在、这一季不在的球队，现在在探路的哪个联赛（＝下一级是哪个）')
for l in sorted(league):
    ys = sorted(s for x, s in S if x == l and len(S[(l, s)]) >= 8)
    if len(ys) < 2: continue
    s = 2026 if 2026 in ys else ys[-1]; down = S.get((l, s - 1), set()) - S[(l, s)]; c = collections.defaultdict(list); no = []
    for t in down:
        hit = {a['league_id'] for p in allp[t] for a in T.get(str(p), ()) if W[a['league_id']]['type'] == 'League'}
        for h in hit: c[h].append(best[t])
        if not hit: no.append(best[t])
    if c: print(l, s, '；'.join(f"{W[h]['country']} {W[h]['name']}[{h}] {W[h]['season']}季 {W[h]['fixtures']}场：{'、'.join(v)}" for h, v in sorted(c.items(), key=lambda x: -len(x[1]))), '｜在采的联赛里或查不到', no)
