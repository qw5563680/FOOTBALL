"""T237-0 表八（丙那种做法回头看）、表九（在用对照逐条复核）。只读。usage: r.sh A|B t89.py DB AUDIT_DIR OUT_DIR"""
import bisect, csv, json, re, sqlite3, sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from zucai.identity_inventory import inventory
DB, AUD, OUT = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]); REPO = Path(__import__('zucai').__file__).resolve().parents[2]
db = sqlite3.connect(f'file:{Path(DB).resolve()}?mode=ro', uri=True); al = json.loads((REPO/'data/team_aliases/api_football.json').read_bytes()); inv = inventory(db, al)
T = lambda k: datetime.fromisoformat(k.replace('Z', '+00:00')).timestamp(); teams = {i: (n, json.loads(a or '[]')) for i, n, a in db.execute('select id,name,aliases from teams')}; name = {i: v[0] for i, v in teams.items()}
M = {m: dict(id=m, src=s, lg=l, h=h, a=a, ko=k, t=T(k), st=st) for m, s, l, h, a, k, st in db.execute('select match_id,source,league,home_team_id,away_team_id,kickoff_utc,status from matches')}
RES = {m: (x, y) for m, x, y in db.execute('select match_id,home_goals,away_goals from results')}
link = defaultdict(set)
for p, c in db.execute('select provider_match_id,counterpart_id from result_source_links'): link[p].add(c); link[c].add(p)
for m, c in db.execute('select match_id,counterpart_id from matches where counterpart_id is not null'): link[m].add(c); link[c].add(m)
IDX = defaultdict(list); idxm = {}
for f, l, m, h, a, ht, at, k, ev in db.execute("select provider_fixture_id,league,match_id,home_provider_id,away_provider_id,home_team_id,away_team_id,kickoff_utc,evidence from apif_fixture_index"):
    IDX[l, str(h)].append((m, ht)); IDX[l, str(a)].append((m, at)); idxm[m] = str(f)
direct = {m for m in idxm if not m.startswith('apif:')} | {k for k, v in link.items() if any(x.startswith('apif:') for x in v)}
label = {}; lab2 = defaultdict(set)
for i, (n, a) in teams.items():
    lab2[n.casefold()].add(i)
    for x in a: label.setdefault(x, i); lab2[x.casefold()].add(i)
by = defaultdict(lambda: ([], []))
for m, x in M.items():
    if x['st'] == 'cancelled': continue
    for t in (x['h'], x['a']): by[x['lg'], t][0 if x['src'] == 'apif' else 1].append(x)
seas = lambda k: int(k[:4]) - (int(k[5:7]) < 7)
# —— 接口原始每一场（同一编号多次采到取最后一次；库里有这一场的用库里的开球时间）
pids = defaultdict(set)
for p, o in inv.owners.items():
    for t in o: pids[t].add(p)
api = {}
for r in csv.DictReader((AUD/'apif_identity_matches.csv').open(encoding='utf-8')): api['apif:' + r['provider_match_id']] = [r['kickoff_utc'], r['home_provider_id'], r['away_provider_id'], r['league'], r['home'], r['away']]
for f, k in db.execute('select provider_fixture_id,kickoff_utc from apif_fixture_index'):
    if f'apif:{f}' in api: api[f'apif:{f}'][0] = k          # 索引里的开球时间跟着改期走
for m, x in M.items():
    if m in api: api[m][0] = x['ko']
gone = {m for m in api if m in M and M[m]['st'] == 'cancelled'} | set(inv.excluded)
AP = defaultdict(list)
for m, r in api.items():
    if m not in gone: AP[r[3]].append((T(r[0]), m, r[1], r[2]))
for v in AP.values(): v.sort()
APt = {l: [z[0] for z in v] for l, v in AP.items()}
own1 = {p: next(iter(o)) for p, o in inv.owners.items() if len(o) == 1}
# —— 表九：别的来源的每一场，在接口同一个赛事、36 小时以内找同一场
cnt = Counter(); hit = {}; half = []; perl = defaultdict(Counter)
for m, x in M.items():
    if x['src'] == 'apif' or x['st'] == 'cancelled': continue
    L = AP.get(x['lg'])
    if not L: cnt['接口没有这个赛事的比赛'] += 1; perl[x['lg']]['接口没有'] += 1; continue
    H, A = pids[x['h']], pids[x['a']]; near = L[bisect.bisect_left(APt[x['lg']], x['t'] - 36*3600):bisect.bisect_right(APt[x['lg']], x['t'] + 36*3600)]
    both = [z for z in near if (z[2] in H and z[3] in A) or (z[2] in A and z[3] in H)]
    if both: hit[m] = min(both, key=lambda z: abs(z[0] - x['t'])); cnt['两队都一样'] += 1; perl[x['lg']]['同'] += 1; continue
    one = [z for z in near if (z[2] in H) or (z[3] in A) or (z[2] in A) or (z[3] in H)]
    bad = []
    for z in one:
        same = [q for q in z[2:4] if q in H | A]; oth = [q for q in z[2:4] if q not in H | A]
        if oth and abs(z[0] - x['t']) <= 3*3600: bad.append((z, oth[0]))
    if bad:
        z, q = bad[0]; k = '一队相同、另一队是别的正式球队' if q in own1 else '一队相同、另一队接口编号还没批'; cnt[k] += 1; perl[x['lg']][k] += 1; half.append((k, x['lg'], m, x['ko'][:16], name[x['h']], name[x['a']], x['st'], z[1], api[z[1]][4], api[z[1]][5], api[z[1]][0][:16], q, name.get(own1.get(q))))
    else: cnt['接口那边没找到同一场'] += 1; perl[x['lg']]['没找到'] += 1
