"""不管有没有正式名字：国内杯赛里输掉一轮以后，同一届又跟别的对手出场的编号全列出来（两回合、重赛按同一对手合起来算；平局又没有点球记录的不判）。只读。
用法：python3 -I knock_all.py <数据文件夹>"""
import collections, csv, json, sys
csv.field_size_limit(10 ** 8)
d = sys.argv[1]
S = {r[0]: r for r in map(json.loads, open(d + '/results.jsonl', encoding='utf-8'))}
R = {r[0]: r[3] for r in map(json.loads, open(d + '/match_rounds.jsonl', encoding='utf-8'))}
P = {}
for r in map(json.loads, open(d + '/match_shootouts.jsonl', encoding='utf-8')): P[r[0]] = (r[3], r[4])
CUPS = {'45', '48', '66', '81', '90', '96', '102', '105', '115', '137', '143', '73', '294', '46', '101'}
GROUP = ('Group', 'Regular', 'League Stage', 'League Phase')
rows = {}
for r in csv.DictReader(open(d + '/apif_identity_matches.csv', encoding='utf-8', newline='')):
    if r['league_id'] in CUPS: rows[r['provider_match_id']] = r
by = collections.defaultdict(list)
for k, r in rows.items():
    m = 'apif:' + k
    for p, o, side in ((r['home_provider_id'], r['away_provider_id'], 0), (r['away_provider_id'], r['home_provider_id'], 1)):
        by[r['league'], r['season'], p].append((r['kickoff_utc'], m, o, side, r))
f = lambda x: '%s %s %s(%s) %s %s(%s) [%s]' % (x[1], x[0][:10], x[4]['home'], x[4]['home_provider_id'], ('%s:%s%s' % (S[x[1]][1], S[x[1]][2], '（点球 %s:%s）' % P[x[1]] if x[1] in P else '')) if x[1] in S else '没比分', x[4]['away'], x[4]['away_provider_id'], R.get(x[1]))
n = 0; tot = collections.Counter()
for (lg, season, p), v in sorted(by.items()):
    v.sort()
    ties = []
    for x in v:
        rd = R.get(x[1]) or ''
        if any(g in rd for g in GROUP): continue
        if ties and ties[-1][0] == x[2]: ties[-1][1].append(x)
        else: ties.append([x[2], [x]])
    for i, (opp, legs) in enumerate(ties[:-1]):
        mine = other = 0; ok = True; pen = None
        for x in legs:
            s = S.get(x[1])
            if not s: ok = False; break
            a, b = (s[1], s[2]) if x[3] == 0 else (s[2], s[1])
            mine += a; other += b
            if x[1] in P: pen = P[x[1]] if x[3] == 0 else P[x[1]][::-1]
        if not ok: continue
        last = S[legs[-1][1]]; la, lb = (last[1], last[2]) if legs[-1][3] == 0 else (last[2], last[1])
        if pen: lost = pen[0] < pen[1]
        elif len(legs) == 1: lost = mine < other
        elif 'Replay' in (R.get(legs[-1][1]) or ''): lost = la < lb   # 英格兰重赛：看重赛那一场
        else: lost = mine < other
        if lost:
            n += 1; tot[lg] += 1
            print(lg, season, p, '｜输：', ' / '.join(f(x) for x in legs), '｜后来又：', ' / '.join(f(x) for x in ties[i + 1][1]))
            break
print('合计', n, dict(tot))
