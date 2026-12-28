"""T237-3：中文正式名早就有（football-data 的对照批过）、接口编号却没人登记的 6 支，批准条目草稿。`no_number.py` 反过来查出来的：库里 660 支踢过比赛的正式球队，只有这 6 支（和 football-data 另写英文名的 5 支）没有接口编号。
证据：接口存档里它的主场就是这家的主场；football-data 有它的联赛季，接口有它的联赛季（存档页＋探路的本季页），没有一季两边都有，掉级那一年正好接上；两份身份合起来没有隔不到 48 小时的两场；公开赛季页写着它那一季踢哪级、主场是哪座。
用法：python3 -I mk6.py <数据文件夹 d2> <venues.jsonl> <探路 rows.jsonl> <数据提交号> <out.json>"""
import collections, datetime as dt, hashlib, importlib.util, json, os, re, sys
here = os.path.dirname(os.path.abspath(__file__)); spec = importlib.util.spec_from_file_location('sources', os.path.join(here, 'sources.py')); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
d, vp, rp, commit, outp = sys.argv[1:6]; L = lambda p: (json.loads(l) for l in open(p, encoding='utf-8')); sha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()
CH = '2025–26_EFL_Championship'; L2 = '2024–25_Ligue_2'; BR = '2025_Campeonato_Brasileiro_Série_A'
P = {   # 接口编号: (正式名, football-data 写法, 公开页, 页里认这家的字, 主场的字, 主场怎么写, 存档里主场的正则)
    154: ('福塔雷萨', 'Fortaleza', BR, 'Fortaleza Esporte Clube', 'Castelão', 'Castelão（正式名 Governador Plácido Castelo；和塞阿拉合用）', r'Castel'),
    129: ('塞阿拉', 'Ceara', BR, 'Ceará Sporting Club', 'Castelão', 'Castelão（正式名 Governador Plácido Castelo；和福塔雷萨合用）', r'Castel'),
    152: ('尤文图德', 'Juventude', BR, 'Esporte Clube Juventude', 'Alfredo Jaconi', 'Estádio Alfredo Jaconi（南卡希亚斯）', r'Jaconi'),
    87: ('亚眠', 'Amiens', L2, 'Amiens SC', 'Licorne', 'Stade de la Licorne', r'Licorne'),
    1305: ('巴斯蒂亚', 'Bastia', L2, 'SC Bastia', 'Armand Cesari', 'Stade Armand-Cesari（弗里亚尼）', r'Armand.C[eé]sari'),
    1338: ('牛津联', 'Oxford', CH, 'Oxford United F.C.', 'Kassam Stadium', 'Kassam Stadium', r'Kassam'),
}
T = {r[0]: r[1] for r in L(d + '/teams.jsonl')}; by = {n: i for i, n in T.items()}; M = [r for r in L(d + '/matches.jsonl') if r[7] != 'cancelled']
H = collections.defaultdict(collections.Counter); LS = collections.defaultdict(lambda: collections.defaultdict(set)); EN = collections.defaultdict(collections.Counter)
LEAGUES = {41, 42, 63, 72, 75}   # 存档和探路里这几支踢过的联赛：英甲、英乙、法国第三级、巴乙、巴丙
for v in L(vp):
    for i, n in ((v[5], v[6]), (v[7], v[8])):
        if i in P:
            EN[i][n] += 1
            if v[1] in LEAGUES: LS[i][v[1]].add(v[2])
    if v[5] in P and v[9]: H[v[5]][v[9]] += 1
R = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
for v in L(rp):
    for i, n in ((v[7], v[8]), (v[9], v[10])):
        if i in P:
            R[i][v[1], v[2], v[3], v[5] if isinstance(v[5], int) else v[4]][n] += 1
            if v[1] in LEAGUES: LS[i][v[1]].add(v[4])
    if v[7] in P and v[11]: H[v[7]][v[11]] += 1
