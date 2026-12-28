"""开奖记录里印过、上一遍没找到证据的写法，再对一遍：这次对手只要在新名单里认得就算认得；两边都不认得的，要同一赛事、同一天、同一比分只有一场。认出来的再拿去认别的，直到不变。只读。
用法：python3 -I hist_rest.py <draws 文件夹> <hist_2004.json> <venues.jsonl> <d2> <api_football.json> <drafts> <out.json>"""
import collections, datetime as dt, glob, json, sys
dd, hp, vp, d, ap, dr, outp = sys.argv[1:8]; J = lambda p: json.load(open(p, encoding='utf-8')); L = lambda p: (json.loads(l) for l in open(p, encoding='utf-8')); D = lambda s: dt.date.fromisoformat(s[:10])
LG = {'欧冠': [2], '欧罗巴': [3], '欧协联': [848], '亚冠': [17, 18], '亚冠精英': [17], '亚冠2': [18], '亚冠乙': [18], '解放者杯': [13], '国王杯': [143], '英甲': [41], '英联赛杯': [48], '意甲': [135], '西甲': [140], '奥运男足': [480], '奥运女足': [524], '女世界杯': [8], '亚运男足': [1016], '非洲杯': [6]}
H = J(hp); want = {k for k, v in H.items() if not v['evidence']}
pid = collections.defaultdict(set)   # 名字 → 接口编号
api = J(ap); add = J(dr + '/final/2_api_football_add.json'); chg = {(c['league'], c['provider_team_id']): c['new'] for c in J(dr + '/final/2_api_football_change.json')}
for A, mine in ((api, 0), (add, 1)):
    for lg, v in A.items():
        for q, e in v.items():
            if isinstance(e, dict) and (mine or e.get('status') in ('approved', 'auto_verified')): pid[chg.get((lg, q), e['canonical'])].add(int(q)); pid[e['canonical']].add(int(q))
for k, v in H.items():
    for x in v['evidence']:
        if x.startswith('apif:team:'): pid[k].add(int(x[10:]))
        else: pid[k] |= pid.get(x, set())
for e in J(dr + '/official/nations_official.json'): pid[e['canonical']].add(int(e['provider_team_id']))
V = {}; EN = {}
for v in L(vp):
    if v[12] is not None: V[v[0]] = (v[1], v[4], v[5], v[7], v[12], v[13])
    EN.setdefault(v[5], v[6]); EN.setdefault(v[7], v[8])
sc = {r[0]: r[1:3] for r in L(d + '/results.jsonl')}
for r in L(d + '/apif_fixture_index.jsonl'):
    fx = json.loads(r[18]).get('fixture') if r[18] else None
    if not fx or int(r[0]) in V: continue
    t = fx['teams']; s = (fx.get('score') or {}).get('fulltime') or {}; EN.setdefault(t['home']['id'], t['home']['name']); EN.setdefault(t['away']['id'], t['away']['name'])
    g = [s.get('home'), s.get('away')] if s.get('home') is not None else sc.get(r[3])
    if g: V[int(r[0])] = (int(r[5]), r[7], t['home']['id'], t['away']['id'], *g)
by = collections.defaultdict(list)
for k, v in V.items(): by[v[1][:10], v[4], v[5]].append((k, *v))
G = []
for p in sorted(glob.glob(dd + '/draws-*.jsonl')):
    for r in L(p):
        for m in r.get('matches', []):
            if (m['home'] in want or m['away'] in want) and m['score'] and ':' in m['score'] and m['date']: G.append((r['issue_no'], m))
print('要对的场', len(G)); know = {}; votes = collections.defaultdict(collections.Counter); wit = collections.defaultdict(list)
def cands(m):
    h, a = m['score'].split(':'); out = []
    for k in (-1, 0, 1):
        for v in by.get(((D(m['date']) + dt.timedelta(k)).isoformat(), int(h), int(a)), ()):
            if m['league'] in LG and v[1] not in LG[m['league']]: continue
            sh = know.get(m['home']) or pid.get(m['home']); sa = know.get(m['away']) or pid.get(m['away'])
            if sh and v[3] not in sh or sa and v[4] not in sa: continue
            out.append((v, bool(sh) + bool(sa)))
    return out
done = set(); n = -1
while n != len(done):
    n = len(done)
    for i, (no, m) in enumerate(G):
        if i in done: continue
        c = cands(m); side = [x for x in c if x[1]]
        if len(c) == 1 and (side or m['league'] in LG):
            v, k = c[0]; done.add(i)
            for s, x in (('home', v[3]), ('away', v[4])):
                if m[s] in want: votes[m[s]][x] += 1; wit[m[s]].append(dict(date=m['date'], issue_no=no, league=m['league'], match_id='apif:%d' % v[0], opponent=m['away' if s == 'home' else 'home'], score=m['score'], seq=m['seq'], side=s, opponent_known=bool(k)))
    for k, c in votes.items():
        if len(c) == 1: know[k] = set(c)
res = {}
for k in sorted(want, key=lambda k: -H[k]['count']):
    c = votes.get(k); res[k] = dict(count=H[k]['count'], leagues=H[k]['leagues'], years=H[k]['years'], votes={str(q): [n, EN.get(q)] for q, n in (c or {}).items()}, matches=wit.get(k, []))
json.dump(res, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
print('认出来', sum(1 for r in res.values() if len(r['votes']) == 1), '两个以上', [(k, r['votes']) for k, r in res.items() if len(r['votes']) > 1])
names = {int(q): e['canonical'] for v in list(api.values()) + list(add.values()) for q, e in v.items() if isinstance(e, dict) and (e.get('status') != 'proposed' or 'evidence' in e)}
for k, r in res.items():
    if r['votes']: print(k, r['count'], {q: (n, e, names.get(int(q))) for q, (n, e) in r['votes'].items()}, '对手认得', sum(m['opponent_known'] for m in r['matches']), r['years'])
print('没认出来', [(k, r['count'], r['leagues'], r['years']) for k, r in res.items() if not r['votes']])
