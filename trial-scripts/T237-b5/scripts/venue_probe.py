"""留给程序自己并的杯赛组里，那支队在存档里没有国内联赛页可比的（审查窗口 12-28 说的那十几组）：拿探路（T197）本季的页来比主场。只读。
用法：python3 -I venue_probe.py <venues.jsonl> <rows.jsonl 探路> <apif_identity_review.csv> <league_map.json>"""
import collections, csv, json, re, sys, unicodedata
V = [json.loads(l) for l in open(sys.argv[1], encoding='utf-8')]; R = [json.loads(l) for l in open(sys.argv[2], encoding='utf-8')]
rev = list(csv.DictReader(open(sys.argv[3], encoding='utf-8'))); LID = {x['config']['league']: int(i) for i, x in json.load(open(sys.argv[4], encoding='utf-8'))['providers']['apif'].items() if (x.get('config') or {}).get('league')}
print(len(rev), {r['league'] for r in rev} - set(LID))
W = {'stade', 'stadium', 'municipal', 'estadio', 'complexe', 'sportif', 'sportpark', 'campo', 'de', 'la', 'du', 'des', 'le', 'les', 'el', 'del', 'the', 'stadion', 'parc', 'sports', 'terrain', 'honneur', 'synthetique'}
def tok(*a): return {w for w in re.sub(r'[^a-z0-9 ]', ' ', unicodedata.normalize('NFKD', ' '.join(x or '' for x in a)).encode('ascii', 'ignore').decode().lower()).split() if len(w) > 2 and w not in W}
rev = [r for r in rev if r['league'] in LID and r['section'] != 'rejected']; CUP = {LID[r['league']] for r in rev}
dom = collections.defaultdict(list); cup = collections.defaultdict(list); pro = collections.defaultdict(list); pl = {}
for v in V: (cup if v[1] in CUP else dom)[(v[1], v[5]) if v[1] in CUP else v[5]].append(v)
for r in R: pro[r[7]].append(r); pl.setdefault(r[7], collections.Counter())[(r[1], r[2], r[3])] += 1
n = 0
for r in rev:
    k = (LID[r['league']], int(r['provider_team_id'])); away = [v for v in V if v[1] == k[0] and v[7] == k[1]]
    if dom.get(k[1]): continue
    n += 1; home = cup.get(k, []); c = collections.Counter((v[9], v[10]) for v in home); p = collections.Counter((x[11], x[12]) for x in pro.get(k[1], []))
    a, b = set().union(*(tok(*x) for x in c)) if c else set(), set().union(*(tok(*x) for x in p)) if p else set()
    print(r['league'], k[1], r['canonical'], r['section'], '主场', len(home), '客场', len(away), '｜杯赛主场', dict(c.most_common(3)), '｜探路', dict(p.most_common(2)), pl.get(k[1], collections.Counter()).most_common(1), '｜', '有重合' if a & b else ('没有探路的主场' if not b else ('杯赛没当过主场' if not a else '★没重合')))
print(n)
