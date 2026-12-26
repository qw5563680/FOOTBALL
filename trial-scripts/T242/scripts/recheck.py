"""写单时试：拿冻结报告自己的上限重算 14 场复式，和当时发出去的票比；26177 期任九认几场。只读、断网。用法 recheck.py <冻结报告目录>"""
import sys, json, pathlib
from zucai.report import sfc as S
d = pathlib.Path(sys.argv[1]); same = diff = 0; bad = []
for p in sorted(d.glob('sfc_*.json')):
    r = json.load(open(p, encoding='utf-8')); c = r.get('combo')
    if not c: continue
    rows = r['rows']; known = [x for x in rows if x.get('probabilities')]; k = len(rows) - len(known)
    plan = S.optimize_cover([x['probabilities'] for x in known], c['max_lines'] // 3 ** k)
    it = iter(plan['selections']); sel = [list(next(it)) if x.get('probabilities') else list('hda') for x in rows]
    if [list(s) for s in c['selections']] == sel and plan['lines'] * 3 ** k == c['lines']: same += 1
    else: diff += 1; bad.append(p.stem[4:])
print('重算和当时发出去的一样', same, '期；不一样', diff, '期', bad)
r = json.load(open(d / 'sfc_26177.json', encoding='utf-8'))
el, reason = S._pick_nine_multi_candidates(r)
print('26177：有概率', sum(1 for x in r['rows'] if x.get('probabilities')), '场；任九能用', len(el), '场；原因', reason)
