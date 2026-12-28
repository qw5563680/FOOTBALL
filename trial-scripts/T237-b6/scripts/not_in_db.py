"""接口存档页里踢完的比赛，库里一行都没有（也没并到别的行）的，逐场列出来，写明卡在哪。只读。用法：python3 -I not_in_db.py <venues.jsonl> <d2> <out.json>"""
import collections, csv, json, sys
vp, d, out = sys.argv[1:4]; M = {}; T = {}
for l in open(d + '/teams.jsonl', encoding='utf-8'): x = json.loads(l); T[x[0]] = x[1]
for l in open(d + '/matches.jsonl', encoding='utf-8'): r = json.loads(l); M[r[0]] = r
CP = {r[10] for r in M.values() if r[10]}; IDX = {}
for l in open(d + '/apif_fixture_index.jsonl', encoding='utf-8'): r = json.loads(l); IDX[str(r[0])] = r[3]
WHY = {}
for f, col in (('apif_suspected_duplicates.csv', None), ('apif_rejected_rows.csv', None), ('apif_held_unbound.csv', None)):
    rows = csv.reader(open(d + '/' + f, encoding='utf-8')); head = next(rows)
    for row in rows:
        x = dict(zip(head, row)); k = x['provider_match_id']
        WHY[k] = (f, x.get('reason') or '', x.get('candidates') or x.get('candidate_match_ids') or '')
got = []
for l in open(vp, encoding='utf-8'):
    v = json.loads(l); i = 'apif:%d' % v[0]
    if i in M or i in CP or IDX.get(str(v[0])): continue
    got.append(dict(fixture=v[0], league=v[1], season=v[2], round=v[3], date=v[4][:10], home=v[6], away=v[8], home_id=v[5], away_id=v[7], status=v[11], score=(v[12], v[13]), why=WHY.get(str(v[0]))))
json.dump(got, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(len(got), collections.Counter(g['status'] for g in got)); ft = [g for g in got if g['status'] in ('FT', 'AET', 'PEN')]
print('踢完的', len(ft), collections.Counter((g['why'] or ('没记录',))[0] for g in ft)); print(collections.Counter((g['why'] or ('', '没记录'))[1][:60] for g in ft).most_common(12))
print('踢完的，按赛事', collections.Counter(g['league'] for g in ft).most_common(40)); print('踢完的，按季', sorted(collections.Counter(g['season'] for g in ft).items()))
