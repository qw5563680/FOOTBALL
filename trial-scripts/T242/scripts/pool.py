"""写单时数数：2023 年以来，开奖记录里的奖金能不能用「销量×64%，一等奖七成、二等奖三成；任九 64% 全归一档」倒算出来。只读。"""
import json, sys, pathlib, collections
d = pathlib.Path(sys.argv[1])
def num(s):
    try: return float(str(s).replace(',', ''))
    except (TypeError, ValueError): return None
rows = []
for p in sorted(d.glob('draws-202[2-6].jsonl')):
    rows += [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]
rows.sort(key=lambda r: r['issue_no'])
r = rows[-3]
print({k: (v if k not in ('matches',) else '…') for k, v in r.items() if k not in ('source_sha256',)})
c = collections.Counter(); bad = []
prev_pool = None
for r in rows:
    yr = r['issue_no'][:2]
    lv = {x.get('level'): x for x in (r.get('prizes_sfc') or [])}
    rj = {x.get('level'): x for x in (r.get('prizes_rj') or [])}
    s1, s2 = num(r.get('sales_sfc')), num(r.get('sales_rj'))
    if yr >= '23':
        a = rj.get('任选9场') or {}
        cnt, amt = num(a.get('count')), num(a.get('amount'))
        if cnt and amt and s2:
            est = s2 * 0.64 / cnt
            c['任九 有人中'] += 1
            c['任九 倒算差不到 1 元' if abs(est - amt) < 1 else ('任九 封顶 500 万' if amt >= 5_000_000 else '任九 倒算对不上')] += 1
            if abs(est - amt) >= 1 and amt < 5_000_000 and len(bad) < 6: bad.append(('任九', r['issue_no'], cnt, amt, round(est)))
        elif s2: c['任九 没人中'] += 1
        b = lv.get('二等奖') or {}
        cnt, amt = num(b.get('count')), num(b.get('amount'))
        if cnt and amt and s1:
            est = s1 * 0.64 * 0.3 / cnt
            c['二等奖 有人中'] += 1
            c['二等奖 倒算差不到 1 元' if abs(est - amt) < 1 else '二等奖 倒算对不上'] += 1
            if abs(est - amt) >= 1 and len(bad) < 12: bad.append(('二等', r['issue_no'], cnt, amt, round(est)))
        f = lv.get('一等奖') or {}
        cnt, amt = num(f.get('count')), num(f.get('amount'))
        if s1 and cnt and amt:
            est = s1 * 0.64 * 0.7 / cnt
            c['一等奖 有人中'] += 1
            c['一等奖 等于当期七成' if abs(est - amt) < 1 else ('一等奖 比当期七成多（带了奖池）' if amt > est else '一等奖 比当期七成少')] += 1
        elif s1: c['一等奖 没人中'] += 1
for k in sorted(c): print(k, c[k], '期')
print('对不上的例子（哪样、期号、注数、公告单注、倒算单注）', bad)
