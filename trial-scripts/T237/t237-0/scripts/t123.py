"""T237-0 表一、表二、表三。只读。usage: r.sh A|B t123.py DB AUDIT_DIR OUT_DIR
数法用程序自己的 identity_inventory.inventory() 和 ClubIndex（撞车、国别、类别都是程序判的）；表三的「淘汰了又出现」照 T209 第 229–231 行，本脚本数。"""
import csv, json, re, sqlite3, sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from zucai.identity_inventory import inventory
from zucai.identity_clubs import DUPLICATE
from zucai.predict.goal_pricing.known_schedule import _round_order as _ro, _PHASE_ROUND
EXT = False
def _round_order(lab):
    r = _ro(lab)
    if r is not None or not EXT or not isinstance(lab, str): return r
    s = lab.strip().lower()
    if q := re.fullmatch(r'league phase (?:west|east) - (\d+)', s): return 50 + int(q[1])
    if q := re.fullmatch(r'ranking of second-placed teams - (\d+)', s): return 50 + int(q[1])
    if q := re.fullmatch(r'1st round - (\d+)', s): return 30 + int(q[1])
    return {'sectional quarter-finals': 60, 'sectional semi-finals': 61, 'sectional finals': 62, 'zonal semi-finals': 90, 'zonal finals': 91, 'inter-zonal semi-finals': 92, 'inter-zonal finals': 93}.get(s)
from zucai.predict.goal_pricing.same_level_form import competition_kind
DB, AUD, OUT = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]); OUT.mkdir(parents=True, exist_ok=True)
REPO = Path(__import__('zucai').__file__).resolve().parents[2]
db = sqlite3.connect(f'file:{Path(DB).resolve()}?mode=ro', uri=True); al = json.loads((REPO/'data/team_aliases/api_football.json').read_bytes())
cats = {v['league']: v['category'] for v in json.loads((REPO/'data/identity_categories.json').read_bytes())['competitions'].values() if v['status'] == 'approved'}
name = dict(db.execute('select id,name from teams')); inv = inventory(db, al)
meta = {}; en = defaultdict(Counter)
for r in csv.DictReader((AUD/'apif_identity_matches.csv').open(encoding='utf-8')):
    meta['apif:' + r['provider_match_id']] = (r['season'], r['home_provider_id'], r['away_provider_id']); en[r['home_provider_id']][r['home']] += 1; en[r['away_provider_id']][r['away']] += 1
M = {m: dict(id=m, src=s, lg=l, h=h, a=a, ko=k, st=st, cp=cp) for m, s, l, h, a, k, st, cp in db.execute('select match_id,source,league,home_team_id,away_team_id,kickoff_utc,status,counterpart_id from matches')}
RES = {m: (x, y) for m, x, y in db.execute('select match_id,home_goals,away_goals from results')}
PEN = {m: (x, y) for m, x, y in db.execute('select match_id,home_penalties,away_penalties from match_shootouts')}
RND = {}
for m, p, lab in db.execute('select match_id,provider,round_label from match_rounds order by match_id,provider'):
    if lab: RND.setdefault(m, lab)
enname = lambda p: en[p].most_common(1)[0][0] if en.get(p) else ''
# —— 组：赛事＋编号，照 inv.split；场次不重复
one = defaultdict(set)
for m, x in M.items():
    for t in (x['h'], x['a']):
        if t in inv.split: one[x['lg'], inv.split[t]].add(m)
rows = {(r['league'], r['provider_team_id']): r for r in inv.clubs.decisions.values()}
rows.update({(r['league'], r['provider_team_id']): r for r in inv.clubs.review_rows()})
def kind4(lg, p):
    ms = one[lg, p]; r = rows.get((lg, p))
    if ms and all(m in inv.excluded for m in ms): return '登记了排除', '这几场都在排除清单里'
    if r is None: return '看不出', ''
    s = r['section']; why = r['reason']
    if s == 'automatic': return '程序能自己认', why
    if s == 'previous': return '程序能自己认', why
    if s == 'cup_wait': return '规矩挡着（杯赛等轮次）', why
    if s == 'rejected': return '规矩挡着（' + ('国别不符' if why.startswith('国别不符') else '类别') + '）', why
    return '要人看（' + ('撞车' if s in ('collision', 'late_clash') else why.split('，')[0]) + '）', why
