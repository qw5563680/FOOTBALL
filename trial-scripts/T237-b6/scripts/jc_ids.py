"""竞彩这一年（官网赛果页）卖过的每一支队对到接口编号：同一赛事、日期前后一天、90 分钟比分一样、另一队也对得上；只有一个对得上的先认，认得的队再去认别的，最后每一场都要对得上。只读。
用法：python3 -I jc_ids.py <jcres.json> <venues.jsonl> <d2（索引行、比分）> <three.jsonl> <out.json>"""
import collections, datetime as dt, json, sys
jp, vp, d, tp, outp = sys.argv[1:6]; L = lambda p: (json.loads(l) for l in open(p, encoding='utf-8')); D = lambda s: dt.date.fromisoformat(s[:10])
LG = {'欧冠': [2], '欧罗巴': [3], '欧协联': [848], '亚冠精英': [17], '亚冠乙': [18], '解放者杯': [13], '英联赛杯': [48], '英足总杯': [45], '英锦标赛': [46], '法国杯': [66], '德国杯': [81], '荷兰杯': [90], '意大利杯': [137], '日联赛杯': [101], '巴西杯': [73], '西国王杯': [143], '韩国杯': [294], '杯赛': [1168],
      '英甲': [41], '日乙': [99], '日职': [98], '韩职': [292], '德乙': [79], '荷乙': [89], '沙职': [307], '澳超': [188], '挪超': [103], '瑞超': [113], '芬超': [244], '美职': [253], '国际赛': [10, 1222, 916], '世界杯': [1], '世预赛': [29, 30, 31, 32, 33, 34, 37], '非洲杯': [6], '亚洲杯23': [532], '女亚洲杯': [897], '亚运男足': [803], '亚运女足': [1245], '欧国联': [5],
      '意超杯': [547], '西超杯': [556], '欧超杯': [531], '英社区盾': [528], '德超杯': [529], '英超': [39], '西甲': [140], '意甲': [135], '德甲': [78], '法甲': [61], '荷甲': [88], '葡超': [94], '英冠': [40], '法乙': [62], '巴甲': [71]}
V = {}
for v in L(vp):
    if v[4] >= '2025-10-25' and v[12] is not None: V[v[0]] = (v[1], v[4], v[5], v[6], v[7], v[8], v[12], v[13])
score = {r[0]: r[1:3] for r in L(d + '/results.jsonl')}
for r in L(d + '/apif_fixture_index.jsonl'):
    if r[7] >= '2025-10-25' and int(r[0]) not in V and r[3] in score:
        t = json.loads(r[18])['fixture']['teams']; V[int(r[0])] = (r[5], r[7], int(r[8]), t['home']['name'], int(r[9]), t['away']['name'], *score[r[3]])
for r in L(tp):
    f = r.get('fixture') if isinstance(r, dict) else None
    if f and r['goals']['home'] is not None and f['id'] not in V:
        s = r['score']['fulltime']; V[f['id']] = (r['league']['id'], f['date'], r['teams']['home']['id'], r['teams']['home']['name'], r['teams']['away']['id'], r['teams']['away']['name'], s['home'], s['away'])
by = collections.defaultdict(list)
for k, v in V.items(): by[v[0]].append((k, *v))
R = [r for r in json.load(open(jp, encoding='utf-8')) if r['sectionsNo999'] and ':' in r['sectionsNo999']]; un = collections.Counter(r['leagueNameAbbr'] for r in R if r['leagueNameAbbr'] not in LG)
know = {}; votes = collections.defaultdict(collections.Counter); match = {}; EN = {}
for v in V.values(): EN.setdefault(v[2], v[3]); EN.setdefault(v[4], v[5])
def cands(r):
    out = []; day = D(r['matchDate']); h, a = know.get(r['homeTeamId']), know.get(r['awayTeamId'])
    for lg in LG.get(r['leagueNameAbbr'], ()):
        for v in by[lg]:
            if abs((D(v[2]) - day).days) <= 1 and '%s:%s' % (v[7], v[8]) == r['sectionsNo999'] and h in (None, v[3]) and a in (None, v[5]): out.append(v)
    return out
left = R
for turn in range(15):
    rest = []; new = 0
    for r in left:
        c = cands(r)
        if len({(v[3], v[5]) for v in c}) == 1:
            v = c[0]; match[r['matchId']] = v[0]; votes[r['homeTeamId']][v[3]] += 1; votes[r['awayTeamId']][v[5]] += 1; new += 1
        else: rest.append(r)
    for t, c in votes.items():
        (p, n), *more = c.most_common(2)
        if n >= 2 and (not more or n >= 4 * more[0][1]) or (turn >= 4 and not more): know[t] = p
    left = rest; print('第', turn + 1, '遍 新对上', new, '还剩', len(left), '认得的队', len(know))
    if not new and turn > 5: break
# 复查：认定以后，每一场两边都要落在同一场接口比赛上
name = {}; cnt = collections.defaultdict(collections.Counter); good = collections.Counter(); bad = collections.defaultdict(list); full = {}
for r in R:
    h, a = r['homeTeamId'], r['awayTeamId']
    for t, s in ((h, 'home'), (a, 'away')): name[t] = r[s + 'Team']; full[t] = r['all' + s.capitalize() + 'Team']; cnt[t][r['leagueNameAbbr']] += 1
    if h in know and a in know:
        hit = [v for lg in LG.get(r['leagueNameAbbr'], ()) for v in by[lg] if v[3] == know[h] and v[5] == know[a] and abs((D(v[2]) - D(r['matchDate'])).days) <= 1]
        if hit and '%s:%s' % (hit[0][7], hit[0][8]) == r['sectionsNo999']: good[h] += 1; good[a] += 1
        else:
            for t in (h, a): bad[t].append((r['matchDate'], r['leagueNameAbbr'], r['homeTeam'], r['sectionsNo999'], r['awayTeam'], [(v[0], v[7], v[8]) for v in hit]))
out = [dict(jc=t, short=name[t], full=full[t], leagues=dict(cnt[t]), pid=know.get(t), english=EN.get(know.get(t)), same=good[t], differ=len(bad[t])) for t in name]
json.dump(out, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('没列的赛事', dict(un), '｜球队', len(out), '认得', sum(o['pid'] is not None for o in out), '｜同一编号两支竞彩队', [(p, [o['short'] for o in out if o['pid'] == p]) for p, k in collections.Counter(o['pid'] for o in out if o['pid']).items() if k > 1])
print('没认出', [(o['short'], o['leagues']) for o in out if o['pid'] is None])
b = {}; 
for t, xs in bad.items():
    for x in xs: b[x[:5]] = x
skip = ('英冠', '法乙', '巴甲'); c = [x for x in sorted(b.values()) if x[1] not in skip]; print('认了以后对不上的场', len(b), '；除掉没有赛程页的英冠、法乙、巴甲', len(c)); [print('  ', *x) for x in c]
