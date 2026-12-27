"""英冠、英超那一季的球队，在英足总杯里比「3rd Round」更早出场的（多半是同名的别家）。球队的联赛归属取库里 football-data 的英冠、英超行；编号对照取主干对照表、草稿、T256 证过的。只读。
用法：python3 -I champ_entry.py <数据文件夹> <主干 api_football.json> <草稿文件夹> <proved.json>"""
import collections, csv, glob, json, sys
csv.field_size_limit(10 ** 8)
d, main, drafts, proved = sys.argv[1:5]
T = {r[0]: r[1] for r in map(json.loads, open(d + '/teams.jsonl', encoding='utf-8'))}
R = {r[0]: r[3] for r in map(json.loads, open(d + '/match_rounds.jsonl', encoding='utf-8'))}
S = {r[0]: r for r in map(json.loads, open(d + '/results.jsonl', encoding='utf-8'))}
pid = collections.defaultdict(set)
for f in [main] + sorted(glob.glob(drafts + '/u*/entr*.json')):
    for l, e in json.load(open(f, encoding='utf-8')).items():
        if isinstance(e, dict):
            for k, x in e.items():
                if isinstance(x, dict) and x.get('canonical'): pid[x['canonical']].add(k)
for k, v in json.load(open(proved, encoding='utf-8')).items(): pid[v[1]].add(k.split(':')[-1])
top = collections.defaultdict(set)
for r in map(json.loads, open(d + '/matches.jsonl', encoding='utf-8')):
    if r[2] in ('英冠', '英超') and r[1] in ('fd', 'apif', 'jc'):
        y = int(r[5][:4]) - (r[5][5:7] < '07')
        top[y] |= {T[r[3]], T[r[4]]}
rows = {}
for r in csv.DictReader(open(d + '/apif_identity_matches.csv', encoding='utf-8', newline='')):
    if r['league_id'] == '45': rows[r['provider_match_id']] = r
print('季 → 球队数', {y: (len(v), sum(bool(pid[n]) for n in v)) for y, v in sorted(top.items())})
for y, names in sorted(top.items()):
    ids = {k: n for n in names for k in pid[n]}
    for k, r in rows.items():
        if int(r['season']) == y:
            rd = R.get('apif:' + k) or ''
            if rd.startswith(('1st', '2nd', 'Preliminary', 'Extra', '4th Round Qual', '3rd Round Qual', '1/128', 'Round of 128')):
                for p in (r['home_provider_id'], r['away_provider_id']):
                    if p in ids: print(y, 'apif:' + k, r['kickoff_utc'][:10], rd, r['home'], S.get('apif:' + k, [0, '-', '-'])[1:3], r['away'], '｜', p, ids[p])
