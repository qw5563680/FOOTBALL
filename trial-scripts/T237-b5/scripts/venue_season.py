"""第七种查法：同一个编号，某一季的主场和它别的季、别的赛事全都对不上的（只看俱乐部赛事）。只读。
用法：python3 -I venue_season.py <venues.jsonl> <league_map.json> <数据文件夹> <主干 api_football.json> <草稿文件夹> <proved.json> [all]"""
import collections, csv, glob, json, re, sys, unicodedata
csv.field_size_limit(10 ** 8)
rowsp, mapp, d, mainp, drafts, provedp = sys.argv[1:7]; everything = len(sys.argv) > 7
P = json.load(open(mapp, encoding='utf-8'))['providers']['apif']
name = {int(k): (v.get('config') or {}).get('league') or k for k, v in P.items()}
SKIP = {1, 15, 1168, 10, 667, 531, 541, 480, 524, 4, 5, 6, 7, 9, 22, 29, 30, 31, 32, 33, 34, 35, 36, 37, 532, 38, 490, 803, 965, 1245, 897, 1188, 850, 916, 666, 13, 960}
formal = collections.defaultdict(set)
for f in [mainp] + glob.glob(drafts + '/u*/entr*.json'):
    for l, e in json.load(open(f, encoding='utf-8')).items():
        if isinstance(e, dict):
            for k, x in e.items():
                if isinstance(x, dict) and x.get('canonical') and k.isdigit(): formal[int(k)].add(x['canonical'])
for k, v in json.load(open(provedp, encoding='utf-8')).items(): formal[int(k.split(':')[1])].add(v[1])
STOP = {'stadium', 'stadion', 'estadio', 'municipal', 'stade', 'arena', 'park', 'field', 'ground', 'sports', 'centre', 'center', 'football', 'stadio', 'national', 'athletic', 'stadiumi', 'doutor', 'comunale', 'stadyumu', 'stadionul', 'gradski', 'olympic', 'olimpico', 'olimpiyskiy', 'county', 'province', 'complex', 'club', 'international', 'soccer', 'main', 'city'}
def toks(*s):
    out = set()
    for x in s:
        x = unicodedata.normalize('NFKD', x or '').encode('ascii', 'ignore').decode().lower()
        out |= {w for w in re.findall(r'[a-z]{4,}', x) if w not in STOP}
    return out
home = collections.defaultdict(lambda: collections.defaultdict(list))
for l in open(rowsp, encoding='utf-8'):
    r = json.loads(l)
    if r[1] in SKIP or not r[9] or 'Final' == (r[3] or '') or 'Semi' in (r[3] or ''): continue
    home[r[5]][int(r[4][:4])].append(r)
hits = []
for pid, ys in home.items():
    if len(ys) < 2: continue
    T = {y: set().union(*(toks(r[9], r[10]) for r in v)) for y, v in ys.items()}
    for y, v in ys.items():
        rest = set().union(*(T[k] for k in ys if k != y))
        by = collections.defaultdict(list)
        for r in v: by[r[1]].append(r)
        for lg, w in by.items():
            mine = set().union(*(toks(r[9], r[10]) for r in w))
            other = rest | set().union(*(toks(r[9], r[10]) for r in v if r[1] != lg)) if len(by) > 1 else rest
            if mine and not mine & other: hits.append((bool(formal.get(pid)), pid, y, lg, w, collections.Counter((r[9], r[10]) for k in ys if k != y for r in ys[k]).most_common(1)[0][0]))
print('对不上的（编号、年、赛事）', len(hits), '其中有正式名字的', sum(h[0] for h in hits))
for f, pid, y, lg, w, usual in sorted(hits, key=lambda h: (not h[0], str(name.get(h[3])), h[1], h[2])):
    if f or everything: print('正式' if f else '临时', name.get(lg, lg), pid, '/'.join(formal.get(pid, [])) or w[0][6], y, len(w), '场｜', '；'.join('%s %s %s %s:%s %s @%s/%s' % (r[0], r[4][:10], r[3], r[12], r[13], r[8], r[9], r[10]) for r in w[:2]), '｜平常', usual)
