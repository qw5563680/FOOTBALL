"""Variant using ONLY apif international rows already in the project DB (no new source)."""
import sys, re, sqlite3, json
exec(open(sys.argv[1]).read())
db = sqlite3.connect(sys.argv[2])
SENIOR = ['国际友谊赛','欧国联','世预赛欧洲区','世预赛亚洲区','世预赛南美区','世预赛洲际附加赛','欧洲杯','世界杯','欧预赛','非洲杯','美洲杯','金杯赛','亚洲杯','东亚锦','国际足联系列赛']
FINALS = {'欧洲杯','世界杯','非洲杯','美洲杯','金杯赛','亚洲杯','东亚锦'}
q = """select m.match_id, m.league, m.kickoff_utc, th.name, th.aliases, ta.name, ta.aliases, r.home_goals, r.away_goals
       from matches m join teams th on th.id=m.home_team_id join teams ta on ta.id=m.away_team_id
       join results r on r.match_id=m.match_id where m.source='apif' and m.league in (%s)""" % ",".join("?"*len(SENIOR))
def apid(name, aliases):
    m = re.fullmatch(r"apif:team:(\d+)", name or "")
    if m: return m.group(1)
    ids = set(re.findall(r"apif:[^:\"]+:team:(\d+)", aliases or ""))
    return ids.pop() if len(ids) == 1 else None
rows = []
for mid, lg, ko, hn, hal, an, aal, hg, ag in db.execute(q, SENIOR):
    h, a = apid(hn, hal), apid(an, aal)
    if h and a and hg is not None:
        rows.append(dict(match_id=mid, date=pd.Timestamp(ko[:10]), home_team=h, away_team=a, home_score=int(hg), away_score=int(ag),
                         tournament=lg, neutral=lg in FINALS))
d = pd.DataFrame(rows).sort_values(["date","home_team","away_team"], kind="mergesort").reset_index(drop=True)
print("apif senior international rows with results:", len(d), "teams:", d.home_team.nunique(), "span", d.date.min().date(), d.date.max().date())
print(d.groupby("tournament").size().to_dict())
nl = d[d.tournament == "欧国联"]
uefa = set(nl.home_team) | set(nl.away_team)
cnt = pd.concat([d.home_team, d.away_team]).value_counts()
nlc = pd.concat([nl.home_team, nl.away_team]).value_counts()
cut = pd.Timestamp("2026-11-12")
recent = d[d.date >= cut - pd.Timedelta(days=4*365)]
rc = pd.concat([recent.home_team, recent.away_team]).value_counts()
rn = nl[nl.date >= cut - pd.Timedelta(days=4*365)]
rnc = pd.concat([rn.home_team, rn.away_team]).value_counts()
print("UEFA NL teams:", len(uefa), "| matches per UEFA team in DB all-intl (median/min):", int(cnt[list(uefa)].median()), int(cnt[list(uefa)].min()),
      "| NL-only (median/min):", int(nlc.median()), int(nlc.min()))
print("last 4y before 2026-11-12: all-intl median", int(rc.reindex(list(uefa)).fillna(0).median()), "NL-only median", int(rnc.reindex(list(uefa)).fillna(0).median()))
ev = nl[(nl.date >= "2020-09-01") & (nl.date <= "2026-10-06")]
o = outcome_index(ev.home_score.to_numpy(), ev.away_score.to_numpy())
P = {k: np.zeros((len(ev), 3)) for k in ["A_dbnl_r0.1", "B_db_all"]}
for day in sorted(ev.date.unique()):
    day = pd.Timestamp(day)
    idx = np.where(ev.date.to_numpy() == day.to_datetime64())[0]
    mA = DC(730, ridge=0.1, use_neutral=False).fit(nl[nl.date < day], day)
    tr = d[(d.date < day) & (d.date >= day - pd.Timedelta(days=3650))]
    mB = DC(730, ridge=1.0, use_neutral=True).fit(tr, day)
    for r in idx:
        row = ev.iloc[r]
        P["A_dbnl_r0.1"][r] = mA.probs(row.home_team, row.away_team, False)
        P["B_db_all"][r] = mB.probs(row.home_team, row.away_team, False)
month = ev.date.dt.to_period("M").astype(str).to_numpy()
for lab, mk in [("NL 2020-09+", np.ones(len(ev), bool)), ("NL 2022-06+", (ev.date >= "2022-06-01").to_numpy()), ("NL 2024-09+", (ev.date >= "2024-09-01").to_numpy())]:
    la = logloss(P["A_dbnl_r0.1"][mk], o[mk]); lb = logloss(P["B_db_all"][mk], o[mk])
    print(f"{lab} n={mk.sum()}: A LL {la.mean():.4f} acc {(P['A_dbnl_r0.1'][mk].argmax(1)==o[mk]).mean():.3f} | B_db LL {lb.mean():.4f} acc {(P['B_db_all'][mk].argmax(1)==o[mk]).mean():.3f} | B-A {np.round(boot_ci(lb-la, clusters=month[mk]),4)}")
