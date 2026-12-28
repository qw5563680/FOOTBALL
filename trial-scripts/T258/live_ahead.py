"""日报两行：拿真出过的预测照规矩挑一遍（只读，不联网）。
用法：python3 -I live_ahead.py <目录：fc/forecasts、data/*.csv、data/results_jc.jsonl、data/matches_jc.jsonl> [只看哪个模型]
规矩：竞彩日当天 11:00 以后第一班有当天价钱的预测定；只看模型自己最看好的那个结果，模型的概率比赔率换算的高十个百分点以上（赔率先去掉竞彩抽的那一份）；按模型的概率从高往低排；
单关＝第一场开单关的；二串一＝前两场能串的（四支不同的队）。"""
import collections, csv, datetime as dt, glob, json, os, sys
csv.field_size_limit(10**8)
root = sys.argv[1]; only = sys.argv[2] if len(sys.argv) > 2 else None
BJ = dt.timezone(dt.timedelta(hours=8))
def t(s): return dt.datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(BJ)
cat = {}
for p in sorted(glob.glob(root + '/data/jc_catalog_*.csv')):
    for r in csv.DictReader(open(p, encoding='utf-8')):
        try: pools = json.loads(r['poolList'] or '[]')
        except Exception: pools = []
        had = [x for x in (pools if isinstance(pools, list) else []) if str(x.get('poolCode', '')).lower() == 'had']
        m = cat.setdefault(r['match_id'], [])
        m.append((t(r['captured_utc']), r['business_date'], had[0].get('bettingSingle') if had else None, had[0].get('bettingAllup') if had else None))
for v in cat.values(): v.sort()
res = {r[0]: r for r in map(json.loads, open(root + '/data/results_jc.jsonl'))}
teams = {r[0]: (r[3], r[4], r[7]) for r in map(json.loads, open(root + '/data/matches_jc.jsonl'))}
runs = collections.defaultdict(list); meta = {}
for p in glob.glob(root + '/fc/forecasts/*/*/forecast.json'):
    d = json.load(open(p)); run = p.split('/')[-2]
    runs[run] += d['predictions']; g = t(d['generated_utc'])
    if run not in meta or g > meta[run][0]: meta[run] = (g, t(d['as_of_utc']), d.get('formal_model'), d.get('formal_model_version'), d.get('mode'))
order = sorted(runs, key=lambda r: meta[r][0])
days = sorted({v[-1][1] for v in cat.values()})
first = dt.date(2026, 11, 2); stat = collections.Counter(); led = {'单关': [], '二串一': []}; out = []
age = collections.Counter()
for ds in days:
    day = dt.date.fromisoformat(ds)
    if day < first: continue
    opening = dt.datetime.combine(day, dt.time(11), BJ); end = opening + dt.timedelta(days=1)
    todays = [m for m, v in cat.items() if v[-1][1] == ds]
    pick = None; seen = 0
    for run in order:
        g, a, name, ver, mode = meta[run]
        if not opening <= g < end: continue
        seen += 1; rows = []; fresh = 0
        for r in runs[run]:
            m = r['match_id']
            if m not in todays or r['status'] != 'predicted' or not r.get('model_probabilities'): continue
            mk = r.get('market') or {}
            if mk.get('source') != 'stored_had_snapshot' or not mk.get('prices'): continue
            if t(r['kickoff_utc']) <= g: continue
            snap = t(mk['snapshot_utc'])
            if snap < dt.datetime.combine(day, dt.time(0), BJ): stat['价钱是前一天的'] += 1; continue
            fresh += 1
            c = [x for x in cat[m] if x[0] <= a]
            single = next((x[2] for x in reversed(c) if x[2] is not None), None); allup = next((x[3] for x in reversed(c) if x[3] is not None), None)
            md, px = r['model_probabilities'], mk['prices']; inv = {k: 1 / v for k, v in px.items()}; s = sum(inv.values()); mp = {k: v / s for k, v in inv.items()}
            x = max('hda', key=lambda k: (md[k], k)); y = max('hda', key=lambda k: (mp[k], k))
            rows.append(dict(id=m, top=sum(v == md[x] for v in md.values()) == 1, x=x, sp=px[x], p=md[x], md=md[x], mp=mp[x], single=single, allup=allup, home=r['home'], away=r['away'], lg=r['league'], n=len(rows)))
        if fresh: pick = (run, g, name, ver, rows, fresh); break
    if not seen: stat['当天没有班'] += 1; out.append((ds, len(todays), '没有班')); continue
    if not pick: stat['没有当天的价'] += 1; out.append((ds, len(todays), '没有当天的价')); continue
    run, g, name, ver, rows, fresh = pick
    if only and (ver or name) != only: continue
    stat['有班的天'] += 1
    good = sorted([r for r in rows if r['top'] and r['md'] - r['mp'] >= .1 - 1e-9], key=lambda r: (-r['md'], r['id']))
    one = next((r for r in good if r['single'] == 1), None); al = [r for r in good if r['allup'] == 1]; two = None
    for i in range(len(al)):
        for j in range(i + 1, len(al)):
            if len({*teams[al[i]['id']][:2], *teams[al[j]['id']][:2]}) == 4: two = (al[i], al[j]); break
        if two: break
    def won(r):
        q = res.get(r['id'])
        return None if q is None else r['x'] == ('h' if q[1] > q[2] else 'a' if q[1] < q[2] else 'd')
    def txt(r): return f"{r['home']}-{r['away']} {dict(h='主胜',d='平',a='客胜')[r['x']]} {r['md']:.3f}/{r['mp']:.3f} {r['sp']} {'中' if won(r) else '没中' if won(r) is False else '没赛果'}"
    if any(r['single'] == 1 for r in rows): stat['有开单关的天'] += 1
    if one: led['单关'].append((ds, won(one), one['sp'])); stat['挑得出单关的天'] += 1
    if two: led['二串一'].append((ds, None if None in (won(two[0]), won(two[1])) else won(two[0]) and won(two[1]), two[0]['sp'] * two[1]['sp'])); stat['挑得出二串一的天'] += 1
    out.append((ds, len(todays), g.strftime('%m-%d %H:%M'), ver or name, f'有价 {fresh} 场，合条件 {len(good)}', '单关：' + (txt(one) if one else '没有'), '二串一：' + ('＋'.join(map(txt, two)) if two else '没有')))
for o in out: print(*o, sep=' | ')
print(dict(stat))
for k, v in led.items():
    done = [x for x in v if x[1] is not None]; n = len(done); hit = sum(x[1] for x in done); back = sum(x[2] for x in done if x[1])
    print(k, '挑了', len(v), '有结果', n, '中', hit, '每投 100 收回', round(100 * back / n, 1) if n else None)