out = {}
for pid, (canon, fd, pg, team, st, says, home) in P.items():
    f, a = by[canon], by['apif:team:%d' % pid]; mine = [r for r in M if f in (r[3], r[4])]; his = [r for r in M if a in (r[3], r[4])]
    assert not [r for r in his if f in (r[3], r[4])], canon
    t = lambda r: dt.datetime.fromisoformat(r[5].replace('Z', '+00:00')); gap = min(abs((t(x) - t(y)).total_seconds()) / 3600 for x in mine for y in his); assert gap >= 48, (canon, gap)
    lg = {r[2] for r in mine}; assert len(lg) == 1; lg = lg.pop(); season = lambda r: int(r[5][:4]) if lg == '巴甲' or int(r[5][5:7]) >= 7 else int(r[5][:4]) - 1
    fds = sorted({season(r) for r in mine}); prs = sorted(set().union(*LS[pid].values())) if LS[pid] else []; both = sorted(set(fds) & set(prs)); assert not both, (canon, both)
    g = H[pid]; tot = sum(g.values()); hit = sum(k for v, k in g.items() if re.search(home, v)); assert hit >= 3, (canon, hit, tot, g)
    page = open(os.path.join(os.path.dirname(here), 'wiki', [x for x in os.listdir(os.path.join(os.path.dirname(here), 'wiki')) if x.endswith('.txt') and __import__('urllib.parse').parse.unquote(x) == 'en_' + pg + '.txt'][0]), encoding='utf-8').read().split('\n')
    no = [i + 1 for i, l in enumerate(page) if team in l and any(st in x for x in page[i:i + 5])][:2]; assert no, (canon, pg)
    now = {l: sorted(s) for l, s in LS[pid].items()}; probe = [f'{c} {n}（{l}）{s} 季 {sum(x.values())} 场' for (l, c, n, s), x in R[pid].items() if l in LEAGUES]
    ev2 = dict(kind='home_ground_and_seasons', provider_home_grounds=[dict(venue=v, matches=k) for v, k in g.most_common(4)], football_data_seasons=fds, provider_league_seasons=prs, provider_league_seasons_by_league=now, seasons_in_both=both, closest_hours_between_two_rows=round(gap, 1),
               review=f'接口存档里它当主场、写了球场的 {tot} 场，{hit} 场写着 {says}。football-data 有它 {"、".join(map(str, fds))} 季的{lg}' + (f'，接口有它 {"、".join(map(str, prs))} 季的下级联赛，没有一季两边都有' if prs else '') + (f'；探路的本季页：{"；".join(probe)}' if probe else '') + f'。两份身份合起来，隔得最近的两场也有 {gap:.0f} 小时。',
               public_sources=[m.source(pg, f'这一季有 {team}，主场 {st}', no)])
    for l in sorted({r[2] for r in his}):
        x = [r for r in his if r[2] == l]; k = [r[5][:10] for r in x]
        ev = dict(kind='owner_reviewed_same_provider_id', data_commit=commit, archive_manifest_sha256=sha(d + '/feed_manifest.json'), project_team_id=str(f), provisional_team_row_id=str(a), matches_in_league=len(x), first_kickoff=min(k), last_kickoff=max(k), bound_elsewhere=[],
                  note=f'接口编号 {pid} 在本赛事给的英文名是 {EN[pid].most_common(1)[0][0]}；{lg}里它是「{canon}」（football-data 写 {fd}，所有者批过），接口编号一直没人登记。')
        out.setdefault(l, {})[str(pid)] = dict(binding_scope={'category': 'club/men/senior/first', 'leagues': [l]}, canonical=canon, evidence=[ev, ev2], name=EN[pid].most_common(1)[0][0], status='proposed')
    print(pid, canon, {l: out[l][str(pid)]['evidence'][0]['matches_in_league'] for l in out if str(pid) in out[l]}, ev2['review'], no)
b = json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + '\n'; open(outp, 'w', encoding='utf-8').write(b); print(sum(map(len, out.values())), '条', len(b.encode()), hashlib.sha256(b.encode()).hexdigest())
