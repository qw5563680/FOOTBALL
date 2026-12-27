"""第四种查法：杯赛、洲际赛里的「主场」场地，在这支队前后一季的联赛主场里从来没出现过（城市也对不上）的，按编号列出来。只读。
用法：python3 -I venue_check.py <venues.jsonl> <league_map.json> <数据文件夹>"""
import collections, json, re, sys, unicodedata
P = json.load(open(sys.argv[2], encoding='utf-8'))['providers']['apif']
CUPS = {45, 48, 66, 81, 90, 96, 102, 105, 115, 137, 143, 73, 294, 46, 101}
CONT = {2, 3, 848, 17, 18, 16, 13}
country = {int(k): (v.get('identity_country') or (v.get('config') or {}).get('api_country') or (v.get('config') or {}).get('country')) for k, v in P.items()}
def norm(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()
    return {w for w in re.findall(r'[a-z0-9]{4,}', s) if w not in {'stadium', 'stadion', 'estadio', 'municipal', 'stade', 'arena', 'park', 'field', 'ground', 'sports', 'centre', 'center', 'football', 'stadio', 'national', 'city', 'athletic', 'stadiumi', 'doutor', 'comunale', 'stadyumu'}}
rows = [json.loads(l) for l in open(sys.argv[1], encoding='utf-8')]
home = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
for r in rows:
    lg = r[1]
    if lg not in CUPS and lg not in CONT and country.get(lg) not in (None, 'World') and r[9]: home[r[5]][int(r[4][:4])][(r[9], r[10])] += 1
flag = collections.defaultdict(list); seen = 0
for r in rows:
    if r[1] in CUPS | CONT and r[9] and r[5] in home:
        rd = r[3] or ''
        if rd in ('Final', 'Semi-finals', 'Final Stages', 'Finals') or 'Semi' in rd: continue
        if r[1] in (17, 18) and r[2] in (2020, 2021, 2022): continue
        y = int(r[4][:4]); use = collections.Counter()
        for k in (y - 1, y, y + 1): use.update(home[r[5]].get(k, {}))
        if sum(use.values()) < 8: continue
        seen += 1
        mine = norm(r[9]) | norm(r[10]); ok = False
        for (v, c), n in use.items():
            if v == r[9] or (norm(v) & norm(r[9])) or (norm(c) and norm(c) & mine) or (norm(r[10]) & (norm(v) | norm(c))): ok = True; break
        if not ok: flag[r[5], r[1]].append((r, use.most_common(1)[0][0]))
print('看了', seen, '场，对不上', sum(len(v) for v in flag.values()), '场', len(flag), '组')
for (pid, lg), v in sorted(flag.items(), key=lambda x: (x[0][1], -len(x[1]))):
    r, u = v[0]
    print((P[str(lg)].get('config') or {}).get('league'), pid, r[6], len(v), '场｜', '；'.join('%s %s %s %s:%s %s @%s/%s' % (x[0][0], x[0][4][:10], x[0][3], x[0][12], x[0][13], x[0][8], x[0][9], x[0][10]) for x in v[:4]), '｜平常', u)
