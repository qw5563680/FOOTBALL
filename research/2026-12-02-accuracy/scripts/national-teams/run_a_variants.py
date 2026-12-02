import sys, json
exec(open(sys.argv[1]).read())
df = load_results(sys.argv[2])
rows = pd.read_json(sys.argv[3], lines=True)
rows["date"] = pd.to_datetime(rows.date)
A = np.array(rows.A_nl_only_dc730.tolist(), dtype=float)
bad = np.isnan(A).any(1)
print("NaN rows for A(ridge1e-4):", int(bad.sum()), rows.loc[bad, ["date","home_team","away_team","tournament"]].head(12).to_string())
NL = "UEFA Nations League"
nl_all = df[df.tournament == NL]
o = outcome_index(rows.home_score.to_numpy(), rows.away_score.to_numpy())
out = {}
for ridge in [1e-2, 1e-1, 1.0]:
    P = np.zeros((len(rows), 3))
    for d in sorted(rows.date.unique()):
        d = pd.Timestamp(d)
        idx = np.where(rows.date.to_numpy() == d.to_datetime64())[0]
        m = DC(730, ridge=ridge, use_neutral=False).fit(nl_all[nl_all.date < d], d)
        for r in idx:
            P[r] = m.probs(rows.home_team.iloc[r], rows.away_team.iloc[r], rows.neutral.iloc[r])
    out[ridge] = P
    rows[f"A_r{ridge}"] = [list(map(float, p)) for p in P]
B = np.array(rows.B_intl_dc730.tolist(), dtype=float)
month = rows.date.dt.to_period("M").astype(str).to_numpy()
for lab, mk in [("NL 2020-09+", rows.is_nl.to_numpy()), ("NL 2022-06+", rows.is_nl.to_numpy() & (rows.date >= "2022-06-01").to_numpy()), ("NL 2024-09+", rows.is_nl.to_numpy() & (rows.date >= "2024-09-01").to_numpy()), ("non-NL", ~rows.is_nl.to_numpy())]:
    print("==", lab, int(mk.sum()))
    for ridge, P in out.items():
        ll = logloss(P[mk], o[mk]); llb = logloss(B[mk], o[mk])
        print(f"  A ridge {ridge}: LL {ll.mean():.4f} acc {(P[mk].argmax(1)==o[mk]).mean():.3f} | B730 LL {llb.mean():.4f} acc {(B[mk].argmax(1)==o[mk]).mean():.3f} | B-A {np.round(boot_ci(llb-ll, clusters=month[mk]),4)}")
    if lab == "NL 2020-09+":
        a2 = A[mk]; ok = ~np.isnan(a2).any(1)
        print("  A ridge1e-4 on finite rows:", int(ok.sum()), round(float(logloss(a2[ok], o[mk][ok]).mean()),4), "B on same:", round(float(logloss(B[mk][ok], o[mk][ok]).mean()),4))
rows["date"] = rows.date.dt.strftime("%Y-%m-%d")
rows.to_json(sys.argv[4], orient="records", lines=True, force_ascii=False)
