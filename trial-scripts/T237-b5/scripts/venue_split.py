"""第五种查法：同一个接口编号在不同赛事里的主场，城市和场地完全对不上的（没有联赛的球队也看）。只读。
用法：python3 -I venue_split.py <venues.jsonl> <league_map.json> <主干 api_football.json> <草稿文件夹> <proved.json> [all]"""
import collections, glob, json, re, sys, unicodedata
rowsp, mapp, mainp, drafts, provedp = sys.argv[1:6]; everything = len(sys.argv) > 6
P = json.load(open(mapp, encoding='utf-8'))['providers']['apif']
name = {int(k): (v.get('config') or {}).get('league') or k for k, v in P.items()}
formal = collections.defaultdict(set)
for f in [mainp] + glob.glob(drafts + '/u*/entr*.json'):
    for l, e in json.load(open(f, encoding='utf-8')).items():
        if isinstance(e, dict):
            for k, x in e.items():
                if isinstance(x, dict) and x.get('canonical') and k.isdigit(): formal[int(k)].add(x['canonical'])
for k, v in json.load(open(provedp, encoding='utf-8')).items(): formal[int(k.split(':')[1])].add(v[1])
STOP = {'stadium', 'stadion', 'estadio', 'municipal', 'stade', 'arena', 'park', 'field', 'ground', 'sports', 'centre', 'center', 'football', 'stadio', 'national', 'city', 'athletic', 'stadiumi', 'doutor', 'comunale', 'stadyumu', 'stadionul', 'gradski', 'olympic', 'olimpico', 'olimpiyskiy', 'county', 'province', 'complex', 'club', 'international', 'soccer', 'main', 'west', 'east', 'north', 'south', 'saint', 'town'}
def toks(*s):
    out = set()
    for x in s:
        x = unicodedata.normalize('NFKD', x or '').encode('ascii', 'ignore').decode().lower()
        out |= {w for w in re.findall(r'[a-z]{4,}', x) if w not in STOP}
    return out
home = collections.defaultdict(lambda: collections.defaultdict(list))
for l in open(rowsp, encoding='utf-8'):
    r = json.loads(l)
    if r[9] and 'Semi' not in (r[3] or '') and (r[3] or '') != 'Final' and r[1] not in (10, 667): home[r[5]][r[1]].append(r)
hits = []
for pid, c in home.items():
    if len(c) < 2: continue
    T = {lg: set().union(*(toks(r[9], r[10]) for r in v)) for lg, v in c.items()}
    for lg, v in c.items():
        rest = set().union(*(T[x] for x in c if x != lg)); n = sum(len(c[x]) for x in c if x != lg)
        bad = [r for r in v if not toks(r[9], r[10]) & rest]
        if bad and len(bad) == len(v) and n >= 2: hits.append((bool(formal.get(pid)), pid, lg, v, n, collections.Counter((r[9], r[10]) for x in c if x != lg for r in c[x]).most_common(1)[0][0]))
print('编号', len(home), '整项对不上的', len(hits), '其中有正式名字的', sum(h[0] for h in hits))
for f, pid, lg, v, n, usual in sorted(hits, key=lambda h: (not h[0], name.get(h[2], ''), h[1])):
    if f or everything: print('正式' if f else '临时', name.get(lg), pid, '/'.join(formal.get(pid, [])) or v[0][6], len(v), '场｜', '；'.join('%s %s %s %s:%s %s @%s/%s' % (r[0], r[4][:10], r[3], r[12], r[13], r[8], r[9], r[10]) for r in v[:3]), '｜别处', n, usual)
