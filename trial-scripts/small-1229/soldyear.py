"""竞彩这一年（官网赛果页 2025-11-01～2026-11-18）在洲际赛、国内杯赛里卖过的球队，对到接口编号：同一赛事、日期前后一天、比分一样；先认只有一个对得上的，再拿认得的球队去认别的。
欧冠不在 845 页里，用登记的对照行＋库里的比分；预选赛没登记的几支照接口英文名对（写在 HAND）。
用法：python3 -I soldyear.py <jcres.json> <venues.jsonl> <数据文件夹 names6/d2> <out.json>"""
import collections, datetime as dt, json, sys
R = json.load(open(sys.argv[1], encoding='utf-8')); V = [json.loads(l) for l in open(sys.argv[2], encoding='utf-8')]
LG = {'欧冠': 2, '欧罗巴': 3, '欧协联': 848, '亚冠精英': 17, '亚冠乙': 18, '解放者杯': 13, '英联赛杯': 48, '英足总杯': 45, '英锦标赛': 46, '法国杯': 66, '德国杯': 81, '荷兰杯': 90, '意大利杯': 137, '日联赛杯': 101, '巴西杯': 73, '西国王杯': 143, '韩国杯': 294, '杯赛': 1168}
by = collections.defaultdict(list); D = lambda s: dt.date.fromisoformat(s[:10])
P = sys.argv[3]; score = {r[0]: r[1:3] for r in map(json.loads, open(P + '/results.jsonl', encoding='utf-8'))}
for l in open(P + '/apif_fixture_index.jsonl', encoding='utf-8'):
    r = json.loads(l)
    if r[5] == 2 and r[7] >= '2025-10-25' and r[3] in score:
        t = json.loads(r[18])['fixture']['teams']; V.append([r[0], 2, r[6], '', r[7], int(r[8]), t['home']['name'], int(r[9]), t['away']['name'], '', '', '', *score[r[3]]])
HAND = {'苏捷斯卡': 673, '杰尔': 2402, '克拉克斯维克': 701, '比森阿泰尔': 15847, '新圣徒': 354, '萨巴赫': 13976, '索菲亚列夫斯基': 646, '亚拉腊': 3683, '卡拉巴赫': 556}
for v in V:
    if v[1] in LG.values() and v[4] >= '2025-10-25': by[v[1]].append(v)
M = [r for r in R if r['leagueNameAbbr'] in LG]; know = {}; votes = collections.defaultdict(collections.Counter); left = M; name = {}
def cands(r, strict):
    L = LG[r['leagueNameAbbr']]; d = D(r['matchDate']); out = []
    for v in by[L]:
        if abs((D(v[4]) - d).days) > 1: continue
        if strict and r['sectionsNo999'] != f'{v[12]}:{v[13]}': continue
        h, a = know.get(r['homeTeamId']), know.get(r['awayTeamId'])
        if (h and h != v[5]) or (a and a != v[7]) : continue
        if not h and v[5] in know.values(): continue
        if not a and v[7] in know.values(): continue
        if not strict and not (h or a): continue
        out.append(v)
    return out
for turn in range(12):
    new = 0; rest = []
    for r in left:
        C = {(v[5], v[7]) for v in cands(r, True)} or {(v[5], v[7]) for v in cands(r, False)}
        if len(C) == 1:
            h, a = next(iter(C)); votes[r['homeTeamId']][h] += 1; votes[r['awayTeamId']][a] += 1; new += 1
        else: rest.append(r)
    for t, c in votes.items():
        p, n = c.most_common(1)[0]
        if len(c) == 1 and (n >= 2 or turn >= 3): know[t] = p
    left = rest
    print('第', turn + 1, '遍 对上', new, '没对上', len(left), '认得球队', len(know))
    if not new and turn > 4: break
zh = collections.defaultdict(collections.Counter); cnt = collections.Counter(); lg = collections.defaultdict(collections.Counter)
for r in M:
    for s in ('home', 'away'): t = r[s + 'TeamId']; zh[t][r['all' + s.capitalize() + 'Team']] += 1; cnt[t] += 1; lg[t][r['leagueNameAbbr']] += 1
EN = {}
for v in V: EN.setdefault(v[5], v[6]); EN.setdefault(v[7], v[8])
out = [dict(jc=t, name=zh[t].most_common(1)[0][0], count=cnt[t], leagues=dict(lg[t]), pid=know.get(t) or (votes[t].most_common(1)[0][0] if votes[t] else None) or HAND.get(zh[t].most_common(1)[0][0]), english=None, votes=dict(votes[t])) for t in cnt]
for o in out: o['english'] = EN.get(o['pid'])
json.dump(out, open(sys.argv[4], 'w', encoding='utf-8'), ensure_ascii=False)
print('球队', len(out), '没对上编号', [(o['name'], o['count'], o['leagues'], o['votes']) for o in out if not o['pid']])
print('一个写法两个编号', [(o['name'], o['votes']) for o in out if len(o['votes']) > 1])
