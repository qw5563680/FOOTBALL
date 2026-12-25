"""T237-0 补几样：表四之二把临时身份也算上（<40 小时、不是友谊赛的逐条）；表一 football-data 那一栏换个更宽的找法；表六 14 场今天还没解决的。只读。usage: r.sh A|B more.py DB AUDIT_DIR"""
import bisect, csv, json, re, sqlite3, sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from zucai.identity_inventory import inventory
from zucai.sources.fd_ingest import normalize_team
DB, AUD, OUT = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]); REPO = Path(__import__('zucai').__file__).resolve().parents[2]
db = sqlite3.connect(f'file:{Path(DB).resolve()}?mode=ro', uri=True); al = json.loads((REPO/'data/team_aliases/api_football.json').read_bytes()); inv = inventory(db, al); T = lambda k: datetime.fromisoformat(k.replace('Z', '+00:00')).timestamp()
teams = {i: (n, json.loads(a or '[]')) for i, n, a in db.execute('select id,name,aliases from teams')}; name = {i: v[0] for i, v in teams.items()}
M = {m: dict(id=m, src=s, lg=l, h=h, a=a, ko=k, t=T(k), st=st, cp=cp) for m, s, l, h, a, k, st, cp in db.execute('select match_id,source,league,home_team_id,away_team_id,kickoff_utc,status,counterpart_id from matches')}
RES = {m: (x, y) for m, x, y in db.execute('select match_id,home_goals,away_goals from results')}
en = defaultdict(Counter)
for r in csv.DictReader((AUD/'apif_identity_matches.csv').open(encoding='utf-8')): en[r['home_provider_id']][r['home']] += 1; en[r['away_provider_id']][r['away']] += 1
def nm(t):
    n = name[t]; q = re.fullmatch(r'apif:team:(\d+)', n); return f"{en[q[1]].most_common(1)[0][0] if en.get(q[1]) else ''}（临时身份 {q[1]}）" if q else n
link = defaultdict(set)
for p, c in db.execute('select provider_match_id,counterpart_id from result_source_links'): link[p].add(c); link[c].add(p)
for m, x in M.items():
    if x['cp']: link[m].add(x['cp']); link[x['cp']].add(m)
# 认同一支：临时身份和它的正式球队并在一起看
eq = {}
for p, o in inv.owners.items():
    if len(o) == 1 and p in inv.temporary: eq[inv.temporary[p]] = next(iter(o))
E = lambda t: eq.get(t, t); fin = defaultdict(list)
for m, x in M.items():
    if x['st'] == 'finished' and m in RES and m not in inv.excluded:
        for t in (x['h'], x['a']): fin[E(t)].append((x['t'], m))
def same(x, y):
    if y['id'] in link[x['id']]: return True
    d = abs(x['t'] - y['t']); a, b = {E(x['h']), E(x['a'])}, {E(y['h']), E(y['a'])}
    return (a == b and d <= 36*3600 and (x['src'] != y['src'] or d <= 3*3600)) or (d <= 3*3600 and x['src'] != y['src'])
P = []
for t, g in fin.items():
    g.sort()
    for i, (u, m) in enumerate(g):
        for v, k in g[i+1:]:
            if v - u >= 48*3600: break
            if not same(M[m], M[k]): P.append(((v - u)/3600, t, m, k))
fr = lambda m: M[m]['lg'] == '国际友谊赛'; formal = {t for t in teams if not re.match('(apif|fdorg|fd|jc):', name[t])}
print('—— 表四之二（临时身份也算、并且把没并的那一份和正式球队并在一起看）')
for h in (40, 44, 48): q = [p for p in P if p[0] < h]; print(f'   不到 {h} 小时', len(q), '对；两场都是友谊赛', sum(fr(p[2]) and fr(p[3]) for p in q), '；其中正式球队', sum(p[1] in formal for p in q), '对、除去两场都是友谊赛', sum(p[1] in formal and not (fr(p[2]) and fr(p[3])) for p in q))
rest = sorted(p for p in P if not (fr(p[2]) and fr(p[3])))
with (OUT/'表四之二-连临时身份-不到48小时.csv').open('w', newline='', encoding='utf-8') as f:
    w = csv.writer(f); w.writerow(['相隔小时', '球队', '赛事1', '比赛1', '时间1', '主', '客', '赛事2', '比赛2', '时间2', '主', '客'])
    for h, t, m, k in rest: x, y = M[m], M[k]; w.writerow([round(h, 1), nm(t), x['lg'], m, x['ko'][:16], nm(x['h']), nm(x['a']), y['lg'], k, y['ko'][:16], nm(y['h']), nm(y['a'])])
print('   除去两场都是友谊赛、不到 40 小时的：')
for h, t, m, k in rest:
    if h < 40: x, y = M[m], M[k]; print('     ', round(h, 1), nm(t), '｜', x['lg'], m, x['ko'][:16], nm(x['h']), '–', nm(x['a']), RES[m], '｜', y['lg'], k, y['ko'][:16], nm(y['h']), '–', nm(y['a']), RES[k])
# —— football-data 记成两支的
raw = [t for t, (n, a) in teams.items() if not re.match('(apif|fdorg|jc|fd):', n) and not re.search('[一-龥]', n + ''.join(a))]
at = defaultdict(list)
for m, x in M.items():
    if x['st'] != 'cancelled':
        for t in (x['h'], x['a']): at[E(t)].append((x['t'], m))
for v in at.values(): v.sort()
bycount = []
for t in raw:
    ms = [m for m, x in M.items() if t in (x['h'], x['a'])]
    if not ms: continue
    s = Counter()
    for m in ms:
        x = M[m]; home = x['h'] == t; o = E(x['a'] if home else x['h']); g = at[o]
        for u, k in g[bisect.bisect_left(g, (x['t'] - 3*3600, '')):bisect.bisect_right(g, (x['t'] + 3*3600, '~'))]:
            y = M[k]; q = y['h'] if home and E(y['a']) == o else y['a'] if (not home) and E(y['h']) == o else None
            if k != m and q is not None and q != t: s[q] += 1
    bycount.append((name[t], len(ms), dict(Counter(M[m]['lg'] for m in ms)), dict(Counter(M[m]['src'] for m in ms)), [(nm(q), c) for q, c in s.most_common(3)], [x for x in teams[t][1] if ':team:' in x][:2]))
print('\n—— 库里没有中文名的「正式」球队', len(raw), '支，有比赛的', len(bycount), '；其中靠「同一场比赛另一行」看得出又记了一份的', sum(bool(b[4]) for b in bycount)); [print('     ', b) for b in sorted(bycount, key=lambda b: -b[1])]
# —— 14 场今天还没解决的
sf = list(csv.DictReader((AUD/'sfc_unmatched.csv').open(encoding='utf-8'))); have = {(i, str(s)) for i, s in db.execute('select issue_no,seq from sfc_issue_matches')}
left = [r for r in sf if (r['issue_no'], r['seq']) not in have]; print('\n—— 14 场没对上清单', len(sf), '行（', len({(r['issue_no'], r['seq']) for r in sf}), '个场次）；今天还没对上的场次', len({(r['issue_no'], r['seq']) for r in left}), Counter(r['issue_no'] for r in left).most_common(12))
print('   对上的场次', len(have), '；期', db.execute('select count(*) from sfc_issues').fetchone()[0])
