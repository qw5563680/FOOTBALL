"""只读：翻原件，看首发、球员页两队有没有写反。用法：python3 -I look.py <目录> <zip名=场次> …"""
import json, sys, zipfile
d = sys.argv[1]
for a in sys.argv[2:]:
    z, f = a.split('='); zf = zipfile.ZipFile(f'{d}/{z}.zip')
    for n in zf.namelist():
        if 'stats-fixture-batch' not in n: continue
        page = json.loads(zf.read(n)); page = page.get('payload', page)
        hit = [r for r in page.get('response', []) if str(r['fixture']['id']) == f]
        if not hit: continue
        r = hit[0]; H, A = r['teams']['home'], r['teams']['away']
        print('==', f, r['fixture']['date'][:10], r['league']['name'], r['league']['round'], '|', H['id'], H['name'], r['goals']['home'], '-', r['goals']['away'], A['id'], A['name'])
        for b in r['lineups']: print('  首发', b['team']['id'], b['team']['name'], '教练', (b.get('coach') or {}).get('name'), b.get('formation'), [p['player']['name'] for p in b['startXI']][:6])
        for b in r['players']: print('  球员页', b['team']['id'], b['team']['name'], [p['player']['name'] for p in b['players']][:6])
        L = {b['team']['id']: {p['player']['id'] for p in b['startXI'] + b['substitutes']} for b in r['lineups']}
        P = {b['team']['id']: {p['player']['id'] for p in b['players']} for b in r['players']}
        for e in r['events']:
            if e['type'] not in ('Goal', 'Card'): continue
            t, p = e['team']['id'], e['player']['id']; o = ({H['id'], A['id']} - {t}).pop()
            w = lambda M: '自己队' if p in M.get(t, ()) else ('对面' if p in M.get(o, ()) else '都没有')
            print('  事件', e['time']['elapsed'], e['type'], e['detail'], e['team']['name'], e['player']['name'], '| 首发名单里在', w(L), '| 球员页里在', w(P) if P else '-')
        break
