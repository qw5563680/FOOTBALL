"""Walk-forward backtest on historical national-team matches (offline CC0 results.csv).

Usage: python3 -I run_backtest.py ntlib.py results.csv out_dir
No market data is read here at all.
"""

import json
import sys
import time

exec(open(sys.argv[1]).read())
df = load_results(sys.argv[2])
out = sys.argv[3]

EVAL_START = pd.Timestamp("2020-09-01")
NL = "UEFA Nations League"
nl_all = df[df.tournament == NL]
uefa = set(nl_all.home_team) | set(nl_all.away_team)
print("UEFA teams seen in NL:", len(uefa))

# ---- Elo over full history (online, day-start snapshots)
t0 = time.time()
pre_h, pre_a, n_h, n_a, final_rating = elo_pass(df)
df["elo_h"], df["elo_a"], df["n_h"], df["n_a"] = pre_h, pre_a, n_h, n_a
df["elo_dr"] = df.elo_h - df.elo_a + np.where(df.neutral, 0.0, 100.0)
df["o"] = outcome_index(df.home_score.to_numpy(), df.away_score.to_numpy())
print("elo pass s", round(time.time() - t0, 1))
# ordered-logit mapping fitted ONLY on matches before evaluation starts
cal = df[(df.date >= "2010-01-01") & (df.date < "2018-08-31") & (df.n_h >= 20) & (df.n_a >= 20)]
ol = fit_ordered_logit(cal.elo_dr.to_numpy(), cal.o.to_numpy())
print("ordered logit (fit 2010-01..2018-08, n=%d):" % len(cal), np.round(ol, 5))

# ---- evaluation sets
ev = df[(df.date >= EVAL_START) & df.home_team.isin(uefa) & df.away_team.isin(uefa)].copy()
ev["is_nl"] = ev.tournament.eq(NL)
print("eval matches (UEFA vs UEFA, since 2020-09):", len(ev), "of which NL:", int(ev.is_nl.sum()))

train_all = df[df.date >= "2008-01-01"]
variants = {
    "A_nl_only_dc730": dict(data="nl", hl=730, ridge=1e-4, neutral=False),
    "B_intl_dc730": dict(data="all", hl=730, ridge=1.0, neutral=True),
    "B_intl_dc365": dict(data="all", hl=365, ridge=1.0, neutral=True),
    "B_intl_dc1095": dict(data="all", hl=1095, ridge=1.0, neutral=True),
    "B_intl_dc730_friendly05": dict(data="all", hl=730, ridge=1.0, neutral=True, fw=0.5),
    "B_intl_dc730_noneutral": dict(data="all", hl=730, ridge=1.0, neutral=False),
}
train_all = train_all.assign(fw=np.where(train_all.tournament.eq("Friendly"), 0.5, 1.0))
preds = {k: np.zeros((len(ev), 3)) for k in variants}
dates = sorted(ev.date.unique())
t0 = time.time()
for d in dates:
    d = pd.Timestamp(d)
    rows = np.where(ev.date.to_numpy() == d.to_datetime64())[0]
    sub = ev.iloc[rows]
    for name, v in variants.items():
        if v["data"] == "nl":
            tr = nl_all[nl_all.date < d]
        else:
            tr = train_all[(train_all.date < d) & (train_all.date >= d - pd.Timedelta(days=3650))]
        m = DC(v["hl"], ridge=v["ridge"], use_neutral=v["neutral"]).fit(
            tr, d, weight_col="fw" if v.get("fw") else None
        )
        for r, row in zip(rows, sub.itertuples()):
            preds[name][r] = m.probs(row.home_team, row.away_team, row.neutral)
print("dc fits s", round(time.time() - t0, 1), "dates", len(dates))
preds["C_elo_ologit"] = ologit_probs(ol, ev.elo_dr.to_numpy())
preds["D_blend_B730_C"] = 0.5 * preds["B_intl_dc730"] + 0.5 * preds["C_elo_ologit"]
preds["E_blend_A_B730"] = 0.5 * preds["A_nl_only_dc730"] + 0.5 * preds["B_intl_dc730"]
preds["uniform"] = np.full((len(ev), 3), 1 / 3)

o = ev.o.to_numpy()
ev["month"] = ev.date.dt.to_period("M").astype(str)
res = {}


def summarize(mask, label):
    rows = {}
    base = logloss(preds["A_nl_only_dc730"][mask], o[mask])
    for k, P in preds.items():
        ll = logloss(P[mask], o[mask])
        acc = (P[mask].argmax(1) == o[mask]).mean()
        diff = ll - base
        mean, lo, hi = boot_ci(diff, clusters=ev.month.to_numpy()[mask])
        rows[k] = dict(
            n=int(mask.sum()),
            log_loss=round(float(ll.mean()), 4),
            brier=round(float(brier(P[mask], o[mask]).mean()), 4),
            acc=round(float(acc), 4),
            mean_p_draw=round(float(P[mask][:, 1].mean()), 3),
            ll_minus_A=round(mean, 4),
            ci95_cluster_month=[round(lo, 4), round(hi, 4)],
        )
    res[label] = rows
    print("\n==", label, "n=", int(mask.sum()), "draw rate", round(float((o[mask] == 1).mean()), 3))
    for k, r in rows.items():
        print(f"  {k:28s} LL {r['log_loss']:.4f}  Brier {r['brier']:.4f}  acc {r['acc']:.3f}  "
              f"pD {r['mean_p_draw']:.3f}  dLL vs A {r['ll_minus_A']:+.4f} {r['ci95_cluster_month']}")


nl_mask = ev.is_nl.to_numpy()
summarize(nl_mask, "NL 2020-09..2026-10")
summarize(nl_mask & (ev.date >= "2022-06-01").to_numpy(), "NL 2022-06..2026-10")
summarize(nl_mask & (ev.date >= "2024-09-01").to_numpy(), "NL 2024-09..2026-10")
summarize(~nl_mask, "non-NL UEFA-vs-UEFA (WCQ/EQ/Euro/friendly) 2020-09..2026-10")
summarize(np.ones(len(ev), bool), "all UEFA-vs-UEFA 2020-09..2026-10")

# B730 vs C and D vs B paired (NL)
for a, b in [("D_blend_B730_C", "B_intl_dc730"), ("C_elo_ologit", "B_intl_dc730"), ("D_blend_B730_C", "C_elo_ologit")]:
    for lab, mk in [("NL", nl_mask), ("all", np.ones(len(ev), bool))]:
        d = logloss(preds[a][mk], o[mk]) - logloss(preds[b][mk], o[mk])
        print(f"paired {a} - {b} [{lab}]", [round(v, 4) for v in boot_ci(d, clusters=ev.month.to_numpy()[mk])])

json.dump(res, open(out + "/backtest_summary.json", "w"), indent=1, ensure_ascii=False)
ev_out = ev[["date", "home_team", "away_team", "home_score", "away_score", "tournament", "neutral", "is_nl"]].copy()
ev_out["date"] = ev_out.date.dt.strftime("%Y-%m-%d")
for k, P in preds.items():
    ev_out[k] = [list(map(lambda v: round(float(v), 5), p)) for p in P]
ev_out.to_json(out + "/backtest_rows.jsonl", orient="records", lines=True, force_ascii=False)
json.dump(dict(ologit=list(map(float, ol)), elo_final_top=sorted(((round(v), k) for k, v in final_rating.items()), reverse=True)[:30]),
          open(out + "/elo_info.json", "w"), ensure_ascii=False)
print("written")
