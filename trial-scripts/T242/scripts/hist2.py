"""2023 年至今：按主胜场数三档，数期数、任九单注中位数、一注不到 1,728 元的期数；带取消场（*）的单列。单位：期。"""
import json, sys, pathlib, statistics
d = pathlib.Path(sys.argv[1])
def num(s):
    try: return float((s or '').replace(',', ''))
    except ValueError: return None
rows = []
for p in sorted(d.glob('draws-202[3-6].jsonl')):
    rows += [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]
print('期数', len(rows))
def rj(r):
    for x in r.get('prizes_rj') or []:
        if x.get('level') == '任选9场': return num(x.get('count')), num(x.get('amount'))
    return None, None
for label, keep in (('全部（取消的场不算主胜）', lambda res: True), ('只看 14 场都有赛果的期', lambda res: '*' not in res)):
    print(label)
    groups = {'9 场以上': [], '5–8 场': [], '4 场以下': []}
    star = 0
    for r in rows:
        res = (r.get('result') or '').split()
        assert len(res) == 14, r['issue_no']
        if '*' in res: star += 1
        if not keep(res): continue
        c, a = rj(r); assert a is not None and c, r['issue_no']
        h = res.count('3')
        groups['9 场以上' if h >= 9 else '5–8 场' if h >= 5 else '4 场以下'].append(a)
    for k, v in groups.items():
        print(f'  {k}: {len(v)} 期，中位数 {statistics.median(v):,.0f}，不到 1,728 元 {sum(1 for a in v if a < 1728)} 期，≥1 万 {sum(1 for a in v if a >= 10000)} 期，最大 {max(v):,.0f}')
    print('  带取消场的期', star)
