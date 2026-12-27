"""列一个接口编号在某几天里的比赛（接口原名、对手、比分、轮次）：python3 -I rows.py <d> <编号> <从> <到> [赛事]"""
import csv, json, sys
csv.field_size_limit(10**8)
d, pid, a, b = sys.argv[1:5]; lg = sys.argv[5] if len(sys.argv) > 5 else None
S = {r[0]: r for r in map(json.loads, open(d + '/results.jsonl', encoding='utf-8'))}
R = {r[0]: r for r in map(json.loads, open(d + '/match_rounds.jsonl', encoding='utf-8'))}
seen = {}
for r in csv.DictReader(open(d + '/apif_identity_matches.csv', encoding='utf-8')):
    if pid in (r['home_provider_id'], r['away_provider_id']) and a <= r['kickoff_utc'][:10] <= b and (not lg or r['league'] == lg): seen[r['provider_match_id']] = r
for r in sorted(seen.values(), key=lambda r: r['kickoff_utc']):
    k = 'apif:' + r['provider_match_id']; s = S.get(k); t = R.get(k)
    print(k, r['league'], r['season'], r['kickoff_utc'][:16], f"{r['home']}({r['home_provider_id']}) {s[1]}:{s[2]}" if s else f"{r['home']}({r['home_provider_id']}) 没比分", f"{r['away']}({r['away_provider_id']})", t[3] if t else '没轮次')
