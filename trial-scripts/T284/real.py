"""三处小修在真数据上的改前改后：C51、C30、☆45。只读。"""
import json, sys, shutil
from collections import Counter
from pathlib import Path
from zucai import sfc_draws
from zucai.identity_gate_evidence import outcome
from zucai.report import sfc as report
work, state, run467 = map(Path, sys.argv[1:4])
tmp = work.parent / "m284run"; shutil.rmtree(tmp, ignore_errors=True); shutil.copytree(work, tmp)
r = sfc_draws.report(tmp)
print("C51", {k: r.get(k) for k in ("500网核对期数", "500网重读次数", "500网不一致期数", "500网差异", "500网没给销售额")})
doc = json.loads((run467 / "sfc.json").read_text(encoding="utf-8"))
text = report._markdown(doc).decode()
words = [l.split("|")[-2] for l in text.splitlines() if l.startswith("|") and l.split("|")[1].isdigit()]
print("C30", [(i, w) for i, w in enumerate(words, 1) if w in ("P2 实验", "正式预测", "实验")])
stored = (run467 / "report.md").read_text(encoding="utf-8")
print("C30 和当时那份逐字节一样", stored == text)
rows = {m[0]: dict(match_id=m[0], source=m[1], league=m[2], home_team_id=m[3], away_team_id=m[4], kickoff_utc=m[5], status=m[7], counterpart_id=m[10]) for m in map(json.loads, open(state / "matches.jsonl", encoding="utf-8"))}
res = {x[0]: dict(match_id=x[0], home_goals=x[1], away_goals=x[2]) for x in map(json.loads, open(state / "results.jsonl", encoding="utf-8"))}
by = {}
for m in rows.values():
    if m["counterpart_id"] in rows: by.setdefault(m["counterpart_id"], []).append(m)
count = Counter()
for mid, others in by.items():
    small = dict(matches={x["match_id"]: x for x in (rows[mid], *others)}, results=res)
    kind = "+".join(sorted({rows[mid]["source"], *(o["source"] for o in others)}))
    try: outcome(small, mid); count[kind, "过"] += 1
    except ValueError as exc: count[kind, "拒"] += 1
print("☆45", sorted(count.items()))
