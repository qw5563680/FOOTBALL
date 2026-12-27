"""国内杯赛里「编号给错」的第三种查法：同一级联赛的球队都从后面的轮次进来，只有一两支从更早的轮次就出场（多半是业余队、预备队被记成了职业队的编号）；
另查：同一轮碰两个不同的对手、输了以后更晚的轮次又出场（不管这支队有没有正式名字）。只读。
用法：python3 -I entry_round.py <数据文件夹> <league_map.json>"""
import collections, csv, json, sys, datetime as dt
csv.field_size_limit(10 ** 8)
d = sys.argv[1]
P = json.load(open(sys.argv[2], encoding='utf-8'))['providers']['apif']
country = {k: (v.get('identity_country') or (v.get('config') or {}).get('api_country') or (v.get('config') or {}).get('country')) for k, v in P.items()}
kind = {k: (v.get('config') or {}).get('api_type') for k, v in P.items()}
S = {r[0]: r for r in map(json.loads, open(d + '/results.jsonl', encoding='utf-8'))}
R = {r[0]: r[3] for r in map(json.loads, open(d + '/match_rounds.jsonl', encoding='utf-8'))}
SH = {}
for r in map(json.loads, open(d + '/match_shootouts.jsonl', encoding='utf-8')):
    SH.setdefault(r[0], r)
rows = {}
for r in csv.DictReader(open(d + '/apif_identity_matches.csv', encoding='utf-8', newline='')):
    rows[r['provider_match_id']] = r
CUPS = {'45', '48', '66', '81', '90', '96', '102', '105', '115', '137', '143', '73', '294', '46'}
LEAGUES = {k for k in {r['league_id'] for r in rows.values()} if k not in CUPS and k != '101' and country.get(k) not in (None, 'World')}
members = collections.defaultdict(set)      # (国家, 联赛, 年) → 编号
def years(r):  # 杯赛赛季和联赛赛季的年份对不上时（挪威杯、瑞典杯记成下一年），按开球日期找
    return r['kickoff_utc'][:10]
span = collections.defaultdict(lambda: ['9999', '0000'])
league_rows = collections.defaultdict(list)
for r in rows.values():
    if r['league_id'] in LEAGUES:
        k = (r['league_id'], r['season'])
        members[k] |= {r['home_provider_id'], r['away_provider_id']}
        span[k][0] = min(span[k][0], r['kickoff_utc'][:10]); span[k][1] = max(span[k][1], r['kickoff_utc'][:10])
cups = collections.defaultdict(list)
for r in rows.values():
    if r['league_id'] in CUPS:
        cups[r['league_id'], r['season']].append(r)
flag = []
for (cup, season), rs in sorted(cups.items(), key=lambda x: (int(x[0][0]), x[0][1])):
    by_round = collections.defaultdict(list)
    for r in rs:
        by_round[R.get('apif:' + r['provider_match_id'])].append(r['kickoff_utc'])
    order = {k: sorted(v)[len(v) // 2] for k, v in by_round.items() if k}
    seq = {k: i for i, k in enumerate(sorted(order, key=order.get))}
    first, played = {}, collections.defaultdict(list)
    for r in sorted(rs, key=lambda r: r['kickoff_utc']):
        k = R.get('apif:' + r['provider_match_id'])
        if k is None: continue
        for p in (r['home_provider_id'], r['away_provider_id']):
            first.setdefault(p, (k, r)); played[p].append((k, r))
    lo, hi = min(r['kickoff_utc'][:10] for r in rs), max(r['kickoff_utc'][:10] for r in rs)
    for (lg, ls), ids in members.items():
        if country.get(lg) != country.get(cup): continue
        a, b = span[lg, ls]
        if a > hi or b < lo: continue
        # 只拿和这届杯赛重合得最多的那个联赛赛季
        ov = (dt.date.fromisoformat(min(b, hi)) - dt.date.fromisoformat(max(a, lo))).days
        if ov < 60: continue
        entry = collections.Counter(first[p][0] for p in ids if p in first)
        n = sum(entry.values())
        if n < 8: continue
        main = min((k for k, v in entry.items() if v >= .3 * n), key=lambda k: seq[k], default=None)
        if main is None: continue
        for p in sorted(ids):
            if p in first and seq[first[p][0]] < seq[main]:
                early = [q for q in ids if q in first and first[q][0] == first[p][0]]
                if len(early) <= max(2, .12 * n):
                    k, r = first[p]; s = S.get('apif:' + r['provider_match_id'])
                    flag.append((cup, season, p, lg, ls, k, main, r, s, dict(entry), len(played[p])))
seen = set()
print('一、比同级球队早出场的：')
for cup, season, p, lg, ls, k, main, r, s, entry, n in flag:
    key = (cup, season, p)
    if key in seen: continue
    seen.add(key)
    print(rows[r['provider_match_id']]['league'], season, 'apif:' + r['provider_match_id'], r['kickoff_utc'][:16], '%s(%s) %s %s(%s)' % (r['home'], r['home_provider_id'], '%s:%s' % (s[1], s[2]) if s else '—', r['away'], r['away_provider_id']),
          '｜', p, '属', next(x['league'] for x in rows.values() if x['league_id'] == lg), ls, '｜在「%s」出场，同级多从「%s」进' % (k, main), entry, '这届一共 %d 场' % n)
print('合计', len(seen))
