"""联赛里每支队每季常规赛场数对不对得上：同一届里多一场、少一场的编号列出来（多半是同城、同名两队记错号）。只读。
用法：python3 -I counts.py <数据文件夹> <league_map.json>"""
import collections, csv, json, sys
csv.field_size_limit(10 ** 8)
d = sys.argv[1]
P = json.load(open(sys.argv[2], encoding='utf-8'))['providers']['apif']
CUPS = {'45', '48', '66', '81', '90', '96', '102', '105', '115', '137', '143', '73', '294', '46', '101'}
country = {k: (v.get('identity_country') or (v.get('config') or {}).get('api_country') or (v.get('config') or {}).get('country')) for k, v in P.items()}
R = {r[0]: r[3] for r in map(json.loads, open(d + '/match_rounds.jsonl', encoding='utf-8'))}
K = {r[0]: r[7] for r in map(json.loads, open(d + '/matches.jsonl', encoding='utf-8'))}
rows = {}
for r in csv.DictReader(open(d + '/apif_identity_matches.csv', encoding='utf-8', newline='')):
    if r['league_id'] not in CUPS and country.get(r['league_id']) not in (None, 'World'): rows[r['provider_match_id']] = r
g = collections.defaultdict(lambda: collections.defaultdict(list)); no = collections.Counter()
for k, r in rows.items():
    m = 'apif:' + k; rd = R.get(m)
    if rd is None: no[r['league'], r['season']] += 1; continue
    if not rd.startswith('Regular Season'): continue
    for p, n, side in ((r['home_provider_id'], r['home'], 'H'), (r['away_provider_id'], r['away'], 'A')): g[r['league'], r['season']][p].append((rd, m, side, n))
for (lg, se), t in sorted(g.items()):
    c = collections.Counter(len(v) for v in t.values()); mode, k = c.most_common(1)[0]
    odd = {p: len(v) for p, v in t.items() if len(v) != mode}
    # 同一轮出场两次的
    dbl = {p: [rd for rd, x in collections.Counter(x[0] for x in v).items() if x > 1] for p, v in t.items()}
    dbl = {p: v for p, v in dbl.items() if v}
    if odd or dbl:
        name = {p: v[0][3] for p, v in t.items()}
        print(lg, se, '队', len(t), '多数', mode, '×', k, '｜不一样的', {name[p] + '(' + p + ')': n for p, n in sorted(odd.items(), key=lambda x: x[1])} if len(odd) <= 8 else '%d 支' % len(odd), '｜同一轮两场的', {name[p] + '(' + p + ')': len(v) for p, v in dbl.items()} if len(dbl) <= 6 else '%d 支' % len(dbl), '｜缺轮次', no[lg, se])
