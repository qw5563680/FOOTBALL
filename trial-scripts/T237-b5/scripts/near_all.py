"""不管有没有正式名字：同一个接口编号，两场（都有比分）开球相差不到 N 小时的全列出来（国际友谊赛、奥运、少年队赛事不看）。只读。
用法：python3 -I near_all.py <数据文件夹> [小时，默认 44]"""
import collections, csv, json, sys, datetime as dt
csv.field_size_limit(10 ** 8)
d = sys.argv[1]; H = float(sys.argv[2]) if len(sys.argv) > 2 else 44
S = {r[0]: r for r in map(json.loads, open(d + '/results.jsonl', encoding='utf-8'))}
R = {r[0]: r[3] for r in map(json.loads, open(d + '/match_rounds.jsonl', encoding='utf-8'))}
K = {r[0]: r for r in map(json.loads, open(d + '/matches.jsonl', encoding='utf-8'))}
SKIP = {'10', '480', '524', '532', '965', '490', '38', '803', '1245', '897', '1188', '1222'}
rows = {}
for r in csv.DictReader(open(d + '/apif_identity_matches.csv', encoding='utf-8', newline='')):
    if r['league_id'] not in SKIP: rows[r['provider_match_id']] = r
by = collections.defaultdict(list)
for k, r in rows.items():
    m = 'apif:' + k
    if m not in S: continue
    when = dt.datetime.fromisoformat(K[m][5].replace('Z', '+00:00')) if m in K else dt.datetime.fromisoformat(r['kickoff_utc'].replace('Z', '+00:00'))
    for p in (r['home_provider_id'], r['away_provider_id']): by[p].append((when, m, r))
out = []
for p, v in by.items():
    v.sort(key=lambda x: (x[0], x[1]))
    for a, b in zip(v, v[1:]):
        h = (b[0] - a[0]).total_seconds() / 3600
        if h < H: out.append((h, p, a, b))
out.sort(key=lambda x: (x[0], x[1]))
f = lambda x: '%s %s %s %s(%s) %s:%s %s(%s) [%s]' % (x[1], x[2]['league'], x[0].strftime('%Y-%m-%dT%H:%M'), x[2]['home'], x[2]['home_provider_id'], S[x[1]][1], S[x[1]][2], x[2]['away'], x[2]['away_provider_id'], R.get(x[1]))
print('对数', len(out), dict(collections.Counter((x[2][2]['league'], x[3][2]['league']) if x[2][2]['league'] <= x[3][2]['league'] else (x[3][2]['league'], x[2][2]['league']) for x in out).most_common(40)))
for h, p, a, b in out: print('%.1f' % h, p, '｜', f(a), '｜', f(b))
