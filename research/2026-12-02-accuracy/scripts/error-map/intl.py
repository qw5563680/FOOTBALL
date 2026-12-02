"""Does broader international history help Nations League predictions? Elo, controlled comparison."""
import csv, math, sys
from collections import defaultdict
sys.path.insert(0, "/tmp/claude-0/-home-user-FOOTBALL/74d8e85b-803c-5b48-9c14-b3fca2ca2435/scratchpad/wf4/error-map/scripts")
from lib import boot_mean_ci
path = sys.argv[1]
rows = list(csv.DictReader(open(path, encoding="utf-8")))
rows = [r for r in rows if r["home_score"] not in ("", "NA") and r["date"] >= "1990-01-01"]
rows.sort(key=lambda r: r["date"])
NL = "UEFA Nations League"
def kfac(t):
    if t == "FIFA World Cup": return 60
    if t in ("UEFA Euro", "Copa América", "African Cup of Nations", "AFC Asian Cup", "Gold Cup"): return 50
    if "qualification" in t or "Nations League" in t: return 40
    if t == "Friendly": return 20
    return 30
def run(use):
    R = defaultdict(lambda: 1500.0)
    preds = []
    for r in rows:
        h, a = r["home_team"], r["away_team"]
        hs, as_ = int(r["home_score"]), int(r["away_score"])
        neutral = r["neutral"].upper() == "TRUE"
        dr = R[h] - R[a] + (0 if neutral else 100)
        if r["tournament"] == NL:
            preds.append((r["date"], dr, 0 if hs > as_ else 1 if hs == as_ else 2, h, a))
        if not use(r):
            continue
        we = 1 / (10 ** (-dr / 400) + 1)
        w = 1.0 if hs > as_ else 0.5 if hs == as_ else 0.0
        g = abs(hs - as_)
        mult = 1 if g <= 1 else 1.5 if g == 2 else (11 + g) / 8
        delta = kfac(r["tournament"]) * mult * (w - we)
        R[h] += delta; R[a] -= delta
    return preds
def probs(dr, a, c):
    x = a * dr / 400
    ph = 1 / (1 + math.exp(-(x - c)))
    pa = 1 / (1 + math.exp(-(-x - c)))
    pd = max(1e-6, 1 - ph - pa)
    s = ph + pd + pa
    return [ph / s, pd / s, pa / s]
def fit(preds):
    best = None
    for a in [x / 10 for x in range(5, 41)]:
        for c in [x / 20 for x in range(0, 21)]:
            v = sum(-math.log(probs(dr, a, c)[y]) for _, dr, y, _, _ in preds) / len(preds)
            if best is None or v < best[0]:
                best = (v, a, c)
    return best
variants = {
    "NL-only": lambda r: r["tournament"] == NL,
    "all-internationals": lambda r: True,
    "competitive-only(no friendlies)": lambda r: r["tournament"] != "Friendly",
}
res = {}
for name, use in variants.items():
    p = run(use)
    train = [x for x in p if x[0] < "2024-07-01"]
    test = [x for x in p if x[0] >= "2024-07-01"]
    v, a, c = fit(train)
    lls = [-math.log(probs(dr, a, c)[y]) for _, dr, y, _, _ in test]
    res[name] = (test, lls)
    print(f"{name}: fit on {len(train)} NL matches (<2024-07) a={a} c={c} train LL {v:.4f} | test n={len(test)} LL {sum(lls)/len(lls):.4f}")
base = res["NL-only"][1]
for name in ("all-internationals", "competitive-only(no friendlies)"):
    d = [x - y for x, y in zip(res[name][1], base)]
    print(f"{name} minus NL-only: {sum(d)/len(d):+.4f} {tuple(round(x,4) for x in boot_mean_ci(d))}")
# breakdown by season window
for lo, hi in (("2024-07-01", "2025-07-01"), ("2025-07-01", "2026-12-31")):
    idx = [i for i, x in enumerate(res["NL-only"][0]) if lo <= x[0] < hi]
    if idx:
        b = sum(base[i] for i in idx) / len(idx); al = sum(res["all-internationals"][1][i] for i in idx) / len(idx)
        print(lo, hi, len(idx), "NL-only", round(b, 4), "all", round(al, 4))
# how many prior matches per team in NL-only vs all, before 2026-09
cnt_nl = defaultdict(int); cnt_all = defaultdict(int)
for r in rows:
    if "2024-09-01" <= r["date"] < "2026-09-01":
        for t in (r["home_team"], r["away_team"]):
            cnt_all[t] += 1
            if r["tournament"] == NL: cnt_nl[t] += 1
teams = [t for t in cnt_nl]
import statistics
print("UEFA teams", len(teams), "median matches 2024-09..2026-08: NL-only", statistics.median(cnt_nl[t] for t in teams), "all", statistics.median(cnt_all[t] for t in teams))
