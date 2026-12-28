"""全装上以后，竞彩印的简称和正式名不一样的每一支队：在它可能会踢、竞彩可能会卖的每个赛事名下，程序认到哪一行；认到空行、认不得的列出来。照 jc_after.py 的装法。只读。
用法：同 jc_after.py"""
import runpy, sys, io, contextlib, collections, json
buf = io.StringIO()
with contextlib.redirect_stdout(buf): g = runpy.run_path(sys.argv[0].replace('short_cover', 'jc_after'), run_name='x')
rows, name, own, other, jc, api, N, J, L = (g[k] for k in ('rows', 'name', 'own', 'other', 'jc', 'api', 'N', 'J', 'L')); ac, natl = g['approved_canonical'], g['jc_national_competitions']()
d = sys.argv[3]; cnt = collections.Counter()
for r in L(d + '/matches.jsonl'): cnt[r[3]] += 1; cnt[r[4]] += 1
empty = {i for i in rows if isinstance(i, int) and not cnt[i]}; print('没有比赛的空行', len(empty), sorted((i, name[i]) for i in empty if not name[i].startswith(('apif:', 'fdorg:'))))
print('竞彩的国家队赛事名', sorted(natl))
NAT = sorted(natl | {'世预赛', '欧预赛', '欧洲杯', '欧国联', '世界杯', '友谊赛'}); EUR = ['欧冠', '欧罗巴', '欧协联']; bad = collections.defaultdict(list); need = 0
for o in J(sys.argv[1]):
    q = str(o['pid']) if o['pid'] else None; formal = api.get(q, set()) if q else set()
    if not formal: continue
    can = sorted(formal)[0]; tgt = own.get(N(can), set())
    if len(tgt) != 1: print('正式名对不上一行', o['short'], can, tgt); continue
    if N(o['short']) in {N(x) for x in rows[next(iter(tgt))]}: continue
    need += 1; national = bool(set(g['LG'][o['jc']]) & (natl | {'世预赛', '亚洲杯23'}))
    for lg in (NAT if national else EUR):
        c = ac(jc, lg, o['short']) or (other.get(o['short']) if lg in natl else None); hit = own.get(N(c or o['short']), set())
        if hit != tgt: bad[(o['short'], can, q)].append((lg, '空行' if hit and hit <= empty else '认不得' if not hit else '别的队 ' + '/'.join(name[i] for i in hit)))
print('简称和正式名不一样的球队', need, '；有漏的', len(bad))
for k, v in bad.items(): print(k, dict(g['LG'][next(o['jc'] for o in J(sys.argv[1]) if o['short'] == k[0] and str(o['pid']) == k[2])]), '→', '；'.join('%s %s' % x for x in v))
