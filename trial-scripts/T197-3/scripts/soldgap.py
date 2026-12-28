"""一年里卖过的洲际赛球队：自己国家的联赛库里有没有；没有的，探路里在哪个联赛。用法：python3 -I soldgap.py <soldyear.json> <clubs_missing.json> <探路目录> <venues.jsonl>"""
import collections, json, sys
S = json.load(open(sys.argv[1], encoding='utf-8')); M = json.load(open(sys.argv[2], encoding='utf-8')); d = sys.argv[3]
rows = {r['league_id']: r for r in json.load(open(d + '/summary.json', encoding='utf-8'))['leagues']}; T = json.load(open(d + '/teams.json', encoding='utf-8'))
miss = {p: c for c in M for p in c['pids']}; now = {p for c in M if c['on_sale'] for p in c['pids']}
gap = [o for o in S if o['pid'] in miss]; print('卖过的球队', len(S), '；自己的国内联赛没采的', len(gap), '；其中 9 月以来又卖过的', sum(o['pid'] in now for o in gap))
LG = collections.defaultdict(list); no = []
for o in gap:
    L = [a['league_id'] for a in T.get(str(o['pid']), ()) if rows[a['league_id']]['type'] == 'League' and rows[a['league_id']]['outcome'] == 'complete']
    if not L: no.append((o['name'], o['english'], o['pid'], o['count']))
    for l in L: LG[l].append(f"{o['name']}{o['count']}")
print('探路里找不到联赛的', no)
for l, v in sorted(LG.items(), key=lambda x: rows[x[0]]['country']): r = rows[l]; print(f"{r['country']} {r['name']}[{l}] {r['season']} {r['fixtures']}场 {r['teams']}队：", '、'.join(v))
extra = [c for c in M if c['on_sale'] and not set(c['pids']) & {o['pid'] for o in S}]; print('9 月以来在卖、不在上面这份里的', [(c['name'], c['pids'], c['sold_in']) for c in extra])
json.dump(sorted(LG), open(d + '/year_leagues.json', 'w'))
