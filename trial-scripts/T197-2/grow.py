"""两批 241 个赛事的当季页：一页多大、一季有几个比赛日，照「每天刷」「每周一刷」各要往数据分支存多少；欧战、亚冠那些场次开球前，自己联赛有没有「还没刷到」的比赛。
用法：python3 -I grow.py <探路原件 zip> <batch.json> <d2> <rows.json>"""
import collections, datetime as dt, json, sys, zipfile
zp, bj, d, rj = sys.argv[1:5]
B = {b['code']: b for b in json.load(open(bj))}; z = zipfile.ZipFile(zp); t = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(dt.timezone.utc)
size = {}; days = collections.defaultdict(lambda: collections.Counter()); weeks = collections.defaultdict(lambda: collections.Counter()); play = collections.defaultdict(list)
for n in z.namelist():
    if not n.endswith('.json') or n.endswith('.meta.json'): continue
    raw = z.read(n); o = json.loads(raw)
    if not isinstance(o.get('response'), list) or not o['response'] or 'fixture' not in o['response'][0]: continue
    c = o['response'][0]['league']['id']
    if c not in B: continue
    size[c] = len(raw)
    for g in o['response']:
        k = t(g['fixture']['date']); m = k.strftime('%Y-%m'); days[m][c, k.date()] += 1; weeks[m][c, k.isocalendar()[:2]] += 1
        for s in ('home', 'away'): play[str(g['teams'][s]['id'])].append((k, c, g['fixture']['status']['short']))
print('页', len(size), '平均', round(sum(size.values()) / len(size) / 1e3), 'KB')
for m in sorted(days):
    if '2026-07' <= m <= '2027-05': print(m, '每天刷', round(sum(size[c] for c, _ in days[m]) / 1e6), 'MB', len(days[m]), '页', '每周刷', round(sum(size[c] for c, _ in weeks[m]) / 1e6), 'MB', len(weeks[m]), '页')
rows = json.load(open(rj)); num = collections.defaultdict(set)
for r in rows: num[r['canonical'][0]].add(r['number'])
T = {}
for l in open(d + '/teams.jsonl', encoding='utf-8'):
    i, n, a = json.loads(l)[:3]; T[i] = n
byprov = {f'apif:team:{q}': n for n, v in num.items() for q in v}
tot = miss = 0; per = collections.Counter(); ex = []
for l in open(d + '/matches.jsonl', encoding='utf-8'):
    r = json.loads(l); k = t(r[5])
    if r[1] == 'fd' or not dt.datetime(2026, 8, 1, tzinfo=dt.timezone.utc) <= k < dt.datetime(2026, 12, 27, tzinfo=dt.timezone.utc) or r[7] == 'cancelled': continue
    for i in r[3:5]:
        n = T[i]; n = byprov.get(n, n)
        if n not in num: continue
        lastmon = (k - dt.timedelta(days=k.weekday())).replace(hour=12, minute=0, second=0, microsecond=0)
        if lastmon > k: lastmon -= dt.timedelta(days=7)
        tot += 1; late = [x for q in num[n] for x in play[q] if lastmon - dt.timedelta(hours=2) <= x[0] < k - dt.timedelta(hours=3)]
        if late: miss += 1; per[r[2]] += 1; ex.append((r[0], r[2], n, k.strftime('%a %m-%d'), late[0][0].strftime('%a %m-%d')))
print('这些球队的场次（按边）', tot, '开球前一次周一刷以后，自己联赛又踢过的', miss, per.most_common(8)); print(ex[:8])
