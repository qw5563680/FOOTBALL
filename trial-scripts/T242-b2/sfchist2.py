"""（第三版名单装完以后重数一遍期数：最后加了一段，多一个参数 <hist_2004b.json>）T242-2：往期开奖记录里认不出的队名，逐场找证据（对手认得、日期前后一天、同一边、全场比分一样）。证据够的写法当作认得，再找一遍，直到没有新的。只读、断网。
接口的临时身份先照「主干已批＋这一批草稿」换成正式名；登记成错号的比赛不拿来当证据。
用法：PYTHONPATH=src python sfchist.py <归档样子的目录> <开奖记录目录> <主干 api_football.json> <草稿，逗号隔开> <错号比赛清单 json，逗号隔开> <out.json> [从哪年起]"""
import collections, json, sys
from pathlib import Path
from zucai import sfc_draws_half as H
root, draws, ap, drafts, wrong, outp = sys.argv[1:7]; since = int(sys.argv[7]) if len(sys.argv) > 7 else 2004
G = H._archive_games(Path(root)); T = {r[0]: r[1] for r in map(json.loads, open(root + '/state/teams.jsonl', encoding='utf-8'))}
name2id = {n: i for i, n in T.items()}
A = json.load(open(ap, encoding='utf-8')); canon = collections.defaultdict(set)
for D, st in [(A, ('approved', 'auto_verified'))] + [(json.load(open(p, encoding='utf-8')), ('proposed',)) for p in drafts.split(',') if p]:
    for e in D.values():
        for k, v in e.items():
            if isinstance(v, dict) and v.get('status') in st and v.get('canonical'): canon[k].add(v['canonical'])
bad = set()
for p in wrong.split(','):
    for x in json.load(open(p, encoding='utf-8')) if p else (): bad.update(x['match_ids'])
# #497（所有者 12-21 批过、还没合并）：fdorg 那九支各是哪个接口编号；其中五支库里还没有正式的一行，先借 fdorg 那一行、印正式名
F = {'1871': ('565', 'BSC Young Boys'), '7283': ('598', '贝红星'), '1864': ('740', 'Antwerp'), '1887': ('550', 'Shakhtar Donetsk'), '907': ('628', '布斯巴达'), '298': ('547', '赫罗纳'), '611': ('556', 'Qarabag'), '11034': ('3403', 'Pafos'), '10601': ('664', '阿拉木图凯拉特')}
new497 = {}
for f, (p, c) in F.items():
    canon[p] = {c}
    if c not in name2id: name2id[c] = name2id['fdorg:team:' + f]; T[name2id[c]] = c; new497[c] = p
moved = {name2id['fdorg:team:' + f]: name2id[c] for f, (p, c) in F.items()}
def real(i):
    i = moved.get(i, i); n = T[i]
    if n.startswith('apif:team:'):
        c = canon.get(n[10:])
        if c and len(c) == 1 and next(iter(c)) in name2id: return name2id[next(iter(c))]
    return i
byh, bya = collections.defaultdict(list), collections.defaultdict(list)
for (h, a), L in G.games.items():
    for g in L:
        if g.match_id in bad: continue
        byh[real(h)].append((real(a), g)); bya[real(a)].append((real(h), g))
rows = []
for p in sorted(Path(draws).glob('draws-20[0-9][0-9].jsonl')):
    if int(p.stem[-4:]) >= since: rows += [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]
known = {}
def teams(g, side):
    s = {real(i) for i in G._teams(g, side)}
    return s or ({known[H._name(g[side])]} if H._name(g[side]) in known else set())
def scan():
    ev = collections.defaultdict(lambda: collections.defaultdict(list)); occ = collections.Counter(); far = collections.Counter(); years = collections.defaultdict(set); lg = collections.defaultdict(collections.Counter)
    for r in rows:
        for g in r['matches']:
            if g['result'] == '*': continue
            day, score = H._day(g['date']), H._score(g['score']); t = {s: teams(g, s) for s in ('home', 'away')}
            for side, other, by in (('home', 'away', bya), ('away', 'home', byh)):
                n = H._name(g[side])
                if not n or {real(i) for i in G._teams(g, side)}: continue
                occ[n] += 1; years[n].add(r['issue_no'][:2]); lg[n][g['league']] += 1
                if not day or not score or not t[other]: far[n] += 1; continue
                for o in t[other]:
                    for x, m in by.get(o, ()):
                        if abs((m.day - day).days) <= 1 and m.full == score:
                            ev[n][x].append(dict(issue_no=r['issue_no'], seq=g['seq'], side=side, date=g['date'], opponent=g[other], score=g['score'], match_id=m.match_id))
    return ev, occ, far, years, lg