print('—— 表九（更硬的数法，拿接口原始每一场）：别的来源没取消的比赛', sum(cnt.values()), dict(cnt)); print('   只看踢完的：两队都一样', sum(M[m]['st'] == 'finished' for m in hit))
hk = Counter(h[0] for h in half); print('  ', dict(hk)); [print('      ', h) for h in half if h[0].endswith('正式球队')][:40]
q = Counter((h[1], h[11], h[8] if h[11] == api[h[7]][1] else h[9]) for h in half if not h[0].endswith('正式球队')); print('   编号还没批的，按赛事、编号：', q.most_common(40))
print('   按赛事（两队都一样／接口没找到／接口没有）：', {l: (v['同'], v['没找到'], v['接口没有']) for l, v in sorted(perl.items(), key=lambda kv: -sum(kv[1].values()))})
np_ = defaultdict(int); na = defaultdict(int); no = defaultdict(int)
for m, z in hit.items():
    for pp in z[2:4]: np_[M[m]['lg'], pp] += 1
for l, v in AP.items():
    for z in v: na[l, z[2]] += 1; na[l, z[3]] += 1
for m, x in M.items():
    if x['src'] != 'apif' and x['st'] != 'cancelled':
        for t in (x['h'], x['a']):
            for pp in pids[t]: no[x['lg'], pp] += 1
badp = Counter((h[1], pp) for h in half if h[0].endswith('正式球队') for pp in pids_of(h)) if False else Counter()
cls = defaultdict(Counter); rows = []
for l, es in al.items():
    for p, e in es.items():
        if not isinstance(e, dict) or e.get('status') not in ('approved', 'auto_verified'): continue
        gi = IDX.get((l, p), []); mine = inv.owners.get(p, {}); ig = sum(tt in mine for _, tt in gi); ib = sum(tt not in mine for _, tt in gi)
        pair, A_, O_ = max(np_[l, p], ig), max(na[l, p], len(gi)), no[l, p]
        if ib: cls['对到别的队'][f'{l}/{p}'] += ib
        k = '对得上' if pair else ('库里一场比赛都没有' if not A_ and not O_ else '只有接口自己有比赛，没得对' if not O_ else '只有别的来源有比赛，接口一场都没有' if not A_ else '两边都有比赛、一场都配不上')
        cls[e['status']][k] += 1; rows.append((l, p, e.get('name'), e.get('canonical'), e['status'], k, A_, O_, pair))
