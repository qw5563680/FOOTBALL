"""同一届杯赛、同一轮碰到两个不同对手的编号（小组赛、联赛阶段不看；全部杯赛和洲际赛）。只读。
用法：python3 -I twice.py <数据文件夹>"""
import collections, csv, json, sys
csv.field_size_limit(10 ** 8)
d = sys.argv[1]
S = {r[0]: r for r in map(json.loads, open(d + '/results.jsonl', encoding='utf-8'))}
R = {r[0]: r[3] for r in map(json.loads, open(d + '/match_rounds.jsonl', encoding='utf-8'))}
CUPS = {'45', '48', '66', '81', '90', '96', '102', '105', '115', '137', '143', '73', '294', '46', '101', '2', '3', '848', '17', '18', '16', '13', '15', '1168'}
rows = {}
for r in csv.DictReader(open(d + '/apif_identity_matches.csv', encoding='utf-8', newline='')):
    if r['league_id'] in CUPS: rows[r['provider_match_id']] = r
g = collections.defaultdict(list)
for k, r in rows.items():
    m = 'apif:' + k; rd = R.get(m)
    if not rd or any(x in rd for x in ('Group', 'Regular', 'League Stage', 'League Phase', 'Northern', 'Southern', '1st Round - ')): continue
    for p, o in ((r['home_provider_id'], r['away_provider_id']), (r['away_provider_id'], r['home_provider_id'])): g[r['league'], r['season'], rd, p].append((r['kickoff_utc'], m, o, r))
n = 0
for (lg, se, rd, p), v in sorted(g.items()):
    if len({x[2] for x in v}) > 1:
        n += 1; print(lg, se, p, '[%s]' % rd, ' / '.join('%s %s %s(%s) %s %s(%s)' % (x[1], x[0][:10], x[3]['home'], x[3]['home_provider_id'], '%s:%s' % tuple(S[x[1]][1:3]) if x[1] in S else '没比分', x[3]['away'], x[3]['away_provider_id']) for x in sorted(v)))
print('合计', n)
