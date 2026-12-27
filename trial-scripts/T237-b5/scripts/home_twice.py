"""同一项联赛同一季常规赛里，甲主场踢了乙两次、乙主场踢甲却一次没有 → 多半有一场主客写反（或同一场记了两遍）。只读。
用法：python3 -I home_twice.py <venues.jsonl> <league_map.json> <数据文件夹>"""
import collections, json, re, sys
V = [json.loads(l) for l in open(sys.argv[1], encoding='utf-8')]; d = sys.argv[3]
M = {}
for l in open(d + '/matches.jsonl', encoding='utf-8'):
    r = json.loads(l); M[r[0]] = r
S = collections.defaultdict(list)
for r in V:
    if r[11] in ('CANC', 'PST', 'ABD', 'TBD') or not re.match(r'(Regular Season|2nd Division|3\. Liga|League)', r[3] or '') and not re.search(r' - \d+$', r[3] or ''): continue
    if re.search(r'Group|Final|Play|Relegation|Championship|Preliminary|Qualif|League Stage', r[3] or ''): continue
    S[r[1], r[2]].append(r)
seen = 0
for (lg, season), rows in sorted(S.items()):
    P = collections.defaultdict(list)
    for r in rows: P[r[5], r[7]].append(r)
    teams = {t for k in P for t in k}; full = sum(1 for (a, b) in P if (b, a) in P and a < b); need = len(teams) * (len(teams) - 1) // 2
    if not need or full < 0.8 * need: continue          # 只看主客双循环的
    trip = sum(1 for k, v in P.items() if len(v) > 1)
    if trip > 0.15 * len(P): continue                    # 踢三四循环的不看
    for (a, b), v in sorted(P.items()):
        if len(v) > 1 and (b, a) not in P:
            seen += 1; print(lg, M.get('apif:%d' % v[0][0], [None, None, '?'])[2], season, v[0][6], '主场对', v[0][8], len(v), '次：', ' ； '.join('%d %s %s:%s @%s %s' % (r[0], r[4][:10], r[12] if len(r) > 12 else None, r[13] if len(r) > 13 else None, r[9], r[11]) for r in v))
print('一共', seen, '对')
