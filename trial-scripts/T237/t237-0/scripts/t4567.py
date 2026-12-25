"""T237-0 表一的 football-data 那一栏、表四、表五、表六、表七。只读。usage: r.sh A|B t4567.py DB AUDIT_DIR OUT_DIR
国家、足联用程序自己的登记（load_geography），不用手写对照。接口每场的两个编号和英文名取 state/audit/apif_identity_matches.csv。"""
import bisect, csv, json, re, sqlite3, sys, unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from zucai.identity_inventory import inventory
from zucai.predict.goal_pricing.same_level_form import competition_kind
from zucai.sources.apif_identity_guard import load_geography
from zucai.sources.fd_ingest import _canonical, normalize_team
DB, AUD, OUT = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]); OUT.mkdir(parents=True, exist_ok=True)
REPO = Path(__import__('zucai').__file__).resolve().parents[2]
db = sqlite3.connect(f'file:{Path(DB).resolve()}?mode=ro', uri=True); al = json.loads((REPO/'data/team_aliases/api_football.json').read_bytes()); alfd = json.loads((REPO/'data/team_aliases/football_data_co_uk.json').read_bytes())
geo = load_geography(); inv = inventory(db, al); T = lambda k: datetime.fromisoformat(k.replace('Z', '+00:00')).timestamp()
teams = {i: (n, json.loads(a or '[]')) for i, n, a in db.execute('select id,name,aliases from teams')}; name = {i: v[0] for i, v in teams.items()}
M = {m: dict(id=m, src=s, lg=l, h=h, a=a, ko=k, t=T(k), st=st, cp=cp) for m, s, l, h, a, k, st, cp in db.execute('select match_id,source,league,home_team_id,away_team_id,kickoff_utc,status,counterpart_id from matches')}
RES = {m: (x, y) for m, x, y in db.execute('select match_id,home_goals,away_goals from results')}
link = defaultdict(set)
for p, c in db.execute('select provider_match_id,counterpart_id from result_source_links'): link[p].add(c); link[c].add(p)
for m, x in M.items():
    if x['cp']: link[m].add(x['cp']); link[x['cp']].add(m)
def loc(l): return geo.by_league('apif', l) or geo.by_league('fd', l) or geo.by_league('fdorg', l)
en = defaultdict(Counter); where = defaultdict(lambda: defaultdict(list)); sides = {}
seen = set()
for r in csv.DictReader((AUD/'apif_identity_matches.csv').open(encoding='utf-8')):
    k = r['provider_match_id'], r['home_provider_id'], r['away_provider_id']
    if k in seen: continue
    seen.add(k); sides['apif:' + k[0]] = (k[1], k[2])
    for p, n in ((k[1], r['home']), (k[2], r['away'])): en[p][n] += 1; where[p][r['league']].append((r['kickoff_utc'][:10], 'apif:' + k[0], r['season']))
enname = lambda p: en[p].most_common(1)[0][0] if en.get(p) else ''
def norm(n):
    n = n.replace('ø', 'o').replace('Ø', 'O').replace('æ', 'ae').replace('ß', 'ss'); n = unicodedata.normalize('NFKD', n).encode('ascii', 'ignore').decode().lower(); n = re.sub(r'[^a-z0-9 ]', ' ', n)
    w = [x for x in n.split() if x not in {'fc', 'cf', 'sc', 'ac', 'afc', 'cd', 'sv', 'vv', 'fk', 'if', 'ff', 'bk', 'ud', 'club', 'de', 'the', 'as', 'ssc', 'us', 'sk', 'ik', 'il', 'rc', 'sd', 'ca', 'ec'}]; return ' '.join(sorted(w or n.split()))
