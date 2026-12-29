"""两家来源日子差 3～36 小时、同赛事同主客的比赛（球队先照「主干已批＋草稿」把接口的临时身份换成正式名）。只读。
用法：python3 -I pairs.py <数据文件夹> <api_football.json> <草稿，逗号隔开> <out.json>"""
import collections, datetime as dt, json, sys
d, ap, drafts, outp = sys.argv[1:5]
L = lambda n: (json.loads(l) for l in open(d + '/' + n, encoding='utf-8'))
T = {r[0]: r[1] for r in L('teams.jsonl')}; name2id = {n: i for i, n in T.items()}; R = {r[0]: r[1:3] for r in L('results.jsonl')}
canon = collections.defaultdict(set)
for D, st in [(json.load(open(ap, encoding='utf-8')), ('approved', 'auto_verified'))] + [(json.load(open(p, encoding='utf-8')), ('proposed',)) for p in drafts.split(',') if p]:
    for e in D.values():
        for k, v in e.items():
            if isinstance(v, dict) and v.get('status') in st and v.get('canonical'): canon[k].add(v['canonical'])
def real(i):
    n = T[i]
    if n.startswith('apif:team:'):
        c = canon.get(n[10:])
        if c and len(c) == 1 and next(iter(c)) in name2id: return name2id[next(iter(c))]
    return i
when = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00'))
G = collections.defaultdict(list)
for r in L('matches.jsonl'):
    if r[7] in ('finished', 'scheduled'): G[r[2], real(r[3]), real(r[4])].append(r)
out = []
for (lg, h, a), rows in G.items():
    for x in rows:
        if x[1] not in ('apif', 'fdorg'): continue
        for y in rows:
            if y[1] == x[1] or (y[1] in ('apif', 'fdorg') and y[0] < x[0]): continue
            gap = (when(x[5]) - when(y[5])).total_seconds() / 3600
            if 3 < abs(gap) <= 36: out.append(dict(league=lg, paid=x[0], other=y[0], home=T[h], away=T[a], paid_utc=x[5], other_utc=y[5], gap=round(gap, 2), paid_score=R.get(x[0]), other_score=R.get(y[0]), temp=[T[t] for t in (x[3], x[4]) if T[t].startswith('apif:team:')], status=[x[7], y[7]]))
out.sort(key=lambda o: (o['league'], o['paid_utc'])); json.dump(out, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('对', len(out), collections.Counter(o['league'] for o in out), '比分一样', sum(o['paid_score'] == o['other_score'] for o in out), '一边是临时身份', sum(bool(o['temp']) for o in out))
print(collections.Counter(o['paid_utc'][:4] for o in out)); print(collections.Counter(round(o['gap']) for o in out))
for o in out: print(o['league'], o['paid'], o['paid_utc'][:16], o['other'], o['other_utc'][:16], o['gap'], o['home'], o['away'], o['paid_score'], o['other_score'], '临时' if o['temp'] else '')
