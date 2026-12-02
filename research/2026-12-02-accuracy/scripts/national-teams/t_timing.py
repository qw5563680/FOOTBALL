import sys, time
exec(open(sys.argv[1]).read())
df = load_results(sys.argv[2])
cut = pd.Timestamp("2026-11-12")
tr = df[(df.date >= cut - pd.Timedelta(days=3650))]
t0 = time.time(); m = DC(730, ridge=1.0).fit(tr, cut); print("all-intl fit s", round(time.time()-t0,2), m.res.success, m.res.nit, len(m.teams), "home", round(m.home,3), "rho", round(m.rho,3), "mu", round(m.mu,3))
nl = df[df.tournament == "UEFA Nations League"]
t0 = time.time(); m2 = DC(730, ridge=1e-4, use_neutral=False).fit(nl, cut); print("NL-only fit s", round(time.time()-t0,2), m2.res.success, len(m2.teams), "home", round(m2.home,3), "rho", round(m2.rho,3))
for h,a in [("Netherlands","Greece"),("Norway","Wales"),("Greece","Serbia"),("Czech Republic","Spain"),("Finland","San Marino"),("Albania","Finland")]:
    print(h,a, np.round(m.probs(h,a),3), np.round(m2.probs(h,a),3), round(m.wsum[h],1), round(m2.wsum.get(h,0),1))