owner = {p: '、'.join(sorted(v[0] for v in o.values())) for p, o in inv.owners.items() if o}
def lab(p): return f"{p} {enname(p)}" + (f"＝{owner[p]}" if p in owner else '')
print('接口编号', len(en), '接口比赛', len(sides), '库里比赛', len(M))
# —— 表一另一栏：football-data 记成两支的
fdraw = {i for i, (n, a) in teams.items() if not re.match(r'(apif|fdorg|jc):', n) and all(ord(c) < 128 for c in n) and not any(re.search('[一-龥]', x) for x in a)}
per = defaultdict(list)
for m, x in M.items():
    for t in (x['h'], x['a']):
        if t in fdraw: per[t].append(m)
byen = defaultdict(set)
for p, c in en.items():
    for n in c:
        for l in where[p]:
            z = loc(l)
            if z and z.kind == 'domestic': byen[z.country, norm(n)].add(p)
canon = defaultdict(set)
for l, es in alfd.items():
    for raw in es:
        c = _canonical(alfd, l, raw)
        if c: canon[normalize_team(raw).casefold()].add((c, l))
bylgteam = defaultdict(list)
for m, x in M.items():
    if x['st'] == 'cancelled': continue
    for t in (x['h'], x['a']): bylgteam[x['lg'], t].append((x['t'], m))
for v in bylgteam.values(): v.sort()
rowsfd = []
for t in sorted(per, key=lambda t: -len(per[t])):
    n = name[t]; ms = per[t]; lgs = Counter(M[m]['lg'] for m in ms); srcs = Counter(M[m]['src'] for m in ms); same = Counter()
    for m in ms:
        x = M[m]; o = x['a'] if x['h'] == t else x['h']; g = bylgteam[x['lg'], o]
        for u, k in g[bisect.bisect_left(g, (x['t'] - 36*3600, '')):bisect.bisect_right(g, (x['t'] + 36*3600, '~'))]:
            y = M[k]
            if y['src'] != x['src'] and k != m and ((y['h'] == o) == (x['h'] == o)): same[y['a'] if y['h'] == o else y['h']] += 1
    c1 = sorted(canon.get(normalize_team(n).casefold(), ())); cts = {loc(l).country for l in lgs if loc(l) and loc(l).kind == 'domestic'}
    c2 = sorted({p for c in cts for p in byen.get((c, norm(n)), ())}); rowsfd.append((n, len(ms), dict(lgs), dict(srcs), [(name[k], v) for k, v in same.most_common(3)], c1, [lab(p) for p in c2]))
