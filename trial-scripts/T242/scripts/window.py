"""写单时数数：2023 年以来的期，落在回放两段里的各多少（按 14 场比赛日期）。只读。用法 window.py <开奖记录目录>"""
import json, sys, pathlib
d = pathlib.Path(sys.argv[1]); rows = []
for p in sorted(d.glob('draws-202[3-6].jsonl')):
    rows += [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]
print('一场的键', sorted(rows[-1]['matches'][0]))
def days(r): return sorted(str(m.get('date') or '')[:10] for m in r['matches'])
a = [r for r in rows if days(r)[0] >= '2025-08-01']; b = [r for r in rows if days(r)[0] >= '2026-07-01']
mix_a = [r['issue_no'] for r in rows if days(r)[0] < '2025-08-01' <= days(r)[-1]]; mix_b = [r['issue_no'] for r in rows if days(r)[0] < '2026-07-01' <= days(r)[-1]]
print('总期数', len(rows), '；14 场都在 2025-08-01 以后', len(a), a[0]['issue_no'], a[-1]['issue_no'], '；都在 2026-07-01 以后', len(b), b[0]['issue_no'], b[-1]['issue_no'])
print('跨 2025-08-01 的期', mix_a, '；跨 2026-07-01 的期', mix_b, '；最后一期', rows[-1]['issue_no'], rows[-1].get('draw_status'))