for turn in range(1, 9):
    ev, occ, far, years, lg = scan(); new = 0
    for n, c in ev.items():
        k = {x: len({(e['issue_no'], e['seq']) for e in L}) for x, L in c.items()}; top = max(k, key=k.get)
        if n not in known and (len(k) == 1 and k[top] >= 2): known[n] = top; new += 1
    print('第', turn, '遍：认不出的写法', len(occ), '有证据的', len(ev), '新认得', new)
    if not new: break
out = {}
for n in occ:
    c = {T[x]: L for x, L in ev.get(n, {}).items()}; k = {x: len({(e['issue_no'], e['seq']) for e in L}) for x, L in c.items()}
    out[n] = dict(to_create=sorted({x for x in c if x in new497}), count=occ[n], years=sorted(years[n]), leagues=lg[n].most_common(4), votes=k, evidence={x: sorted(L, key=lambda e: (e['issue_no'], e['seq'], e['match_id'])) for x, L in c.items()})
json.dump(out, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=0, sort_keys=True)
def kind(o):
    k = o['votes']
    if not k: return '没有证据'
    if len(k) > 1: return '指向不止一支'
    n = next(iter(k)); return ('正式' if ':' not in n else '临时') + ('，2 场以上' if k[n] >= 2 else '，1 场')
C = collections.Counter(kind(o) for o in out.values()); S = collections.Counter()
for o in out.values(): S[kind(o)] += o['count']
for k, v in C.most_common(): print(' ', k, v, '个，出现', S[k], '次')
print('指向不止一支的：', [(n, o['count'], o['votes']) for n, o in out.items() if kind(o) == '指向不止一支'])

# 装上以后连得上几期（14 场都连上、连上 9 场以上；取消的场算连不上）
def linked(use):
    full = nine = 0; per = collections.Counter()
    for r in rows:
        k = 0
        for g in r['matches']:
            if g['result'] == '*': continue
            day, score = H._day(g['date']), H._score(g['score']); hs = {real(i) for i in G._teams(g, 'home')} or ({use[H._name(g['home'])]} if H._name(g['home']) in use else set())
            as_ = {real(i) for i in G._teams(g, 'away')} or ({use[H._name(g['away'])]} if H._name(g['away']) in use else set())
            if day and score and any(x in as_ and abs((m.day - day).days) <= 1 and m.full == score for h in hs for x, m in byh.get(h, ())): k += 1
        full += k == 14; nine += k >= 9; per[r['issue_no'][:2]] += k == 14
    return full, nine, dict(sorted(per.items()))
top = {n: max(o['votes'], key=o['votes'].get) for n, o in out.items() if o['votes']}
form = {n: name2id[t] for n, t in top.items() if ':' not in t}; prov = {n: name2id[t] for n, t in top.items() if ':' in t}
form2 = {n: i for n, i in form.items() if max(out[n]['votes'].values()) >= 2}; prov2 = {n: i for n, i in prov.items() if max(out[n]['votes'].values()) >= 2}
for name, use in (('现在', {}), ('只批正式的（2 场以上）', form2), ('只批正式的（含 1 场的）', form), ('正式＋临时（2 场以上）', {**form2, **prov2}), ('有证据的全批', {**form, **prov})): print('连得上：', name, len(use), '个写法 → 14 场全连上 %d 期、9 场以上 %d 期（一共 %d 期）' % (*linked(use)[:2], len(rows)))

if len(sys.argv) > 8:   # 第二遍（hist_rest.py、公开页）认出来的也算上；只在公开页有证据的写法，votes 里写着编号、证据是空的
    B = json.load(open(sys.argv[8], encoding='utf-8')); every = {}
    for n, o in B.items():
        if not o['votes']: continue
        t = max(o['votes'], key=o['votes'].get)
        if t in name2id: every[n] = name2id[t]
        elif t.startswith('apif:team:') and len(canon.get(t[10:], ())) == 1 and next(iter(canon[t[10:]])) in name2id: every[n] = name2id[next(iter(canon[t[10:]]))]
    y = {n: i for n, i in every.items() if not n.endswith(('女足', '国奥', '亚足')) or ':team:' not in T[i]}
    print('第三版名单全装上：', len(every), '个写法 → 14 场全连上 %d 期、9 场以上 %d 期（一共 %d 期）' % (*linked({**form, **prov, **every})[:2], len(rows)), linked({**form, **prov, **every})[2])
    z = {**form, **{n: i for n, i in {**prov, **every}.items() if not n.endswith(('女足', '国奥', '亚足'))}}
    print('不算少年队、女足：', len(z), '个写法 → %d 期、%d 期' % linked(z)[:2])