two = [r for r in rowsfd if r[4] or r[5] or r[6]]
print('\n—— 表一另一栏：库里还用英文原名、没有中文名的球队', len(rowsfd), '支；其中看得出和别的一行是同一支的', len(two))
with (OUT/'表一-football-data.csv').open('w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['原名', '场', '赛事', '来源', '同一场比赛里另一行写的是', '同名在别的联赛批过', '接口同国家同名的编号']); [w.writerow([str(x) for x in r]) for r in rowsfd]
for r in two[:40]: print('  ', r)
# —— 表四之一：编号跨国、跨洲
t4 = []
for p, L in where.items():
    cs = {}; cf = {}
    for l, v in L.items():
        z = loc(l)
        if z is None or z.kind == 'national': continue
        if z.kind == 'domestic': cs.setdefault(z.country, []).append(l)
        else: cf.setdefault(z.confederation, []).append(l)
    home = {c for c in cs}; conf = {k for c in home for k, v in geo.confederations.items() if c in v}
    if len(home) > 1 or (conf and set(cf) - conf) or len(cf) > 1: t4.append((p, home, conf, cf, L))
print('\n—— 表四之一：一个编号在两个国家的国内赛事都踢过，或国内赛事和洲际赛事不是一个洲：', len(t4), '个')
for p, home, conf, cf, L in sorted(t4, key=lambda x: int(x[0])): print('  ', lab(p), dict(en[p].most_common(4)), {l: (len(v), min(v)[0], max(v)[0], min(v)[1]) for l, v in L.items()}, '已排除' if any(m in inv.excluded for v in L.values() for _, m, _ in v) else '')
# —— 表四之二：同一支正式球队两场踢完的开球不到 48 小时
fin = defaultdict(list)
for m, x in M.items():
    if x['st'] == 'finished' and m in RES and m not in inv.excluded:
        for t in (x['h'], x['a']): fin[t].append((x['t'], m))
formal = {i for i, (n, a) in teams.items() if not re.match(r'(apif|fdorg|fd|jc):', n)}
def samegame(x, y):
    if y['id'] in link[x['id']]: return True
    d = abs(x['t'] - y['t'])
    if {x['h'], x['a']} == {y['h'], y['a']} and d <= 36*3600 and (x['src'] != y['src'] or d <= 3*3600): return True
    return d <= 3*3600 and x['src'] != y['src']
P = []
for t in formal:
    g = sorted(fin[t])
    for i, (u, m) in enumerate(g):
        for v, k in g[i+1:]:
            if v - u >= 48*3600: break
            if not samegame(M[m], M[k]): P.append(((v - u)/3600, t, m, k))
fr = lambda m: M[m]['lg'] in ('国际友谊赛', '俱乐部友谊赛'); both = [p for p in P if fr(p[2]) and fr(p[3])]; rest = sorted((p for p in P if not (fr(p[2]) and fr(p[3]))))
print('\n—— 表四之二：同一支正式球队两场踢完的开球不到 48 小时：', len(P), '对；两场都是友谊赛', len(both), '对；其余', len(rest), '对；不到 40 小时', sum(p[0] < 40 for p in P), '不到 44 小时', sum(p[0] < 44 for p in P))
print('   其余按赛事对：', Counter(tuple(sorted((M[p[2]]['lg'], M[p[3]]['lg']))) for p in rest).most_common(30))
with (OUT/'表四之二-不到48小时.csv').open('w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['相隔小时', '球队', '赛事1', '比赛1', '时间1', '对手1', '赛事2', '比赛2', '时间2', '对手2'])
    for h, t, m, k in rest: x, y = M[m], M[k]; w.writerow([round(h, 1), name[t], x['lg'], m, x['ko'][:16], name[x['a'] if x['h'] == t else x['h']], y['lg'], k, y['ko'][:16], name[y['a'] if y['h'] == t else y['h']]])
for h, t, m, k in rest[:25]: x, y = M[m], M[k]; print('  ', round(h, 1), name[t], x['lg'], m, name[x['a'] if x['h'] == t else x['h']], '|', y['lg'], k, name[y['a'] if y['h'] == t else y['h']])
# —— 表四之三：一支正式球队绑了两个以上接口编号
b = defaultdict(set)
for i, (n, a) in teams.items():
    for x in a:
        if q := re.fullmatch(r'apif:.+:team:(\d+)', x): b[i].add(q[1])
print('\n—— 表四之三：绑了两个以上接口编号的正式球队：', [(name[i], [lab(p) for p in sorted(v)]) for i, v in b.items() if len(v) > 1])
al2 = defaultdict(set)
for l, es in al.items():
    for p in es:
        c = _canonical(al, l, p)
        if c: al2[c].add(p)
print('   对照表里一个中文名对着两个以上编号的：', [(c, [lab(p) for p in sorted(v)]) for c, v in al2.items() if len(v) > 1])
# —— 表五之一：同国、英文名归一后相同、编号不同
G = defaultdict(set)
for p, c in en.items():
    for l in where[p]:
        z = loc(l)
        if z and z.kind == 'domestic':
            for n in c: G[z.country, norm(n)].add(p)
t5 = {k: v for k, v in G.items() if len(v) > 1 and k[1]}
span = lambda p: {l: (len(v), min(v)[0], max(v)[0]) for l, v in where[p].items()}
def ys(p): return {s for l, v in where[p].items() for _, _, s in v}
print('\n—— 表五之一：同一国家、英文名归一后相同、编号不同：', len(t5), '组')
with (OUT/'表五之一.csv').open('w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['国家', '归一后的名字', '编号', '英文名', '正式球队', '各在哪些赛事（场、最早、最晚）', '同一季两个编号都有比赛', '互相踢过'])
    for (c, n), v in sorted(t5.items()):
        ov = set.intersection(*(ys(p) for p in v)); vs = [m for m, (h, a) in sides.items() if {h, a} <= v and h != a]
        for p in sorted(v, key=int): w.writerow([c, n, p, enname(p), owner.get(p, ''), str(span(p)), ' '.join(sorted(ov)), ' '.join(vs[:2])])
own2 = [(k, sorted(v, key=int)) for k, v in t5.items() if any(p in owner for p in v)]
print('   其中至少一个编号已有正式球队的', len(own2)); [print('    ', k, [(lab(p), span(p)) for p in v], '同季', sorted(set.intersection(*(ys(p) for p in v)))[:6]) for k, v in own2]
# —— 表五之二：同一支队 3 小时内有两行、对手是两个队号
allb = defaultdict(list)
for m, x in M.items():
    if x['st'] != 'cancelled' and m not in inv.excluded:
        for t, o in ((x['h'], x['a']), (x['a'], x['h'])): allb[t].append((x['t'], m, o))
pr = defaultdict(set)
for t, g in allb.items():
    g.sort()
    for i, (u, m, o) in enumerate(g):
        for v, k, q in g[i+1:]:
            if v - u > 3*3600: break
            if o != q: pr[tuple(sorted((o, q)))].add((m, k, t))
print('\n—— 表五之二：同一支队 3 小时内有两行、对手是两个队号：', len(pr), '对队号', sum(map(len, pr.values())), '处')
with (OUT/'表五之二.csv').open('w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['队号甲', '队号乙', '处数', '比分相同的处数', '例子'])
    for (a, c), v in sorted(pr.items(), key=lambda kv: -len(kv[1])):
        s = sum(RES.get(m) is not None and RES.get(m) == RES.get(k) for m, k, _ in v); m, k, t = sorted(v)[0]; w.writerow([name[a], name[c], len(v), s, f"{M[m]['lg']} {m} {M[m]['ko'][:16]} ／ {M[k]['lg']} {k} {M[k]['ko'][:16]}，共同的一队 {name[t]}"])
for (a, c), v in sorted(pr.items(), key=lambda kv: -len(kv[1]))[:30]: m, k, t = sorted(v)[0]; print('  ', name[a], '／', name[c], len(v), '｜', M[m]['lg'], m, M[m]['ko'][:16], RES.get(m), '｜', M[k]['lg'], k, M[k]['ko'][:16], RES.get(k), '｜共同', name[t])
# —— 表六：没有正式名字的
temp = {t: k for k, t in inv.temporary.items()}; lone = set(temp) - set(inv.split); pl = defaultdict(Counter)
for m, x in M.items():
    for t in (x['h'], x['a']):
        if t in lone: pl[t][x['lg']] += 1
inlg = {t for t, c in pl.items() if any(competition_kind(l) == 'league' for l in c)}; by = defaultdict(lambda: [set(), 0])
for t in inlg:
    for l, n in pl[t].items():
        if competition_kind(l) == 'league': by[l][0].add(t); by[l][1] += n
nat = {t for t, c in pl.items() if t not in inlg and all((competition_kind(l) == 'national') for l in c)}
print('\n—— 表六：接口只有一份临时身份、没有正式名字的编号', len(lone), '；在收的联赛里踢过的', len(inlg), '；只在杯赛、友谊赛、国家队赛事里的', len(pl) - len(inlg), '（其中只在国家队赛事里的', len(nat), '）；一场比赛都没有的', len(lone) - len(pl))
print('   联赛里的（队/队场）：', {l: (len(v[0]), v[1]) for l, v in sorted(by.items(), key=lambda kv: -len(kv[1][0]))})
print('   今年（2026）还有比赛的：联赛', len({t for t in inlg for m in ()}), end=' ')
yr = {t for m, x in M.items() if x['ko'] >= '2026' for t in (x['h'], x['a'])}; print('；联赛里', len(inlg & yr), '，只在杯赛等里', len((set(pl) - inlg) & yr))
fdg = {t: k for t, k in name.items() if k.startswith('fdorg:team:')}; pf = Counter(t for m, x in M.items() for t in (x['h'], x['a']) if t in fdg)
print('   fdorg 临时身份', len(fdg), '有比赛的', len(pf), '；今天还没解决的（库里还在用英文原名的 football-data 球队）', len(rowsfd))
def rd(n): return list(csv.DictReader((AUD/n).open(encoding='utf-8')))
known = {normalize_team(x).casefold() for i in formal for x in (name[i], *teams[i][1])}
jc = rd('jc_unmatched_teams.csv'); left = [r for r in jc if normalize_team(r['raw_name']).casefold() not in known]; jcprov = [n for n in name.values() if n.startswith('jc:')]
print('   竞彩「待核」清单', len(jc), '行；名字今天还对不上任何正式球队的', len(left), '，例', [r['raw_name'] for r in left][:12], '；库里竞彩临时球队', len(jcprov), jcprov[:8])
fdu = rd('fd_unmatched_teams.csv'); fl = [r for r in fdu if normalize_team(r['raw_name']).casefold() not in known]; print('   football-data 没对上清单', len(fdu), '行；今天还对不上的', len(fl), [r['raw_name'] for r in fl][:12])
fo = rd('fdorg_unmatched_teams.csv'); print('   fdorg 没对上清单', len(fo), '行；今天库里还是临时身份的', sum(f"fdorg:team:{r['team_id']}" in fdg.values() for r in fo))
sf = rd('sfc_unmatched.csv'); print('   14 场没对上清单', len(sf), '行；按原因', Counter(r['reason'] for r in sf).most_common(6), '；最近一期', max(r['issue_no'] for r in sf))
# —— 表七：同一个赛事里，别的来源有这支队、接口一场都没有
S = defaultdict(lambda: defaultdict(Counter))
for m, x in M.items():
    for t in (x['h'], x['a']): S[x['lg']][x['src']][t] += 1
idx = {m for m, in db.execute('select match_id from apif_fixture_index')}; t7 = []
for l, d in S.items():
    A = d.get('apif', {})
    for src in d:
        if src == 'apif': continue
        for t, n in d[src].items():
            if t not in A:
                ms = [m for m, x in M.items() if x['lg'] == l and x['src'] == src and t in (x['h'], x['a'])] if n < 400 else []
                viaidx = sum(m in idx or any(k.startswith('apif:') for k in link[m]) for m in ms); t7.append((l, src, name[t], n, viaidx, bool(A)))
print('\n—— 表七：别的来源有、接口在同一赛事里一场都没有的（赛事、来源、队）：', len(t7), '；其中这个赛事接口有比赛的', sum(r[5] for r in t7), '；比赛靠技术数据那条线对上过接口的', sum(r[4] > 0 for r in t7))
with (OUT/'表七.csv').open('w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['赛事', '来源', '球队', '场', '其中靠索引或同场证明对上过接口的场', '这个赛事接口在库里有比赛']); [w.writerow(r) for r in sorted(t7, key=lambda r: (r[0], r[1], -r[3]))]
c7 = defaultdict(lambda: [0, 0, 0])
for l, s, n, k, v, a in t7: c7[l, s][0] += 1; c7[l, s][1] += k; c7[l, s][2] += v == 0
print('   按赛事、来源（队数, 队场, 一场都没对上过接口的队数）：', {f'{l}/{s}': tuple(v) for (l, s), v in sorted(c7.items(), key=lambda kv: -kv[1][0])})
print('   一场都没对上过接口的：', [(l, s, n, k) for l, s, n, k, v, a in sorted(t7, key=lambda r: -r[3]) if v == 0][:60])