G = {k: kind4(*k) for k in one}
allm = set().union(*one.values()) if one else set()
print('记成两份：编号', len(inv.split), '；组', len(G), '；不重复比赛', len(allm), '；程序自己数的比赛', inv.matches, '；体检同一个数')
# 体检按年按赛事那一格「比赛」：踢完、有赛果（截点取库里最晚的赛果，等于全部踢完的）
done = {m for m in allm if M[m]['st'] == 'finished' and m in RES}
print('其中踢完、有赛果的', len(done))
# —— 表一
T1 = defaultdict(lambda: defaultdict(lambda: [set(), set()]))
for (lg, p), (k, _) in G.items(): T1[lg][k][0].add(p); T1[lg][k][1] |= one[lg, p]
kinds = Counter(k for k, _ in G.values()); order = [k for k, _ in kinds.most_common()]
with (OUT/'表一.csv').open('w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['赛事', '种类', '队数', '不重复场数', '踢完有赛果的场数', *[f'{k}（队/场）' for k in order]])
    for lg, d in sorted(T1.items(), key=lambda kv: -len(set().union(*(x[1] for x in kv[1].values())))):
        ps = set().union(*(x[0] for x in d.values())); ms = set().union(*(x[1] for x in d.values()))
        w.writerow([lg, competition_kind(lg), len(ps), len(ms), len(ms & done), *[f'{len(d[k][0])}/{len(d[k][1])}' if k in d else '' for k in order]])
print('按类：', {k: (n, len({p for (l, p), v in G.items() if v[0] == k}), len(set().union(*(one[g] for g, v in G.items() if v[0] == k)))) for k, n in kinds.items()}, '（组, 编号, 场）')
# —— 表二
pairs = Counter(); pg = Counter()
with (OUT/'表二.csv').open('w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['赛事', '接口编号', '接口英文名', '挂在哪支正式球队', '场', '归哪一类', '程序给的原因', '例子比赛', '批过的赛事类别→又记了一份的赛事类别'])
    for (lg, p), (k, why) in sorted(G.items(), key=lambda kv: (kv[1][0], kv[0][0], int(kv[0][1]))):
        r = rows.get((lg, p)) or {}; ms = sorted(one[lg, p], key=lambda m: M[m]['ko']); ex = ms[-1]; x = M[ex]; cp = ''
        if k == '规矩挡着（类别）':
            o = sorted({(al[l][p].get('binding_scope') or {}).get('category') or cats.get(l) or '?' for l in al if isinstance(al[l].get(p), dict) and al[l][p].get('status') in ('approved', 'auto_verified')}); cp = ' / '.join(o) + ' → ' + str(cats.get(lg)); pairs[cp, lg] += 1; pg[cp, lg] += len(ms)
        own = '、'.join(sorted(v[0] for v in inv.owners[p].values())); w.writerow([lg, p, enname(p), r.get('canonical') or own, len(ms), k, why, f"{ex} {x['ko'][:10]} {name[x['h']]}–{name[x['a']]}", cp])
print('类别对子（组/场）：', {f'{a}｜{b}': (n, pg[a, b]) for (a, b), n in pairs.most_common()})
# —— 表三
SW = {m for m, x in M.items() if x['lg'] == '瑞典杯' and x['src'] == 'apif' and '2026-05' <= x['ko'][:7] <= '2026-10' and m not in RND}
def gates(fill):
    R = dict(RND)
    if fill:
        for i, m in enumerate(sorted(SW, key=lambda m: (M[m]['ko'], m))): R[m] = '1st Round' if M[m]['ko'][:10] <= '2026-07-27' else '2nd Round'
    out = {}; badlab = Counter()
    for (lg, p), r in rows.items():
        if r['section'] != 'cup_wait' or (lg, p) not in one: continue
        tid = r['canonical_team_row_id']; tmp = inv.temporary.get(p); mine = {tid, tmp}
        allg = [g for g in {g.match_id: g for t in mine for g in inv.clubs.by_team[t]}.values() if g.league == lg]
        # 同一场在两个来源各一行的只留接口那一行；别的来源单独有的也算进来
        api = [g for g in allg if g.source == 'apif']; other = [g for g in allg if g.source != 'apif' and not any(abs(T(g.kickoff) - T(a.kickoff)) <= 3*3600 for a in api) and not any(g.counterpart == a.match_id or a.counterpart == g.match_id for a in api)]
        grp = [g for g in allg if g.match_id in one[lg, p]]; games = api + other
        nolab = [g.match_id for g in grp if g.match_id not in R]; norank = [(g.match_id, R[g.match_id]) for g in grp if g.match_id in R and _round_order(R[g.match_id]) is None]
        for _, lab in norank: badlab[lg, lab] += 1
        ko = [];
        if not nolab and not norank: ko = again(lg, p, mine, games, R)
        out[lg, p] = dict(nolab=nolab, norank=norank, clash=r.get('clash'), hours=r.get('closest_hours'), pair=r.get('closest_matches'), again=ko, n=len(grp), other=len(other), canon=r['canonical'])
    return out, badlab
T = lambda k: datetime.fromisoformat(k.replace('Z', '+00:00')).timestamp()
def edition(g):
    s = meta.get(g.match_id)
    if s: return s[0]
    y, m = int(g.kickoff[:4]), int(g.kickoff[5:7]); return str(y if g.league in CAL or m >= 7 else y - 1)
CAL = {'日联赛杯', '日天皇杯', '挪威杯', '解放者杯', '中北美冠'}
GROUPISH = re.compile(r'(?i)(group|league (stage|phase)|ranking of|regular season|northern|southern|1st round - \d|2nd round - \d)')
def again(lg, p, mine, games, R):
    """同一届里，按轮次被淘汰（分得清的）以后，更后的轮次、更晚的时间又有它的比赛 → 列出那两场。"""
    ed = defaultdict(list)
    for g in games:
        if g.status == 'cancelled': continue
        lab = R.get(g.match_id); rk = _round_order(lab) if lab else None
        if rk is not None: ed[edition(g)].append((rk, T(g.kickoff), g, lab))
    hit = []
    for e, L in ed.items():
        by = defaultdict(lambda: defaultdict(list))
        for rk, t, g, lab in L:
            if not GROUPISH.search(lab): by[rk][frozenset({g.home, g.away} - mine) or frozenset({g.home, g.away})].append((t, g, lab))
        for rk, opp in by.items():
            for o, gs in opp.items():
                gs = [x for x in gs if x[1].status == 'finished' and x[1].match_id in RES]
                if not gs or (len(opp) > 1): continue        # 同一轮对上两个以上对手：不像淘汰轮，不当证据
                me = sum(RES[g.match_id][0 if g.home in mine else 1] for _, g, _ in gs); ot = sum(RES[g.match_id][1 if g.home in mine else 0] for _, g, _ in gs)
                how = '比分'
                if me == ot:
                    pen = [g for _, g, _ in gs if g.match_id in PEN]
                    if not pen: continue
                    x, y = PEN[pen[-1].match_id]; me, ot = (x, y) if pen[-1].home in mine else (y, x); how = '点球'
                if me >= ot: continue
                last = max(t for t, _, _ in gs); later = [(r2, t2, g2, l2) for r2, t2, g2, l2 in L if r2 > rk and t2 > last]
                if later:
                    r2, t2, g2, l2 = min(later, key=lambda z: z[1]); hit.append(dict(season=e, how=how, legs=len(gs), out=gs[-1][1].match_id, out_round=gs[-1][2], out_at=gs[-1][1].kickoff[:10], score=f'{me}:{ot}', back=g2.match_id, back_round=l2, back_at=g2.kickoff[:10]))
    return hit
res = {}
for step in (0, 1, 2):
    fill = step > 0; EXT = step == 2; out, badlab = gates(fill); c = Counter(); per = defaultdict(Counter); passed = []; blk = defaultdict(list)
    for k, v in out.items():
        rd = bool(v['nolab'] or v['norank']); cl = bool(v['clash']); ag = [h for h in v['again']]; agp = ag; ags = [h for h in ag if h['how'] == '比分']
        c['组'] += 1; c['轮次读不出'] += bool(v['nolab']); c['轮次排不出先后'] += bool(v['norank']); c['轮次不知道（两样合起来）'] += rd; c['撞车'] += cl; c['淘汰了又出现'] += bool(ag); c['　其中只看比分就看得出'] += bool(ags)
        ok = not rd and not cl and not agp; c['三关都过'] += ok; c['只被轮次挡'] += rd and not cl; c['轮次和撞车都挡'] += rd and cl; c['只被撞车挡'] += (not rd and cl and not agp); c['只被淘汰挡'] += (not rd and not cl and bool(agp)); c['撞车和淘汰都挡'] += (cl and bool(agp))
        per[k[0]]['组'] += 1; per[k[0]]['轮次'] += rd; per[k[0]]['撞车'] += cl; per[k[0]]['淘汰'] += bool(agp); per[k[0]]['过'] += ok
        if ok: passed.append(k)
    print('\n=== 表三', ('照库里现在的样子', '补上瑞典杯 64 场轮次', '再给排不出先后的写法补上先后（只为看能多过几组）')[step], '｜补了', len(SW) if fill else 0, '场'); print(dict(c)); print('读得出但排不出先后的写法（组次）：', badlab.most_common(40))
    print('按赛事（组/轮次/撞车/淘汰/三关都过）：', {l: tuple(v[x] for x in ('组', '轮次', '撞车', '淘汰', '过')) for l, v in sorted(per.items(), key=lambda kv: -kv[1]['组'])})
    tag = ('现在', '补轮次', '补轮次加写法')[step]; res[tag] = {f'{a}/{b}': v for (a, b), v in out.items()}
    with (OUT/f'表三-三关都过-{tag}.csv').open('w', newline='', encoding='utf-8') as f:
        w = csv.writer(f); w.writerow(['赛事', '接口编号', '英文名', '正式球队', '场', '最近两场相隔小时']); [w.writerow([lg, p, enname(p), out[lg, p]['canon'], out[lg, p]['n'], out[lg, p]['hours'] and round(out[lg, p]['hours'], 1)]) for lg, p in sorted(passed, key=lambda k: (k[0], int(k[1])))]
    with (OUT/f'表三-没过-{tag}.csv').open('w', newline='', encoding='utf-8') as f:
        w = csv.writer(f); w.writerow(['赛事', '接口编号', '英文名', '正式球队', '场', '读不出轮次的场', '排不出先后的写法', '撞车（相隔小时、两场）', '淘汰了又出现'])
        for (lg, p), v in sorted(out.items(), key=lambda kv: (kv[0][0], int(kv[0][1]))):
            if (lg, p) in passed: continue
            w.writerow([lg, p, enname(p), v['canon'], v['n'], ' '.join(v['nolab'][:4]) + (f' 等{len(v["nolab"])}场' if len(v['nolab']) > 4 else ''), ' '.join(sorted({l for _, l in v['norank']})), f"{v['hours']:.1f} {' '.join(v['pair'])}" if v['clash'] else '', '；'.join(f"{h['season']} {h['out_round']} {h['score']}({h['how']},{h['legs']}场) {h['out']} → {h['back_round']} {h['back']}" for h in v['again'][:3])])
json.dump(res, (OUT/'表三.json').open('w'), ensure_ascii=False, default=str)
# —— T209 第 288 行点名的 6 组
print('\n=== 点名的 6 组')
for lg, p in (('荷兰杯', '208'), ('亚冠乙', '211'), ('亚冠乙', '532'), ('法国杯', '196'), ('荷兰杯', '196'), ('日天皇杯', '302')):
    v = res['现在'].get(f'{lg}/{p}'); g = G.get((lg, p)); r = rows.get((lg, p)) or {}
    exc = [m for m, x in inv.excluded.items() if M.get(m, {}).get('lg') == lg and p in str(x)] if isinstance(inv.excluded, dict) else []
    print(lg, p, enname(p), '→', r.get('canonical'), '｜', g, '｜', {k: v[k] for k in ('nolab', 'norank', 'clash', 'hours', 'pair', 'again', 'n')} if v else '不在「杯赛等轮次」里', '｜排除的场', exc[:5])
