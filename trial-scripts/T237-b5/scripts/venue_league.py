"""第八种查法：同一项联赛同一季里，某支队只有一两个主场放在「别人的主场」（别的队那一季的常用主场）——像洛城银河那场其实是 LAFC 的比赛。只读。
用法：python3 -I venue_league.py <venues.jsonl> <league_map.json> <matches.jsonl> [最多几场，默认 2]"""
import collections, json, re, sys, unicodedata
V = [json.loads(l) for l in open(sys.argv[1], encoding='utf-8')]
LM = json.load(open(sys.argv[2], encoding='utf-8')); top = int(sys.argv[4]) if len(sys.argv) > 4 else 2
M = {}
for l in open(sys.argv[3], encoding='utf-8'):
    r = json.loads(l)
    if r[1] == 'apif': M[int(r[0][5:])] = r
def norm(x):
    x = unicodedata.normalize('NFKD', x or '').encode('ascii', 'ignore').decode().lower()
    x = re.sub(r'\(.*?\)', ' ', x)
    return ' '.join(w for w in re.split(r'[^a-z0-9]+', x) if w not in ('stadium', 'stadion', 'estadio', 'stade', 'arena', 'the', 'de', 'do', 'da', 'field', 'park'))
S = collections.defaultdict(list)
for r in V:
    if r[9]: S[r[1], r[2]].append(r)
n = 0; out = []
for (lg, season), rows in S.items():
    if not any('Regular Season' in (r[3] or '') or re.search(r' - \d+$', r[3] or '') for r in rows): continue
    use = collections.defaultdict(collections.Counter); name = {}
    for r in rows: use[r[5]][norm(r[9])] += 1; name[r[5]] = r[6]; name[r[7]] = r[8]
    main = {t: c.most_common(1)[0] for t, c in use.items()}
    owner = collections.defaultdict(set)
    for t, (g, k) in main.items():
        if k >= 5: owner[g].add(t)
    for r in rows:
        t, g = r[5], norm(r[9]); n += 1
        if not g or use[t][g] > top or sum(use[t].values()) < 6: continue
        o = owner.get(g, set()) - {t}
        if o: out.append((lg, season, r, [(x, name.get(x)) for x in o], main[t], use[t][g]))
print('联赛主场', n, '场；放在别人主场的', len(out))
for lg, season, r, o, mn, k in sorted(out, key=lambda x: (x[0], x[1], x[2][4])):
    q = M.get(r[0]); print(lg, (q[2] if q else '没进库'), season, r[0], r[4][:10], '%s(%s)' % (r[6], r[5]), '%s:%s' % tuple((r + [None, None, None])[12:14]), '%s(%s)' % (r[8], r[7]), r[11], '|', r[9], '| 那是', o, '| 自己常用', mn, '用过', k)
