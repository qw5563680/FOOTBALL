"""T237-3：官方（竞彩赛果页、14 场往期开奖记录）印过中文名、库里却只有接口临时身份的球队 → 批准条目、建队清单、国家队批准条目、证据文件。只读。
每一支：竞彩这一年卖过的用竞彩简称；没卖过的用开奖记录里印得最多的写法。证据＝官方那一场和接口那一场日期、主客、90 分钟比分都一样，对手也认得。
用法：PYTHONPATH=<仓库>/src python3 -B mk_official.py <names310.json> <hist_2004.json> <jc_ids.json> <jcres.json> <d2> <league_map.json> <venues.jsonl> <数据提交号> <out 文件夹> <wiki_proof.json> <错号排除单，逗号隔开>"""
import collections, datetime as dt, hashlib, json, os, sys
from zucai.sources.teams import normalize_team
np, hp, ip, jp, d, lp, vp, commit, outd, wp, xp = sys.argv[1:12]; J = lambda p: json.load(open(p, encoding='utf-8')); L = lambda p: (json.loads(l) for l in open(p, encoding='utf-8')); sha = lambda b: hashlib.sha256(b).hexdigest()
FIVE = {565: ('BSC Young Boys', '年轻人', 755), 740: ('Antwerp', '安特卫普', 874), 550: ('Shakhtar Donetsk', '顿涅茨克矿工', 719), 556: ('Qarabag', '卡拉巴赫', 710), 3403: ('Pafos', '帕福斯', 760)}   # #497 那 5 支：条目用 #497 的（中文名换上），这里只出证据和建队清单
NAMES = J(np) + [dict(pid=p, row=v[2], jc_short=None, jc_full=None, printed=[], name=v[1]) for p, v in FIVE.items() if p not in {o['pid'] for o in J(np)}]
man = sha(open(d + '/feed_manifest.json', 'rb').read()); H = J(hp); IDS = {o['pid']: o for o in J(ip) if o['pid']}
BAD = {(e['league'], int(e['team_id'])): set(e.get('match_ids') or []) for f in xp.split(',') for e in (lambda q: q if isinstance(q, list) else q.get('exclusions', [q]))(J(f))}   # 接口用错号的那几场：不算这支队的
CODE = {}
for k, x in J(lp)['providers']['apif'].items():
    c = x.get('config') or {}; CODE[c.get('league') or x.get('league')] = k
SENIOR = {'欧国联', '世界杯', '欧洲杯', '非洲杯', '亚洲杯', '美洲杯', '国际友谊赛', '金杯赛', '东亚锦', '世预赛亚洲区', '世预赛欧洲区', '世预赛南美区', '世预赛洲际附加赛', '欧预赛', '国际足联系列赛'}
OTHERNAT = {'亚洲杯23', '奥运男足', '奥运女足', '女亚洲杯', '女东亚锦', '亚运男足', '亚运女足', '世界杯20', '欧锦赛21', 'U20亚洲杯'}
FULL = {'阿尔及利': '阿尔及利亚', '赤道几内': '赤道几内亚', '布基纳': '布基纳法索', '新喀里多': '新喀里多尼亚', '哥斯达': '哥斯达黎加'}   # 国家队写全名，竞彩的简称另记（照沙特、印尼的老做法）
EN = collections.defaultdict(collections.Counter)
for v in L(vp): EN[v[5]][v[6]] += 1; EN[v[7]][v[8]] += 1
want = {o['pid'] for o in NAMES}
for r in L(d + '/apif_fixture_index.jsonl'):
    if int(r[8]) in want or int(r[9]) in want:
        t = json.loads(r[18])['fixture']['teams']
        for s in ('home', 'away'): EN[t[s]['id']][t[s]['name']] += 1
import csv
SRC = collections.defaultdict(dict)
for r in csv.DictReader(open(d + '/apif_unmatched_teams.csv', encoding='utf-8')): SRC[int(r['team_id'])][r['league']] = r['english_name']
M = collections.defaultdict(lambda: collections.defaultdict(list)); rows = {o['row'] for o in NAMES}; ROWPID = {o['row']: o['pid'] for o in NAMES}
for r in L(d + '/matches.jsonl'):
    if r[7] != 'cancelled':
        for t in (r[3], r[4]):
            if t in rows and r[0] not in BAD.get((r[2], ROWPID.get(t)), ()): M[t][r[2]].append(r[5][:10])
