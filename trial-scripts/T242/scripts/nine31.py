"""31 份冻结报告各自能不能出任九复式（用主干自己的 pick_nine_multi_plan）。只读、断网。用法 nine31.py <目录>"""
import sys, json, pathlib
from zucai.report.sfc import pick_nine_multi_plan
d = pathlib.Path(sys.argv[1]); ok = []; no = []
for p in sorted(d.glob("sfc_*.json")):
    r = json.load(open(p, encoding="utf-8")); iss = p.stem[4:]
    try:
        plan = pick_nine_multi_plan(r)
    except Exception as e:
        no.append((iss, type(e).__name__)); continue
    if plan and plan.get("lines"):
        ok.append((iss, plan.get("lines"), plan.get("max_lines"), len([s for s in plan.get("selections", []) if s]) if isinstance(plan.get("selections"), list) else None))
    else:
        no.append((iss, (plan or {}).get("reason") if isinstance(plan, dict) else plan))
print("出得了任九复式的期", len(ok)); print("  ", ok)
print("出不了的", len(no)); print("  ", no)
