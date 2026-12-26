"""写单时数数：2023 年以来一等奖单注封顶 500 万的期；合并式子（公告一等奖总额＋奖池余额）÷（公告注数＋自己注数）在没封顶的期会不会变。只读。用法 cap.py <开奖记录目录>"""
import json, sys, pathlib, collections
d = pathlib.Path(sys.argv[1])
def num(s):
    try: return float(str(s).replace(',', ''))
    except (TypeError, ValueError): return None
rows = []
for p in sorted(d.glob('draws-202[3-6].jsonl')):
    rows += [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]
c = collections.Counter(); ex = []
for r in rows:
    lv = {x.get('level'): x for x in (r.get('prizes_sfc') or [])}
    p1 = lv.get('一等奖') or {}
    cnt = num(p1.get('count')); amt = num(p1.get('amount')); tot = num(p1.get('total')); s1 = num(r.get('sales_sfc')); pool = num(r.get('pool_sfc')) or 0
    if not cnt: c['没人中'] += 1; continue
    share = s1 * 0.64 * 0.7
    capped = amt is not None and amt >= 5_000_000 - 0.5
    rel = '等于当期七成' if abs(cnt * amt - share) <= max(2 * cnt, 2) else ('比当期七成多' if cnt * amt > share else '比当期七成少')
    c[('封顶' if capped else '没封顶') + '｜' + rel + '｜' + ('奖池余额大于 0' if pool > 0 else '奖池余额是 0')] += 1
    if capped and len(ex) < 3: ex.append((r['issue_no'], int(cnt), amt, r.get('pool_sfc'), tot))
    if tot is not None and abs(tot - cnt * amt) > 2: c['公告总额≠注数×单注'] += 1
for k in sorted(c): print(k, c[k], '期')
print('封顶的例（期号、注数、单注、奖池余额、公告总额）', ex)
