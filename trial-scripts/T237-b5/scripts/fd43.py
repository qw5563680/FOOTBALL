"""football-data 那边记成两份的 28 支：从数据分支的文件现数——接口那份（apif:team:<编号>）还在哪些赛事、英文名那份在哪些联赛、哪几个赛事已经有对照或排在认队清单里。只读。
用法：python3 -I fd43.py <数据文件夹> <api_football.json> <football_data_co_uk.json> <out.json>"""
import collections, csv, datetime as dt, json, sys
csv.field_size_limit(10 ** 8)
d, ap, fp, outp = sys.argv[1:5]
P = {"Cuiaba": 1193, "Ajaccio": 98, "Caen": 88, "Huddersfield": 37, "Boavista": 222, "America MG": 125, "Atletico GO": 144, "Bordeaux": 78, "Quevilly Rouen": 431, "Valenciennes": 105, "Reading": 53, "Rotherham": 73, "Plymouth": 1357, "Sport Recife": 123, "Goias": 151, "Nimes": 92, "Niort": 113, "Peterboro": 1350, "Avai": 145, "Criciuma": 140, "Concarneau": 1300, "Martigues": 3200, "Kumamoto": 314}
C = {"Sheffield Weds": (74, "谢周三"), "Blackpool": (1356, "布莱克浦"), "Barnsley": (747, "巴恩斯利"), "Wigan": (61, "维冈"), "Montedio Yamagata": (312, "山形山神")}
P = {**{k: (v, None) for k, v in P.items()}, **C}
A, F = json.load(open(ap, encoding='utf-8')), json.load(open(fp, encoding='utf-8'))
T = {}; name = {}
for r in map(json.loads, open(d + '/teams.jsonl', encoding='utf-8')): T[r[1]] = r[0]; name[r[0]] = r[1]
M = [r for r in map(json.loads, open(d + '/matches.jsonl', encoding='utf-8'))]
side = collections.defaultdict(list)
for r in M:
    side[r[3]].append(r); side[r[4]].append(r)
rev = {(r['league'], r['provider_team_id']): r for r in csv.DictReader(open(d + '/apif_identity_review.csv', encoding='utf-8', newline=''))}
en = collections.defaultdict(collections.Counter)
for r in csv.DictReader(open(d + '/apif_identity_matches.csv', encoding='utf-8', newline='')):
    en[r['home_provider_id']][r['home']] += 1; en[r['away_provider_id']][r['away']] += 1
out = []
for e, (p, f) in P.items():
    p = str(p); t = T.get('apif:team:' + p); fd = T.get(e); cn = T.get(f) if f else None
    lg = collections.defaultdict(list)
    for r in side.get(t, ()): lg[r[2]].append(r)
    fdl = collections.defaultdict(list)
    for r in side.get(fd, ()): fdl[r[2], r[1]].append(r)
    cnl = collections.Counter((r[2], r[1]) for r in side.get(cn, ()))
    row = dict(english=e, pid=p, chinese=f, provisional_row=t, fd_row=fd, formal_row=cn, api_name=en[p].most_common(3), leagues={}, fd_leagues={}, formal_leagues={'/'.join(k): v for k, v in cnl.items()})
    for l, v in sorted(lg.items()):
        st = A.get(l, {}).get(p, {}).get('status'); g = rev.get((l, p))
        row['leagues'][l] = dict(count=len(v), first=min(x[5] for x in v)[:10], last=max(x[5] for x in v)[:10], entry=st, review=(g['section'], g['reason'], g['closest_hours']) if g else None)
    for (l, s), v in sorted(fdl.items()): row['fd_leagues'][l + '/' + s] = dict(count=len(v), first=min(x[5] for x in v)[:10], last=max(x[5] for x in v)[:10], entry=F.get(l, {}).get(e, {}).get('status'))
    row['approved_elsewhere'] = [(l, A[l][p].get('canonical'), A[l][p].get('status')) for l in A if isinstance(A[l].get(p), dict)]
    out.append(row)
json.dump(out, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
n = 0
for r in out:
    need = [l for l, v in r['leagues'].items() if v['entry'] not in ('approved', 'auto_verified') and not (v['review'])]
    r['need'] = need; n += len(need)
    print(r['english'], r['pid'], r['chinese'] or '', '｜接口那份', {l: (v['count'], v['first'][:4], v['last'][:4], (v['review'] or [''])[0], v['entry'] or '') for l, v in r['leagues'].items()}, '｜英文名那份', {l: (v['count'], v['first'][:4], v['last'][:4], v['entry']) for l, v in r['fd_leagues'].items()}, '｜已批', r['approved_elsewhere'], '｜中文那份', r['formal_leagues'])
print('要写的接口条目', n)
