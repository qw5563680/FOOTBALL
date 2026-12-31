"""T197-2 第三步：接口写错队号的，八种查法一次跑完。只读存下来的页，不发请求。
用法：python3 -I wrong.py <新页 rows.jsonl> <老页 venues.jsonl> <batch.json> <league_map.json> <出口文件夹> [第二份新页 …]
新页一行：[编号, 赛事号, 国家, 赛事名, 季, 轮次, 开球, 主队号, 主队, 客队号, 客队, 球场, 城市, 状态, 主进球, 客进球]（rawrows.py 出的）
老页一行：[编号, 赛事号, 季, 轮次, 开球, 主队号, 主队, 客队号, 客队, 球场, 城市, 状态, 主进球, 客进球]（venues.py 出的）"""
import collections, datetime as dt, json, os, re, sys, unicodedata

newp, oldp, batchp, mapp, out = sys.argv[1:6]
more = sys.argv[6:]
os.makedirs(out, exist_ok=True)
B = {b['code']: b for b in json.load(open(batchp, encoding='utf-8'))}
REG = json.load(open(mapp, encoding='utf-8'))['providers']['apif']
M = collections.namedtuple('M', 'id lg country comp season round date h hn a an venue city st hg ag')
rows = {}
place = {}
for p in [newp, *more]:
    for l in open(p, encoding='utf-8'):
        r = M(*json.loads(l)); rows[r.id] = r; place[r.lg] = (r.country, r.comp)
for l in open(oldp, encoding='utf-8'):
    i, lg, se, rd, d, h, hn, a, an, v, c, s, hg, ag = json.loads(l)
    if i in rows: continue
    cfg = (REG.get(str(lg)) or {}).get('config') or {}
    land, comp = place.get(lg, (cfg.get('api_country') or cfg.get('country') or 'World', cfg.get('league') or str(lg)))
    rows[i] = M(i, lg, land, comp, se, rd, d, h, hn, a, an, v, c, s, hg, ag)
R = sorted(rows.values(), key=lambda r: (r.date, r.id))
DONE = {'FT', 'AET', 'PEN', 'AWD', 'WO'}
YOUTH = re.compile(r'women|femen|feminin|frauen|\bu1\d|\bu2\d|youth|junior|reserve|primavera|\bii\b|premier league 2|development', re.I)
when = lambda r: dt.datetime.fromisoformat(r.date[:19])
T = set(B)
cup = lambda lg: lg in B and B[lg]['type'] != 'League'
def plain(s): return unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()
STOP = set('stadium stadion estadio municipal stade arena park field ground sports sport centre center football stadio national city athletic stadiumi doutor comunale stadyumu stadionul gradski olympic olimpico olimpiyskiy county province complex club international soccer main west east north south saint town cancha complejo deportivo polideportivo stadions stadium1 stadioni stade2 terrain'.split())
def toks(*s): return {w for x in s for w in re.findall(r'[a-z]{4,}', plain(x)) if w not in STOP}
def f(r): return '%s %s %s %s [%s] %s(%s) %s:%s %s(%s) %s @%s/%s' % (r.id, r.date[:10], r.country, r.comp, r.round, r.hn, r.h, '-' if r.hg is None else r.hg, '-' if r.ag is None else r.ag, r.an, r.a, r.st, r.venue, r.city)
name = {}
for r in R: name[r.h] = r.hn; name[r.a] = r.an
rep = {}
def save(key, title, items):
    rep[key] = len(items)
    with open(os.path.join(out, key + '.txt'), 'w', encoding='utf-8') as w:
        w.write('%s：%d\n' % (title, len(items)))
        for x in items: w.write(x + '\n')
    print(key, title, len(items))

# 一、同一个编号在两个国家的国内赛事里都有
ALLOWED = [{'England', 'Wales'}, {'Switzerland', 'Liechtenstein'}, {'USA', 'Canada'}, {'Australia', 'New-Zealand'}, {'Ireland', 'Northern-Ireland'}, {'France', 'Monaco'}, {'Spain', 'Andorra'}, {'Italy', 'San-Marino'}]
at = collections.defaultdict(lambda: collections.defaultdict(list))
for r in R:
    if r.country in (None, 'World') or YOUTH.search(r.comp or ''): continue
    at[r.h][r.country].append(r); at[r.a][r.country].append(r)
items = []
for p, c in at.items():
    if len(c) < 2 or any(set(c) <= x for x in ALLOWED): continue
    if not any(r.lg in T for v in c.values() for r in v): continue
    n = {k: len(v) for k, v in c.items()}
    least = min(n, key=n.get)
    items.append('%s %s %s ｜ 少的那边：%s' % (p, name[p], n, ' ； '.join(f(r) for r in c[least][:3])))
save('1-country', '一个编号在两个国家', sorted(items, key=lambda x: int(x.split()[0])))