import importlib.util
here = os.path.dirname(os.path.abspath(__file__)); spec = importlib.util.spec_from_file_location('sources', os.path.join(here, 'sources.py')); src = importlib.util.module_from_spec(spec); spec.loader.exec_module(src)
UCL = '2026–27_UEFA_Champions_League_qualifying'
PAGE = {673: ('Kairat 4–1 Sutjeska（2–1、2–0），和竞彩卖的 7 月 8 日 2:1、7 月 16 日 0:2 一样', [380]), 15847: ('KÍ 4–2 Atert Bissen（2–1、2–1），和竞彩卖的 7 月 8 日 2:1、7 月 16 日 1:2 一样', [381]), 701: ('KÍ 4–2 Atert Bissen（2–1、2–1），和竞彩卖的 7 月 8 日 2:1、7 月 16 日 1:2 一样', [381]), 354: ('Sabah 4–1 The New Saints（2–0、2–1），和竞彩卖的 7 月 8 日 2:0、7 月 15 日 1:2 一样', [368])}
PROOF = {o['provider_team_id']: o for o in J(wp).values()}
def proof(p):
    o = PROOF[p]; m = o['matched']; assert m and not o['unmatched'], p
    if 'says' in o: return o['title'], o['says'], sorted({i for x in m for i in x.get('raw_lines') or []}) or None, len(m)
    says = ('%s 赛季交叉表里 %s 的 %d 场比分，和开奖记录印的一样（%s 到 %s）' % (o['title'][:7], o['page_name'], len(m), m[0]['date'], m[-1]['date'])) if len(m) > 8 else '页面上 %s：' % o['page_name'] + '、'.join('%s %s对%s %s' % (x['date'], '主' if x['side'] == 'home' else '客', x['opponent'], x['score']) for x in m) + '，和开奖记录的日期、主客、比分一样'
    return o['title'], says, sorted({i for x in m for i in x['raw_lines']}), len(m)
HAVE = {int(q) for v in J(os.path.join(os.path.dirname(os.path.abspath(outd)), 'c45', 'entries_c45.json')).values() for q in v}
TWIN = {556: 'fdorg:team:611', 3403: 'fdorg:team:11034', 565: 'fdorg:team:1871'}   # football-data.org 那边的同一支（#497 核过）
TEAM = {}; ROW = {}
for i, n0, a0 in L(d + '/teams.jsonl'): TEAM[i] = n0; ROW[n0] = i
SC = {r[0]: '%s:%s' % (r[1], r[2]) for r in L(d + '/results.jsonl')}; GAMES = collections.defaultdict(list)
for r in L(d + '/matches.jsonl'):
    if r[1] != 'jc' and r[0] in SC and r[5] >= '2025-10-25':
        for t in (r[3], r[4]): GAMES[t].append(r)
RES = collections.defaultdict(list)
for r in J(jp):
    if r['sectionsNo999'] and ':' in r['sectionsNo999']: RES[r['homeTeamId']].append(r); RES[r['awayTeamId']].append(r)