tot = Counter(); print('   在用的对照', len(rows))
wrongidx = dict(cls.pop('对到别的队', {})); print('   技术数据那条线上对到别的队的', wrongidx)
for s, c in cls.items(): print('     ', s, sum(c.values()), dict(c)); tot.update(c)
print('      合计', dict(tot))
with (OUT/'表九.csv').open('w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['赛事', '接口编号', '接口英文名', '正式球队', '状态', '哪一类', '接口的场', '别的来源的场', '配成同一场的']); w.writerows(rows)
for k in ('两边都有比赛、一场都配不上', '库里一场比赛都没有', '只有别的来源有比赛，接口一场都没有'):
    r = [x for x in rows if x[5] == k]; print('  ', k, len(r)); [print('      ', x) for x in r[:40]]
# —— 表八：丙那种做法回头看
at = defaultdict(list)
for m, r in api.items(): at[int(T(r[0]) // 60)].append(m)
jcm = [x for x in M.values() if x['src'] == 'jc' and x['ko'] >= '2026-11-03' and x['ko'] < '2026-12-26']
jat = Counter(int(x['t'] // 60) for x in jcm); c = Counter(); wrong = []; byl = defaultdict(Counter)
EVS = {}
for f, ev in db.execute('select provider_fixture_id,evidence from apif_fixture_index'):
    z = (json.loads(ev).get('fixture') or {}); g = (z.get('score') or {}).get('fulltime') or z.get('goals') or {}
    if g.get('home') is not None: EVS['apif:' + str(f)] = (g['home'], g['away'])
def score(m, j):
    r, s = RES.get(m) or EVS.get(m), RES.get(j)
    if r is None:
        z = [k for k in link[m] if k in RES]; r = RES[z[0]] if z else None
    return None if r is None or s is None else r == s
for x in jcm:
    for side in ('a', 'h'):            # 假装这一边认不得，只凭另一边、同一分钟、主客方向去找
        kn = x['h'] if side == 'a' else x['a']; un = x[side]
        if not pids[kn]: c['认得的那一队没有接口编号，用不上'] += 1; continue
        cand = {(api[m][2] if side == 'a' else api[m][1], m) for m in at[int(x['t'] // 60)] if (api[m][1] if side == 'a' else api[m][2]) in pids[kn]}
        got = {p for p, _ in cand}
        if not got: k = '同一分钟找不到这一场（接口没有、或开球时间不同）'
        elif len(got) > 1: k = '不止一种配法，不认'
        elif not pids[un]: k = '配上一种，这一队今天还没有编号可对'
        else: k = '配上一种，认对了' if got <= pids[un] else '配上一种，认错了'
        c[k] += 1; byl[x['lg']][k] += 1
        if k.startswith('配上'):
            m = next(iter(cand))[1]; s = score(m, x['id']); c['　其中比分：' + ('对得上' if s else '对不上' if s is False else '没得比')] += 1
            if k.endswith('认错了') or s is False: wrong.append((x['id'], x['lg'], name[x['h']], name[x['a']], x['ko'][:16], side, k, m, api[m][3:6], RES.get(x['id']), RES.get(m)))
print('\n—— 表八：丙那种做法回头看（2026-11-03 到 12-25 的竞彩比赛', len(jcm), '场，两边各假装一次认不得）'); [print('  ', k, n) for k, n in c.most_common()]
print('   认错的、比分对不上的', len(wrong)); [print('      ', w) for w in wrong[:20]]
for z in ('jc:2043495', 'jc:2043498', 'jc:2043426'):
    x = M[z]; print('   ', z, x['ko'], name[x['h']], '–', name[x['a']], '｜接口里这两队前后 36 小时的场', [(m, r[0][:16], r[4], r[5]) for m, r in api.items() if abs(T(r[0]) - x['t']) <= 36*3600 and ({r[1], r[2]} & (pids[x['h']] | pids[x['a']]))])
few = 'jc:2043360 jc:2043361 jc:2043355 jc:2043424 jc:2043449 jc:2043426 jc:2043490 jc:2043499 jc:2043501 jc:2043495 jc:2043502 jc:2043498 jc:2043497'.split(); NEW = {name[M['jc:2043495']['a']], name[M['jc:2043498']['a']], '托卢卡', '圣图尔登', '帕纳辛纳', '磐田喜悦', '马姆洛迪', '惠灵顿', '中日德兰', '斯海杜克', '北西兰', '红色小鬼', '根特', '阿拉木图', '贝红星'}
print('   当时真认不出的那 13 场：')
for j in few:
    x = M.get(j)
    if not x: print('     ', j, '库里没有'); continue
    for side in ('h', 'a'):
        if name[x[side]] not in NEW: continue
        kn = x['h'] if side == 'a' else x['a']; cand = {(api[m][2] if side == 'a' else api[m][1], m) for m in at[int(x['t'] // 60)] if (api[m][1] if side == 'a' else api[m][2]) in pids[kn]}
        got = {p for p, _ in cand}; m = next(iter(cand))[1] if cand else None; print('     ', j, x['ko'][:16], x['lg'], name[x['h']], '–', name[x['a']], '｜认不出的', name[x[side]], '｜配出', [(p, api[k][3], api[k][5] if side == 'a' else api[k][4]) for p, k in cand], '｜今天的编号', sorted(pids[x[side]]), '｜', '认对' if got and got <= pids[x[side]] else ('没配上' if not got else '不确定'), '｜比分', RES.get(j), RES.get(m) if m else None, score(m, j) if m else None)
# —— 补：没找到的按赛事、赛季；丙没配上的按原因
nf = Counter(); 
for m, x in M.items():
    if x['src'] == 'apif' or x['st'] == 'cancelled' or m in hit or x['lg'] not in AP: continue
    nf[x['lg'], seas(x['ko'])] += 1
print('\n—— 补一：接口有这个赛事、却没找到同一场的，按赛事和赛季', nf.most_common(14))
why = Counter(); lgs = Counter()
for x in jcm:
    for side in ('a', 'h'):
        kn = x['h'] if side == 'a' else x['a']
        if not pids[kn]: continue
        if any((api[m][1] if side == 'a' else api[m][2]) in pids[kn] for m in at[int(x['t'] // 60)]): continue
        near = [m for z in range(-36*60, 36*60 + 1) for m in at.get(int(x['t'] // 60) + z, ()) if (api[m][1] if side == 'a' else api[m][2]) in pids[kn]]
        k = '开球时间和接口不同（36 小时内有同一方向的一场）' if near else ('接口原始页里没有这个赛事' if x['lg'] not in AP else '接口有这个赛事、没有这一场'); why[k] += 1; lgs[k, x['lg']] += 1
print('—— 补二：丙没配上的', dict(why)); print('   ', lgs.most_common(16))
