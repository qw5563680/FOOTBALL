import json, sys, re, collections
rows = json.load(open(sys.argv[1]))
if isinstance(rows, dict):
    rows = list(rows.values())
flat = []
for r in rows:
    if isinstance(r, list):
        flat += r
    else:
        flat.append(r)
print(len(flat), min(r['matchDate'] for r in flat), max(r['matchDate'] for r in flat))
pat = re.compile(r'女|U\d\d|青|少年|奥运|亚运')
leagues = collections.Counter()
hit = collections.defaultdict(list)
for r in flat:
    text = ' '.join(str(r.get(k) or '') for k in ('leagueName', 'leagueNameAbbr', 'homeTeam', 'awayTeam', 'allHomeTeam', 'allAwayTeam'))
    if pat.search(text):
        leagues[(r['leagueName'], r['leagueNameAbbr'])] += 1
        hit[r['leagueNameAbbr']].append((r['matchDate'], r['allHomeTeam'], r['allAwayTeam']))
for k, v in leagues.most_common():
    print(v, k, hit[k[1]][0], hit[k[1]][-1])
print('全部赛事数', len({r['leagueNameAbbr'] for r in flat}))