ent = collections.defaultdict(dict); dec = []; nat = []; ev = []; later = []; tab = []; five = []
for o in NAMES:
    p, name = o['pid'], o['name']; lg = {k: v for k, v in M[o['row']].items()}; clubs = {k for k in lg if k not in SENIOR | OTHERNAT}; aside = {k: len(v) for k, v in lg.items() if clubs and k not in clubs}; lg = {k: v for k, v in lg.items() if k not in aside}; aside and print('俱乐部踢过国家队的友谊赛，那几场不登记', name, aside); j = IDS.get(p) if o['jc_short'] else None
    kind = '俱乐部' if clubs else '成年国家队' if set(lg) & SENIOR and not name.endswith(('23', '亚足', '女', '女足', '国奥')) else '少年队、女足'; assert not (clubs and set(lg) & (SENIOR | OTHERNAT)), (p, name, lg.keys())
    draws = [dict(m, printed_name=z[0]) for z in o['printed'] for m in H[z[0]]['evidence'].get('apif:team:%d' % p, [])]; draws += [dict(m, printed_name=name) for m in (H[name]['evidence'].get(FIVE[p][0], []) if p in FIVE else [])]; draws.sort(key=lambda m: m['date'], reverse=True)
    games = [dict(official_match_id=str(r['matchId']), date=r['matchDate'], league=r['leagueNameAbbr'], home=r['homeTeam'], away=r['awayTeam'], score=r['sectionsNo999']) for r in (RES[j['jc']] if j else [])]
    own = {o['row']} | ({ROW[TWIN[p]]} if p in TWIN else set()); stored = []
    for g in (RES[o_jc] if (o_jc := next((x['jc'] for x in J(ip) if x['short'] == o['jc_short']), None)) and p in TWIN else []):
        for t in own:
            for r in GAMES[t]:
                side = 'home' if r[3] == t else 'away'; opp = TEAM[r[4] if side == 'home' else r[3]]
                if abs((dt.date.fromisoformat(r[5][:10]) - dt.date.fromisoformat(g['matchDate'])).days) <= 1 and SC[r[0]] == g['sectionsNo999'] and opp == normalize_team(g['awayTeam' if side == 'home' else 'homeTeam']) and g[side + 'Team'] == o['jc_short']: stored.append(dict(official_match_id=str(g['matchId']), date=g['matchDate'], league=g['leagueNameAbbr'], home=g['homeTeam'], away=g['awayTeam'], score=g['sectionsNo999'], stored_match_id=r[0]))
    pf = proof(p) if p in PROOF else None; page = src.source(UCL, *PAGE[p]) if p in PAGE else src.source(*pf[:3]) if pf else None; npage = 2 if p in PAGE else pf[3] if pf else 0; page and pf and PROOF[p].get('also') and page.update(also=src.source(PROOF[p]['also']['title'], PROOF[p]['also']['says']))
    off = (j or {}).get('cancelled') or []; n = (j['same'] if j else 0) + len(draws) + len(stored) + npage + len(off); en = EN[p].most_common(1)[0][0]
    item = dict(provider_team_id=str(p), provider_name=en, canonical=FULL.get(name, name), printed=sorted({x for x in [o['jc_short'], o['jc_full'], *[z[0] for z in o['printed']], *([name] if p in FIVE else [])] if x}), kind=kind, project_row=o['row'], competitions={k: len(v) for k, v in lg.items()}, official_team_id=str(j['jc']) if j else None, result_pages=dict(same=j['same'], differ=j['differ'], sold=len(games), sample=games[:5], **(dict(cancelled=off) if off else {})) if j else None, draw_records=dict(matches=len(draws), first=draws[-1]['date'], last=draws[0]['date'], sample=draws[:4]) if draws else None, **(dict(stored_matches=stored) if stored else {}), **(dict(public_page=dict(page, matches=npage)) if page else {}))
    ev.append(item); tab.append((kind, name, en, sum(map(len, lg.values())), lg, n, bool(o['jc_short'])))
    if kind == '少年队、女足':
        (p in HAVE and print('库里已经有正式行、条目在 c45 里', name)) or p in HAVE or later.append(item); continue
    if kind == '成年国家队':
        ls = [k for k in lg if k in SENIOR]; nm = next(iter(SRC[p].values()), None); assert nm, (p, name)
        e = dict(provider_team_id=str(p), name=nm, canonical=FULL.get(name, name), **({'other_jc_names': [name]} if name in FULL else {}), status='proposed', binding_scope=dict(category='national/men/senior/standard', leagues=sorted(ls, key=lambda k: -len(lg[k]))), evidence=[dict(kind='national_provider_identity', provider_team_id=str(p), provider_name=nm, path='state/audit/apif_unmatched_teams.csv', data_commit=commit)]); nat.append(e); continue
    best = max(lg, key=lambda k: len(lg[k]))
    if p in FIVE: five.append(dict(action='create_first_team', provider='apif', provider_team_id=str(p), competition_id=CODE[best], category='club/men/senior/first', canonical=name, status='proposed', evidence=['NAME'])); continue
    for k, ds in lg.items():
        ent[k][str(p)] = dict(binding_scope=dict(category='club/men/senior/first', leagues=[k]), canonical=name, name=en, status='proposed', evidence=[dict(kind='owner_reviewed_same_provider_id', data_commit=commit, archive_manifest_sha256=man, provisional_team_row_id=str(o['row']), matches_in_league=len(ds), first_kickoff=min(ds), last_kickoff=max(ds)), 'NAME'])
    dec.append(dict(action='create_first_team', provider='apif', provider_team_id=str(p), competition_id=CODE[best], category='club/men/senior/first', canonical=name, status='proposed', evidence=['NAME']))
