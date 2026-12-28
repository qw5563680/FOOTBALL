"""T237-3 复查：有正式名字（主干已批＋这次草稿）的编号，存档里有没有另一个没名字的编号，英文名一样、或者主场是同一座球场——换过编号的球队就是这样露出来的。只读。
用法：python3 -I samevenue.py <venues.jsonl> <主干 api_football.json> <final/2_api_football_add.json> <teams.json 第589班> <league_map.json>"""
import collections, json, re, sys, unicodedata
v, mainp, addp, tp, lp = sys.argv[1:6]; J = lambda p: json.load(open(p, encoding='utf-8'))
def norm(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower(); s = re.sub(r"[^a-z0-9 ]", ' ', s); w = [x for x in s.split() if x not in {'fc', 'sc', 'cf', 'ac', 'club', 'fk', 'afc', 'cd', 'if', 'al', 'el', 'the', 'sk', 'ca', 'as', 'us', 'ss', 'ud'}]
    return ' '.join(w)
named = collections.defaultdict(set)
for p in (mainp, addp):
    for lg, ents in J(p).items():
        if not isinstance(ents, dict): continue
        for q, e in ents.items():
            if isinstance(e, dict) and e.get('canonical') and e.get('status') in ('approved', 'auto_verified', 'proposed'): named[q].add(e['canonical'])
home = collections.defaultdict(collections.Counter); names = collections.defaultdict(collections.Counter); comps = collections.defaultdict(collections.Counter); last = {}
for l in open(v, encoding='utf-8'):
    r = json.loads(l); h, a = str(r[5]), str(r[7]); names[h][r[6]] += 1; names[a][r[8]] += 1
    if r[9]: home[h][norm(r[9]) + '|' + norm(r[10])] += 1
    for q in (h, a): comps[q][r[1]] += 1; last[q] = max(last.get(q, ''), r[4][:10])
T = J(tp); M = J(lp)['providers']['apif']; nm = lambda c: (M.get(str(c)) or {}).get('config', {}).get('league', str(c))
byname = collections.defaultdict(set); byground = collections.defaultdict(set)
for q in names:
    for n in names[q]: byname[norm(n)].add(q)
    for g, k in home[q].items():
        if k >= 2: byground[g].add(q)
out = []
for q in sorted(named, key=int):
    if q not in names: continue
    same = set().union(*(byname[norm(n)] for n in names[q])) - {q}
    for o in same:
        if named.get(o) == named[q]: continue
        g = {x for x, k in home[q].items()} & {x for x, k in home[o].items()}
        out.append((bool(g), q, sorted(named[q]), names[q].most_common(1)[0][0], o, sorted(named.get(o, ())), names[o].most_common(1)[0][0], {nm(c): k for c, k in comps[q].items()}, {nm(c): k for c, k in comps[o].items()}, last[q], last[o], sorted(g)[:2], T.get(q), T.get(o)))
print('有正式名字的编号', len(named), '存档里出现过的', sum(q in names for q in named))
for flag in (True, False):
    s = [x for x in out if x[0] == flag]; print('== 同名、主场%s：%d 组' % ('也一样' if flag else '不一样', len(s)))
    for x in s:
        today = lambda t: '、'.join(str(y['league_id']) for y in (t or [])) or '无'
        print('%s %s（%s，最近 %s，今季联赛 %s）｜%s %s%s（%s，最近 %s，今季 %s）%s' % (x[1], '/'.join(x[2]), ' '.join('%s%d' % i for i in x[7].items()), x[9], today(x[12]), x[4], x[6], '＝' + '/'.join(x[5]) if x[5] else '', ' '.join('%s%d' % i for i in x[8].items()), x[10], today(x[13]), ' 主场 ' + '；'.join(x[11]) if x[11] else ''))