# 二、开球隔得太近
by = collections.defaultdict(list)
for r in R:
    if r.st not in DONE or r.lg in (10, 667) or r.hg is None: continue
    by[r.h].append(r); by[r.a].append(r)
items = []; seen = set()
for p, v in by.items():
    for x, y in zip(v, v[1:]):
        h = (when(y) - when(x)).total_seconds() / 3600
        if h < 40 and (x.lg in T or y.lg in T) and (x.id, y.id) not in seen:
            seen.add((x.id, y.id)); items.append((h, '%.1f %s %s ｜ %s ｜ %s' % (h, p, name[p], f(x), f(y))))
save('2-near', '同一个编号两场隔不到 40 小时', [x for _, x in sorted(items)])

# 三、同一轮碰两个对手；四、淘汰了又出现；五、赢了没再出现
GROUP = re.compile(r'group|regular|league stage|league phase|northern|southern|^round - |^round \d+$|round \d+ - |preliminary group|championship|relegation|play-offs - |^\d+(st|nd|rd|th) phase|apertura|clausura|1st leg|^greek cup - ', re.I)
g = collections.defaultdict(list); cupby = collections.defaultdict(list)
for r in R:
    if not cup(r.lg): continue
    if r.round and not GROUP.search(r.round):
        g[r.lg, r.season, r.round, r.h].append((r, r.a)); g[r.lg, r.season, r.round, r.a].append((r, r.h))
    cupby[r.lg, r.season].append(r)
items = []
for (lg, se, rd, p), v in sorted(g.items(), key=lambda x: (x[0][0], str(x[0][1]), str(x[0][2]), x[0][3])):
    if len({o for _, o in v}) > 1: items.append('%s %s ｜ %s' % (p, name[p], ' ； '.join(f(r) for r, _ in v)))
save('3-twice', '同一轮两个对手', items)
lost = []; gone = []
for (lg, se), v in sorted(cupby.items(), key=lambda x: (x[0][0], x[0][1])):
    ties = collections.defaultdict(list)
    for r in v:
        if r.round and GROUP.search(r.round): continue
        for p, o, side in ((r.h, r.a, 0), (r.a, r.h, 1)): ties[p].append((r, o, side))
    last = max(when(r) for r in v)
    for p, w in ties.items():
        legs = []
        for x in w:
            if legs and legs[-1][0] == x[1]: legs[-1][1].append(x)
            else: legs.append([x[1], [x]])
        for i, (o, ls) in enumerate(legs):
            if any(x[0].st not in DONE or x[0].hg is None for x in ls): continue
            mine = sum(x[0].hg if x[2] == 0 else x[0].ag for x in ls); other = sum(x[0].ag if x[2] == 0 else x[0].hg for x in ls)
            pen = ls[-1][0].st == 'PEN'
            if i + 1 < len(legs) and not pen and mine < other:
                lost.append('%s %s ｜输： %s ｜后来又： %s' % (p, name[p], ' / '.join(f(x[0]) for x in ls), ' / '.join(f(x[0]) for x in legs[i + 1][1]))); break
            if i + 1 == len(legs) and mine > other and (last - when(ls[-1][0])).days > 9 and not re.search(r'final$|^final|3rd', ls[-1][0].round or '', re.I):
                gone.append('%s %s ｜赢了： %s' % (p, name[p], ' / '.join(f(x[0]) for x in ls)))
save('4-lost', '淘汰了又出现', lost); save('5-gone', '赢了没再出现', gone)

# 六、杯赛的主场不是自己联赛的主场；联赛里放在别人主场
use = collections.defaultdict(collections.Counter)
for r in R:
    if r.country not in (None, 'World') and (r.lg not in B or not cup(r.lg)) and (REG.get(str(r.lg)) or {}).get('config', {}).get('api_type', 'League') == 'League' and r.venue: use[r.h][r.venue, r.city, r.lg, r.season] += 1
flag = collections.defaultdict(list)
for r in R:
    if not cup(r.lg) or not r.venue or re.search('final|semi', r.round or '', re.I): continue
    y = int(r.date[:4]); near = collections.Counter()
    for (v, c, lg, se), n in use.get(r.h, {}).items():
        if abs(int(se) - y) <= 1: near[v, c] += n
    if sum(near.values()) < 4: continue
    mine = toks(r.venue, r.city)
    if any(v == r.venue or toks(v, c) & mine for v, c in near): continue
    flag[r.h, r.lg].append((r, near.most_common(1)[0][0]))
save('6-cup-venue', '杯赛主场不是自己的主场', ['%s %s %d 场 ｜ %s ｜平常 %s' % (p, name[p], len(v), ' ； '.join(f(r) for r, _ in v[:3]), v[0][1]) for (p, lg), v in sorted(flag.items(), key=lambda x: (x[0][1], x[0][0]))])
S = collections.defaultdict(list)
for r in R:
    if r.lg in T and not cup(r.lg) and r.venue: S[r.lg, r.season].append(r)
