"""同一届联赛里，同主同客出现两次以上的接口比赛编号（接口把一场记成两个编号）。只读。
用法：python3 -I dupfix.py <数据文件夹> <league_map.json> [赛事 赛季]"""
import collections, csv, json, sys
csv.field_size_limit(10 ** 8)
d = sys.argv[1]; want = tuple(sys.argv[3:5])
P = json.load(open(sys.argv[2], encoding='utf-8'))['providers']['apif']
CUPS = {'45', '48', '66', '81', '90', '96', '102', '105', '115', '137', '143', '73', '294', '46', '101'}
country = {k: (v.get('identity_country') or (v.get('config') or {}).get('api_country') or (v.get('config') or {}).get('country')) for k, v in P.items()}
R = {r[0]: r[3] for r in map(json.loads, open(d + '/match_rounds.jsonl', encoding='utf-8'))}
K = {r[0]: r for r in map(json.loads, open(d + '/matches.jsonl', encoding='utf-8'))}
S = {r[0]: r for r in map(json.loads, open(d + '/results.jsonl', encoding='utf-8'))}
rows = {}
for r in csv.DictReader(open(d + '/apif_identity_matches.csv', encoding='utf-8', newline='')):
    if r['league_id'] not in CUPS and country.get(r['league_id']) not in (None, 'World'): rows[r['provider_match_id']] = r
g = collections.defaultdict(list)
for k, r in rows.items(): g[r['league'], r['season'], r['home_provider_id'], r['away_provider_id']].append((r['kickoff_utc'], 'apif:' + k, r))
tot = collections.Counter(); both = collections.Counter(); show = []
for (lg, se, h, a), v in g.items():
    if len(v) > 1:
        v.sort(); fin = [x for x in v if x[1] in S]
        gap = (max(x[0] for x in v), min(x[0] for x in v))
        tot[lg, se] += 1
        if len(fin) > 1: both[lg, se] += 1
        if want == (lg, se): show.append(v)
print({k: (n, both[k]) for k, n in sorted(tot.items(), key=lambda x: -x[1])})
for v in show[:12]: print([(x[1], x[0][:16], x[2]['home'], x[2]['away'], S[x[1]][1:3] if x[1] in S else (K[x[1]][7] if x[1] in K else '库里没有'), R.get(x[1])) for x in v])
