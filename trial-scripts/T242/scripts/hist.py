"""往期开奖记录：只数官方记录本身，不用任何模型。单位：期。"""
import json, sys, pathlib, statistics, collections
d = pathlib.Path(sys.argv[1])
def num(s):
    s = (s or '').replace(',', '').strip()
    try:
        return float(s)
    except ValueError:
        return None
rows = []
for p in sorted(d.glob('draws-20*.jsonl')):
    for l in p.read_text(encoding='utf-8').splitlines():
        if l.strip():
            rows.append(json.loads(l))
print('全部期数', len(rows), '最早', rows[0]['issue_no'], '最晚', rows[-1]['issue_no'])
def level(r, key, name):
    for x in r.get(key) or []:
        if x.get('level') == name:
            return num(x.get('count')), num(x.get('amount'))
    return None, None
def table(sel, label):
    rj = [level(r, 'prizes_rj', '任选9场') for r in sel]
    f1 = [level(r, 'prizes_sfc', '一等奖') for r in sel]
    f2 = [level(r, 'prizes_sfc', '二等奖') for r in sel]
    def stats(xs, name, cuts):
        amt = [a for c, a in xs if a is not None and c]
        zero = sum(1 for c, a in xs if c == 0)
        none = sum(1 for c, a in xs if c is None)
        line = f'  {name}: 有人中的期 {len(amt)}，没人中 {zero}，没有数 {none}'
        if amt:
            line += f'；单注中位数 {statistics.median(amt):,.0f}'
            for cut in cuts:
                line += f'；≥{cut:,} 元 {sum(1 for a in amt if a >= cut)} 期'
        print(line)
    print(label, '期数', len(sel))
    stats(rj, '任九', (1000, 10000, 100000))
    stats(f1, '14 场一等奖', (100000, 1000000, 5000000))
    stats(f2, '14 场二等奖', (1000, 10000, 100000))
recent = [r for r in rows if r['issue_no'][:2] in ('23', '24', '25', '26')]
table(rows, '2004 年至今')
table(recent, '2023 年至今')
# 主胜场数和任九奖金（只看 2023 年至今、14 场都有赛果的期）
buckets = collections.defaultdict(list)
for r in recent:
    res = (r.get('result') or '').split()
    c, a = level(r, 'prizes_rj', '任选9场')
    if len(res) == 14 and all(x in '310' for x in res) and a and c:
        buckets[res.count('3')].append(a)
print('2023 年至今，按 14 场里主胜的场数分：主胜场数 / 期数 / 任九单注中位数')
for k in sorted(buckets):
    print(f'  {k:2d} / {len(buckets[k]):3d} / {statistics.median(buckets[k]):>10,.0f}')
by_year = collections.Counter(r['issue_no'][:2] for r in rows)
print('每年期数（近四年）', {k: by_year[k] for k in ('23', '24', '25', '26')})
