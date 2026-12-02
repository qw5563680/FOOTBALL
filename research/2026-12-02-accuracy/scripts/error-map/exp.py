import json, sys, math
from collections import defaultdict
sys.path.insert(0, "/tmp/claude-0/-home-user-FOOTBALL/74d8e85b-803c-5b48-9c14-b3fca2ca2435/scratchpad/wf4/error-map/scripts")
from lib import WORK, ll, boot_mean_ci, comp_type
ps = json.load(open(WORK + "/t100x/extract/parameter-selection.json"))
sel = ps["selected"] if "selected" in ps else None
grid = [g["parameters"] for g in ps["grid"]]
target = json.load(open(WORK + "/t100x/extract/report.json"))["parameter_selection"]["selected"]
idx = grid.index(target)
print("selected ELO idx", idx, target, "grid size", len(grid))
# tuning-phase ELO predictions (selected candidate)
elo = {}
for line in open(WORK + "/t100x/extract/tuning.jsonl"):
    r = json.loads(line)
    if r["excluded"] or not r["rating_candidates"]:
        continue
    elo[r["match_id"]] = r["rating_candidates"][idx]
hist = json.load(open(WORK + "/hist_recs.json"))
def flat(p, t):
    q = [max(x, 1e-12) ** t for x in p]; s = sum(q); return [x / s for x in q]
# ---- Experiment A: flatten thin-history predictions; choose tau on season 2425 (+2024 calendar), evaluate later seasons
thin = lambda r: r["histlg365_min"] < 10
sel_set = [r for r in hist if r["season"] in ("2425", "2024", "2025") and thin(r)]
best = None
for t in [x / 20 for x in range(4, 21)]:
    v = sum(ll(flat(r["m_p"], t), r["actual"]) for r in sel_set) / len(sel_set)
    if best is None or v < best[1]:
        best = (t, v)
print("A: selection set n", len(sel_set), "best tau", best)
ev = [r for r in hist if r["season"] in ("2526", "2627", "2026")]
t = best[0]
d = [ll(flat(r["m_p"], t), r["actual"]) - r["m_ll"] if thin(r) else 0.0 for r in ev]
print("A: eval n", len(ev), "thin n", sum(1 for r in ev if thin(r)), "mean change all", round(sum(d)/len(d), 4), boot_mean_ci(d, reps=500))
dt = [x for x, r in zip(d, ev) if thin(r)]
print("A: mean change on thin", round(sum(dt)/len(dt), 4), boot_mean_ci(dt, reps=500))
gap = sum(r["m_ll"] - r["k_ll"] for r in ev) / len(ev)
print("A: eval gap before", round(gap, 4), "after", round(gap + sum(d)/len(d), 4))
# ---- Experiment B: hybrid — use ELO for thin-history matches (tuning phase: ELO params chosen in-sample on this phase)
both = [r for r in hist if r["match_id"] in elo]
print("B: walk-forward rows with ELO", len(both), "of", len(hist))
for w in (1.0, 0.5):
    dd = []
    for r in both:
        if thin(r):
            e = elo[r["match_id"]]
            p = [w * a + (1 - w) * b for a, b in zip(e, r["m_p"])]
            dd.append(ll(p, r["actual"]) - r["m_ll"])
        else:
            dd.append(0.0)
    tn = [x for x, r in zip(dd, both) if thin(r)]
    print(f"B: w_elo={w} thin n={len(tn)} change on thin {sum(tn)/len(tn):+.4f} {boot_mean_ci(tn, reps=500)} | all {sum(dd)/len(dd):+.4f}")
    gap = sum(r["m_ll"] - r["k_ll"] for r in both) / len(both)
    print("   gap vs closing before", round(gap, 4), "after", round(gap + sum(dd)/len(dd), 4))
# rest (not thin): elo vs official
rest = [r for r in both if not thin(r)]
dr = [ll(elo[r["match_id"]], r["actual"]) - r["m_ll"] for r in rest]
print("B: non-thin elo minus official", round(sum(dr)/len(dr), 4), boot_mean_ci(dr, reps=500), len(dr))
# ---- Experiment C: same hybrid on T100 validation (out of sample for both)
rows = json.load(open(WORK + "/t100_rows.json"))
dom = [x for x in rows if comp_type(x["lg"]) == "国内联赛" and x["hist"] is not None]
for w in (1.0, 0.5):
    dd = [(ll([w * a + (1 - w) * b for a, b in zip(x["e"], x["o"])], x["y"]) - ll(x["o"], x["y"])) if x["hist"] < 10 else 0.0 for x in dom]
    tn = [v for v, x in zip(dd, dom) if x["hist"] < 10]
    print(f"C: T100 validation domestic n={len(dom)} thin={len(tn)} w={w} change thin {sum(tn)/len(tn):+.4f} {boot_mean_ci(tn, reps=1000)} all {sum(dd)/len(dd):+.4f} {boot_mean_ci(dd, reps=1000)}")
    km = [(v, x) for v, x in zip(dd, dom) if x["k"]]
    gap = sum(ll(x["o"], x["y"]) - ll(x["k"], x["y"]) for v, x in km) / len(km)
    print("   with market n", len(km), "gap before", round(gap, 4), "after", round(gap + sum(v for v, x in km) / len(km), 4))
# A on T100 validation too
dd = [(ll(flat(x["o"], t), x["y"]) - ll(x["o"], x["y"])) if x["hist"] < 10 else 0.0 for x in dom]
tn = [v for v, x in zip(dd, dom) if x["hist"] < 10]
print(f"A on T100 validation: thin change {sum(tn)/len(tn):+.4f} {boot_mean_ci(tn, reps=1000)} all {sum(dd)/len(dd):+.4f}")