doc = json.dumps(dict(schema_version=1, data_commit=commit, archive_manifest_sha256=man, sources=['竞彩官方赛果页（数据分支 state/catalogue/**/jc/，2025-11-01 到 2026-11-18）', '中国体育彩票 14 场胜负彩往期开奖记录（数据分支 sfc/draws-*.jsonl，2004 年起）'], rule='官方那一场和接口那一场：同一天（前后差一天以内）、同一主客、90 分钟比分一样、对手也是同一支', teams=ev), ensure_ascii=False, indent=1) + '\n'
os.makedirs(outd, exist_ok=True); open(outd + '/t237-official-names.json', 'w', encoding='utf-8').write(doc); h = sha(doc.encode()); E = {e['provider_team_id']: e for e in ev}
def fill(p, xs): return [dict(kind='official_printed_name', path='data/identity_reviews/evidence/t237-official-names.json', sha256=h, printed_names=E[p]['printed'], result_page_matches=(E[p]['result_pages'] or {}).get('same', 0), draw_record_matches=(E[p]['draw_records'] or {}).get('matches', 0), **(dict(stored_matches=len(E[p]['stored_matches'])) if 'stored_matches' in E[p] else {}), **(dict(public_page_matches=E[p]['public_page']['matches']) if 'public_page' in E[p] else {}), **(dict(cancelled_sales=len(E[p]['result_pages']['cancelled'])) if (E[p]['result_pages'] or {}).get('cancelled') else {})) if x == 'NAME' else x for x in xs]
for es in ent.values():
    for p, e in es.items(): e['evidence'] = fill(p, e['evidence'])
for x in dec + five: x['evidence'] = fill(x['provider_team_id'], x['evidence'])
for f, body in (('entries_official.json', {k: dict(sorted(v.items(), key=lambda z: int(z[0]))) for k, v in sorted(ent.items())}), ('first_teams_official.json', dict(version=1, decisions=dec)), ('nations_official.json', nat), ('later_national_youth_women.json', later), ('first_teams_497.json', dict(version=1, decisions=five))):
    s = json.dumps(body, ensure_ascii=False, indent=1) + '\n'; open(outd + '/' + f, 'w', encoding='utf-8').write(s); print(f, len(body if isinstance(body, list) else body.get('decisions', body)), len(s.encode()), sha(s.encode())[:16])
print('证据', len(doc.encode()), h); K = collections.Counter(t[0] for t in tab); print(K, '条目', sum(map(len, ent.values())), '场（按组加）', sum(x['evidence'][0]['matches_in_league'] for es in ent.values() for x in es.values()))
one = [t[1] for t in tab if t[5] < 2 and t[0] != '少年队、女足']; print('只有一场见证的', len(one), '、'.join(one)); print('一场见证都没数到的', [(t[1], t[2]) for t in tab if t[5] == 0])
print('对不上的', [(e['canonical'], e['result_pages']['same'], e['result_pages']['differ']) for e in ev if e['result_pages'] and e['result_pages']['differ']]); print('少年队、女足', [t[1] for t in tab if t[0] == '少年队、女足'])
# #497 的 26 条：5 支换成官方印的中文名（重新请批），另外 11 条他批过的照抄
h5 = os.path.join(here, '..', 'drafts497'); CN = {v[0]: v[1] for v in FIVE.values()}
for f, key, out in (('api_football', None, 'entries_497.json'), ('football_data_org', {1871: 565, 1864: 740, 1887: 550, 611: 556, 11034: 3403}, 'fdorg_497.json')):
    a, b = J(f'{h5}/{f}.base.json'), J(f'{h5}/{f}.head.json'); new = collections.defaultdict(dict)
    for lg, v in b.items():
        for q, e in v.items():
            if a.get(lg, {}).get(q) == e: continue
            assert lg not in a or q not in a[lg], (lg, q)
            if e['canonical'] in CN:
                e = {k: x for k, x in e.items() if not k.startswith('approv')}; e.update(canonical=CN[e['canonical']], status='proposed'); p = str(key[int(q)] if key else int(q)); e['evidence'] = e['evidence'] + fill(p, ['x', 'NAME'])[1:]
            new[lg][q] = e
    s5 = json.dumps(new, ensure_ascii=False, indent=1) + '\n'; open(outd + '/' + out, 'w', encoding='utf-8').write(s5); print(out, {k: {q: (e['canonical'], e['status']) for q, e in v.items()} for k, v in new.items()}, sha(s5.encode())[:16])
