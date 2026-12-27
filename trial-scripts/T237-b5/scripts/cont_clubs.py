"""洲际俱乐部赛事里，每一季有哪些「我们有它联赛」的球队：按联赛国家、赛季列出来，人眼对官方名单。只读。
用法：python3 -I cont_clubs.py <venues.jsonl> <league_map.json> <赛事编号,逗号>"""
import collections, json, sys
P = json.load(open(sys.argv[2], encoding='utf-8'))['providers']['apif']; want = {int(x) for x in sys.argv[3].split(',')}
CUPS = {2, 3, 848, 17, 18, 16, 13, 11, 15, 1168, 45, 48, 66, 81, 90, 96, 102, 105, 115, 137, 143, 73, 294, 46, 101, 10, 667, 531, 541, 772}
lgname = {int(k): (v.get('config') or {}).get('league') or k for k, v in P.items()}
rows = [json.loads(l) for l in open(sys.argv[1], encoding='utf-8')]
dom = collections.defaultdict(collections.Counter); nm = {}
for r in rows:
    for p, n in ((r[5], r[6]), (r[7], r[8])):
        nm[p] = n
        if r[1] not in CUPS and (P.get(str(r[1]), {}).get('config') or {}).get('kind', 'league') and r[1] not in want: dom[p][lgname.get(r[1], r[1])] += 1
tab = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
for r in rows:
    if r[1] in want:
        for p in (r[5], r[7]): tab[r[1]][r[2]][p] += 1
for lg in sorted(tab):
    print('##', lgname.get(lg, lg))
    for y in sorted(tab[lg]):
        by = collections.defaultdict(list)
        for p, n in tab[lg][y].items():
            c = [x for x in dom[p] if x not in ('世界杯', '亚洲杯', '国际友谊赛', '俱世界杯')]
            if c: by[dom[p].most_common(1)[0][0]].append('%s(%s)%d' % (nm[p], p, n))
        print(y, '；'.join('%s: %s' % (k, ', '.join(sorted(v))) for k, v in sorted(by.items())))
