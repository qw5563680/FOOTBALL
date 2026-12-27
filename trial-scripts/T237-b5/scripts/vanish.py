"""第六种查法：淘汰赛里赢了球、后面几轮却再没出现的球队（下一场多半记到了别的编号名下），和没踢过前一轮就冒出来的。只读。
用法：python3 -I vanish.py <venues.jsonl> <league_map.json> <数据文件夹> [赛事编号,逗号]"""
import collections, json, sys
from datetime import datetime
P = json.load(open(sys.argv[2], encoding='utf-8'))['providers']['apif']
name = {int(k): (v.get('config') or {}).get('league') or k for k, v in P.items()}
CUPS = [int(x) for x in sys.argv[4].split(',')] if len(sys.argv) > 4 else [45, 48, 46, 66, 81, 90, 96, 102, 105, 115, 137, 143, 73, 294, 101]
pens = {}
for l in open(sys.argv[3] + '/match_shootouts.jsonl', encoding='utf-8'):
    r = json.loads(l); pens[r[0]] = (r[3], r[4])
ts = lambda s: datetime.strptime(s[:10], '%Y-%m-%d')
cups = collections.defaultdict(list)
for l in open(sys.argv[1], encoding='utf-8'):
    r = json.loads(l)
    if r[1] in CUPS: cups[r[1], r[2]].append(r)
tot = 0
for (lg, y), rows in sorted(cups.items()):
    done = [r for r in rows if r[11] in ('FT', 'AET', 'PEN') and r[12] is not None]
    if not done: continue
    last_day = max(ts(r[4]) for r in rows); by = collections.defaultdict(list); nm = {}
    for r in rows:
        if r[11] in ('CANC', 'PST', 'ABD') and r[12] is None: continue
        by[r[5]].append(r); by[r[7]].append(r); nm[r[5]] = r[6]; nm[r[7]] = r[8]
    out = []
    for p, ms in by.items():
        ms.sort(key=lambda r: r[4]); m = ms[-1]
        if m[11] not in ('FT', 'AET', 'PEN') or m[12] is None or (m[3] or '').startswith(('Group', 'Final', '3rd', 'Northern', 'Southern', 'Relegation')): continue
        side = 0 if m[5] == p else 1; g = (m[12], m[13]); s = pens.get('apif:%d' % m[0])
        d = g[side] - g[1 - side] or (s[side] - s[1 - side] if s else 0)
        if d > 0 and (last_day - ts(m[4])).days > 6:
            # 两回合：对手后面还有比赛就算两回合输掉
            opp = m[7] if side == 0 else m[5]
            if any(x[4] > m[4] for x in by[opp]): out.append((m, p, opp, '对手反而还有')); continue
            out.append((m, p, opp, ''))
        elif d == 0 and not s and (last_day - ts(m[4])).days > 12:
            opp = m[7] if side == 0 else m[5]
            if not any(x[4] > m[4] for x in by[opp]) and p < opp: out.append((m, p, opp, '平了、没点球、两边都没了'))
    tot += len(out)
    if out: print('##', name.get(lg, lg), y, len(rows), '场，赢了没再出现', len(out))
    for m, p, opp, why in sorted(out, key=lambda x: x[0][4]):
        print('  ', m[0], m[4][:10], m[3], m[6], '%s:%s' % (m[12], m[13]), m[8], m[11], '｜', nm[p], p, why)
print('一共', tot)