items = []
for (lg, se), v in sorted(S.items(), key=lambda x: (x[0][0], x[0][1])):
    u = collections.defaultdict(collections.Counter)
    for r in v: u[r.h][plain(r.venue)] += 1
    main = {p: c.most_common(1)[0] for p, c in u.items()}
    owner = collections.defaultdict(set)
    for p, (x, n) in main.items():
        if n >= 3: owner[x].add(p)
    for r in v:
        x = plain(r.venue)
        if u[r.h][x] > 1 or sum(u[r.h].values()) < 5: continue
        o = owner.get(x, set()) - {r.h}
        if o: items.append('%s %s ｜ %s ｜那是 %s ｜自己常用 %s' % (r.h, name[r.h], f(r), [(q, name[q]) for q in o], main[r.h]))
save('7-league-venue', '联赛里放在别人主场', items)

# 八、联赛场数对不上（同一阶段里比多数多一场以上或同一轮两场）
items = []; S = collections.defaultdict(lambda: collections.defaultdict(list))
for r in R:
    if r.lg in T and not cup(r.lg) and r.round:
        stage = re.sub(r' - \d+$', '', r.round)
        S[r.lg, r.season, stage][r.h].append(r); S[r.lg, r.season, stage][r.a].append(r)
for (lg, se, stage), t in sorted(S.items(), key=lambda x: (x[0][0], x[0][1], x[0][2])):
    if len(t) < 6: continue
    c = collections.Counter(len(v) for v in t.values()); mode, k = c.most_common(1)[0]
    dbl = {p: [rd for rd, n in collections.Counter(r.round for r in v).items() if n > 1 and re.search(r' - \d+$', rd)] for p, v in t.items()}
    dbl = {p: v for p, v in dbl.items() if v}
    odd = {p: len(v) for p, v in t.items() if len(v) != mode}
    if dbl and len(dbl) <= 8 or odd and len(odd) <= 4 and k >= .6 * len(t):
        items.append('%s %s %s 「%s」 队 %d 多数 %d×%d ｜不一样 %s ｜同一轮两场 %s' % (lg, *place.get(lg, ('', '')), stage, len(t), mode, k, {'%s(%s)' % (name[p], p): n for p, n in odd.items()} if len(odd) <= 6 else len(odd), {'%s(%s)' % (name[p], p): v[:3] for p, v in dbl.items()} if len(dbl) <= 8 else len(dbl)))
save('8-counts', '联赛场数对不上', items)

# 九、同一个国家、名字一样、编号不同
def norm(n):
    w = [x for x in re.sub(r'[^a-z0-9 ]', ' ', plain(n)).split() if x not in ('fc', 'cf', 'afc', 'sc', 'ac', 'cd', 'ud', 'club', 'if', 'fk', 'ff', 'bk', 'il', 'sk', 'the', 'de', 'cp', 'ca', 'as', 'ss', 'us', 'cs', 'nk', 'ks', 'gks', 'mks', 'sv', 'tj', 'ofk', 'sd', 'deportivo', 'csd', 'ad', 'rc')]
    return ' '.join(w)
G = collections.defaultdict(lambda: collections.defaultdict(list))
for r in R:
    if r.country in (None, 'World') or YOUTH.search(r.comp or ''): continue
    for p, n in ((r.h, r.hn), (r.a, r.an)):
        k = norm(n)
        if k: G[r.country, k][p].append(r)
items = []
for (land, k), t in sorted(G.items()):
    if len(t) < 2 or not any(r.lg in T for v in t.values() for r in v): continue
    items.append('%s 「%s」 ｜ %s' % (land, k, ' ； '.join('%s %s %d 场 %s 主场 %s 最早 %s 最晚 %s' % (p, name[p], len(v), dict(collections.Counter(r.comp for r in v).most_common(3)), collections.Counter((r.venue, r.city) for r in v if r.h == p).most_common(1), v[0].date[:10], v[-1].date[:10]) for p, v in sorted(t.items()))))
save('9-two-numbers', '名字一样编号不同', items)

# 十、同一个编号叫过很不一样的名字
nm = collections.defaultdict(lambda: collections.defaultdict(list))
for r in R:
    nm[r.h][r.hn].append(r); nm[r.a][r.an].append(r)
items = []
for p, t in sorted(nm.items()):
    if len(t) < 2 or not any(r.lg in T for v in t.values() for r in v): continue
    k = [set(norm(n).split()) for n in t]
    if any(not (a & b) for i, a in enumerate(k) for b in k[i + 1:]): items.append('%s ｜ %s' % (p, ' ； '.join('%s %d 场（%s）' % (n, len(v), f(v[-1])) for n, v in t.items())))
save('10-names', '一个编号两种名字', items)
json.dump(rep, open(os.path.join(out, 'count.json'), 'w'), ensure_ascii=False)
