"""写单时数数：2023 年以来一等奖没人中的期，公告的奖池余额 pool_sfc 和「当期七成」比。只读。"""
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
    cnt = num((lv.get('一等奖') or {}).get('count')); s1 = num(r.get('sales_sfc')); pool = num(r.get('pool_sfc'))
    if cnt: 
        c['有人中：奖池余额是 0' if not pool else '有人中：奖池余额大于 0'] += 1; continue
    share = s1 * 0.64 * 0.7
    k = '没人中：奖池余额 ≥ 当期七成' if pool and pool >= share - 1 else ('没人中：奖池余额是 0 或没有' if not pool else '没人中：奖池余额比当期七成少')
    c[k] += 1
    if len(ex) < 4: ex.append((r['issue_no'], r.get('pool_sfc'), round(share)))
for k in sorted(c): print(k, c[k], '期')
print('例（期号、公告奖池余额、当期七成）', ex)
