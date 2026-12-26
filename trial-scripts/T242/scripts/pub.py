"""写单时数数：当时真发出去的 14 场复式和任九复式（published），按官方开奖结果和公告奖金各拿回多少（税前）。
只读、断网；任九的票用主干自己的 pick_nine_multi_plan。用法 pub.py <冻结报告目录> <开奖记录目录>"""
import sys, json, pathlib, math, collections
from zucai.report.sfc import pick_nine_multi_plan
rep_dir, draw_dir = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
def num(s):
    try: return float(str(s).replace(',', ''))
    except (TypeError, ValueError): return None
draws = {}
for p in sorted(draw_dir.glob('draws-202[5-6].jsonl')):
    for l in p.read_text(encoding='utf-8').splitlines():
        if l.strip():
            r = json.loads(l); draws[r['issue_no']] = r
CODE = {'h': '3', 'd': '1', 'a': '0'}
def hits(sel, res):
    """每场：(这场中的选项数, 这场没中的选项数)。取消的场选几个中几个。"""
    out = []
    for s, x in zip(sel, res):
        if s is None: out.append(None); continue
        n = len(s)
        if x == '*': out.append((n, 0))
        else:
            h = sum(1 for k in s if CODE[k] == x); out.append((h, n - h))
    return out
tot = collections.defaultdict(lambda: [0, 0, 0.0, []])
for p in sorted(rep_dir.glob('sfc_*.json')):
    iss = p.stem[4:]; r = json.load(open(p, encoding='utf-8')); d = draws.get(iss)
    if not d or not d.get('result'): continue
    res = [m['result'] for m in sorted(d['matches'], key=lambda m: m['seq'])]
    lv = {x['level']: x for x in d.get('prizes_sfc') or []}; a1 = num((lv.get('一等奖') or {}).get('amount')) or 0; a2 = num((lv.get('二等奖') or {}).get('amount')) or 0
    arj = num(((d.get('prizes_rj') or [{}])[0]).get('amount')) or 0
    c = r.get('combo')
    if c:
        hs = hits(c['selections'], res); lines = math.prod(len(s) for s in c['selections'])
        first = math.prod(h for h, _ in hs)
        second = sum(m * math.prod(h for j, (h, _) in enumerate(hs) if j != i) for i, (_, m) in enumerate(hs))
        back = first * a1 + second * a2; t = tot[('14 场', c['max_lines'])]
        t[0] += 1; t[1] += lines; t[2] += back
        if back: t[3].append((iss, first, second, round(back)))
    plan = pick_nine_multi_plan(r)
    if plan:
        sel = [None] * 14
        for s in plan['selections']: sel[s['seq'] - 1] = s['outcomes']
        hs = [h for h in hits(sel, res) if h is not None]; lines = math.prod(len(s) for s in sel if s)
        win = math.prod(h for h, _ in hs); back = win * arj; t = tot[('任九', plan['max_lines'])]
        t[0] += 1; t[1] += lines; t[2] += back
        if back: t[3].append((iss, win, round(back)))
for k in sorted(tot):
    n, lines, back, won = tot[k]; print(k[0], '上限', k[1], '注：已开奖', n, '期，票钱', 2 * lines, '元，拿回', round(back), '元，中的期', won)
