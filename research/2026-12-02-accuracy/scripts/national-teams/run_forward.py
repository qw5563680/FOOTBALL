"""Forward check on production-scored NL matches (Nov 2026) + JC 国际赛 friendlies.

Model inputs: CC0 results.csv (<= 2026-10-06) + project result rows dated before each
prediction day. Market probabilities are read ONLY for the comparison columns.
Usage: python3 -I run_forward.py ntlib.py results.csv scored.jsonl zucai.db out_dir
"""

import json
import sqlite3
import sys

exec(open(sys.argv[1]).read())
df = load_results(sys.argv[2])
scored = [json.loads(line) for line in open(sys.argv[3])]
db = sqlite3.connect(sys.argv[4])
out = sys.argv[5]

ZH = {
    "土耳其": "Turkey", "比利时": "Belgium", "亚美尼亚": "Armenia", "塞浦路斯": "Cyprus",
    "黑山": "Montenegro", "拉脱维亚": "Latvia", "英格兰": "England", "克罗地亚": "Croatia",
    "捷克": "Czech Republic", "西班牙": "Spain", "阿尔巴尼亚": "Albania", "芬兰": "Finland",
    "摩尔多瓦": "Moldova", "哈萨克": "Kazakhstan", "保加利亚": "Bulgaria", "冰岛": "Iceland",
    "苏格兰": "Scotland", "北马其顿": "North Macedonia", "塞尔维亚": "Serbia", "德国": "Germany",
    "卢森堡": "Luxembourg", "爱沙尼亚": "Estonia", "斯洛伐克": "Slovakia",
    "法罗群岛": "Faroe Islands", "斯洛文尼": "Slovenia", "瑞士": "Switzerland",
    "荷兰": "Netherlands", "希腊": "Greece", "格鲁吉亚": "Georgia", "匈牙利": "Hungary",
    "挪威": "Norway", "威尔士": "Wales", "奥地利": "Austria", "爱尔兰": "Republic of Ireland",
    "瑞典": "Sweden", "波黑": "Bosnia and Herzegovina", "罗马尼亚": "Romania", "波兰": "Poland",
    "葡萄牙": "Portugal", "丹麦": "Denmark", "圣马力诺": "San Marino", "意大利": "Italy",
    "北爱尔兰": "Northern Ireland", "科索沃": "Kosovo",
    # JC 国际赛
    "日本": "Japan", "乌拉圭": "Uruguay", "韩国": "South Korea", "厄瓜多尔": "Ecuador",
    "中国": "China", "马尔代夫": "Maldives", "澳大利亚": "Australia", "巴西": "Brazil",
    "美国": "United States", "秘鲁": "Peru", "加拿大": "Canada", "智利": "Chile",
    "新西兰": "New Zealand", "委内瑞拉": "Venezuela", "乌兹别克": "Uzbekistan",
    "塔吉克": "Tajikistan", "新加坡": "Singapore", "巴拉圭": "Paraguay", "阿根廷": "Argentina",
    "哥伦比亚": "Colombia", "马来西亚": "Malaysia", "巴林": "Bahrain",
}
known = set(df.home_team) | set(df.away_team)
missing = [v for v in ZH.values() if v not in known]
assert not missing, missing


def team_rows(league):
    q = """select m.match_id, m.kickoff_utc, th.name, ta.name, r.home_goals, r.away_goals
           from matches m join teams th on th.id=m.home_team_id join teams ta on ta.id=m.away_team_id
           join results r on r.match_id=m.match_id where m.source='jc' and m.league=?"""
    return db.execute(q, (league,)).fetchall()


extra = []
for league, tour in [("欧国联", "UEFA Nations League"), ("国际赛", "Friendly")]:
    for mid, ko, h, a, hg, ag in team_rows(league):
        if h in ZH and a in ZH:
            extra.append(dict(match_id=mid, date=pd.Timestamp(ko[:10]), home_team=ZH[h], away_team=ZH[a],
                              home_score=int(hg), away_score=int(ag), tournament=tour,
                              city="", country="", neutral=False))
extra = pd.DataFrame(extra)
# only rows NOT already in results.csv (results.csv ends 2026-10-06)
extra = extra[extra.date > df.date.max()].copy()
hist = pd.concat([df, extra.drop(columns=["match_id"])], ignore_index=True).sort_values(
    ["date", "home_team", "away_team"], kind="mergesort").reset_index(drop=True)
print("results.csv max date", df.date.max().date(), "| project rows appended after it:", len(extra))

# Elo over the combined history; mapping fitted on 2010-01..2018-08 only
pre_h, pre_a, n_h, n_a, _ = elo_pass(hist)
hist["elo_dr"] = pre_h - pre_a + np.where(hist.neutral, 0.0, 100.0)
hist["o"] = outcome_index(hist.home_score.to_numpy(), hist.away_score.to_numpy())
hist["n_h"], hist["n_a"] = n_h, n_a
cal = hist[(hist.date >= "2010-01-01") & (hist.date < "2018-08-31") & (hist.n_h >= 20) & (hist.n_a >= 20)]
ol = fit_ordered_logit(cal.elo_dr.to_numpy(), cal.o.to_numpy())


def elo_at(day, home, away, neutral):
    """Rating at day start: replay history strictly before `day`."""
    sub = hist[hist.date < day]
    _, _, _, _, rating = elo_pass(sub)
    dr = rating.get(home, 1500) - rating.get(away, 1500) + (0 if neutral else 100)
    return ologit_probs(ol, [dr])[0]


elo_cache = {}


def elo_probs(day, home, away, neutral):
    if day not in elo_cache:
        elo_cache[day] = elo_pass(hist[hist.date < day])[4]
    rating = elo_cache[day]
    dr = rating.get(home, 1500) - rating.get(away, 1500) + (0 if neutral else 100)
    return ologit_probs(ol, [dr])[0]


dc_cache = {}


def dc_probs(kind, day, home, away, neutral):
    key = (kind, day)
    if key not in dc_cache:
        if kind == "A":
            tr = hist[(hist.tournament == "UEFA Nations League") & (hist.date < day)]
            dc_cache[key] = DC(730, ridge=0.1, use_neutral=False).fit(tr, day)
        else:
            tr = hist[(hist.date < day) & (hist.date >= day - pd.Timedelta(days=3650))]
            dc_cache[key] = DC(730, ridge=1.0, use_neutral=True).fit(tr, day)
    return dc_cache[key].probs(home, away, neutral)


IDX = {"h": 0, "d": 1, "a": 2}
recs = []
for r in scored:
    if r["league"] != "欧国联" or r["model_name"] != "dixon-coles":
        continue
    h, a = db.execute(
        "select th.name, ta.name from matches m join teams th on th.id=m.home_team_id "
        "join teams ta on ta.id=m.away_team_id where m.match_id=?", (r["match_id"],)).fetchone()
    day = pd.Timestamp(r["kickoff_utc"][:10])
    H, A = ZH[h], ZH[a]
    rec = dict(match_id=r["match_id"], day=str(day.date()), home=H, away=A, o=IDX[r["actual"]],
               prod=[r["model_probabilities"][k] for k in "hda"],
               market=[r["market"]["probabilities"][k] for k in "hda"] if r.get("market") else None)
    rec["A"] = list(dc_probs("A", day, H, A, False))
    rec["B"] = list(dc_probs("B", day, H, A, False))
    rec["C"] = list(elo_probs(day, H, A, False))
    rec["D"] = list(0.5 * np.array(rec["B"]) + 0.5 * np.array(rec["C"]))
    recs.append(rec)


def report(recs, label, keys):
    o = np.array([x["o"] for x in recs])
    print(f"\n== {label}  n={len(recs)}")
    base = logloss(np.array([x["prod"] for x in recs]), o) if "prod" in keys else None
    for k in keys:
        P = np.array([x[k] for x in recs], dtype=float)
        ll = logloss(P, o)
        line = f"  {k:7s} LL {ll.mean():.4f}  acc {(P.argmax(1) == o).mean():.3f}  pD {P[:,1].mean():.3f}"
        if base is not None and k != "prod":
            m, lo, hi = boot_ci(ll - base)
            line += f"  dLL vs prod {m:+.4f} [{lo:+.4f},{hi:+.4f}]"
        print(line)


report(recs, "NL Nov-2026, all 40", ["prod", "A", "B", "C", "D"])
withm = [x for x in recs if x["market"]]
report(withm, "NL Nov-2026 with JC odds (market = comparison only)", ["prod", "A", "B", "C", "D", "market"])
corr = np.corrcoef(np.array([x["prod"][0] for x in recs]), np.array([x["A"][0] for x in recs]))[0, 1]
print("corr(prod pH, replica A pH) =", round(float(corr), 3),
      "mean |diff| =", round(float(np.mean([abs(x["prod"][0] - x["A"][0]) for x in recs])), 3))

# JC 国际赛 friendlies: no production model today; market only for comparison
q = """select m.match_id, m.kickoff_utc, th.name, ta.name, r.home_goals, r.away_goals
       from matches m join teams th on th.id=m.home_team_id join teams ta on ta.id=m.away_team_id
       join results r on r.match_id=m.match_id where m.source='jc' and m.league='国际赛' order by m.kickoff_utc"""
fr = []
for mid, ko, h, a, hg, ag in db.execute(q).fetchall():
    day = pd.Timestamp(ko[:10])
    H, A = ZH[h], ZH[a]
    nrow = df[(df.date == day) & (df.home_team == H) & (df.away_team == A)]
    neutral = bool(nrow.neutral.iloc[0]) if len(nrow) else False
    snaps = db.execute(
        "select o.snapshot_utc, o.selection, o.price from odds o where o.match_id=? and o.pool='had' "
        "and o.line=0 and o.snapshot_utc < ? order by o.snapshot_utc", (mid, ko)).fetchall()
    latest = {}
    for s, sel, p in snaps:
        latest.setdefault(s, {})[sel] = p
    mk = None
    for s in sorted(latest, reverse=True):
        if set(latest[s]) >= {"h", "d", "a"}:
            inv = np.array([1 / latest[s][k] for k in "hda"])
            mk = list(inv / inv.sum())
            break
    o = 0 if hg > ag else (1 if hg == ag else 2)
    fr.append(dict(match_id=mid, day=str(day.date()), home=H, away=A, neutral=neutral, o=o,
                   B=list(dc_probs("B", day, H, A, neutral)), C=list(elo_probs(day, H, A, neutral)),
                   market=mk))
for x in fr:
    x["D"] = list(0.5 * np.array(x["B"]) + 0.5 * np.array(x["C"]))
    x["uniform"] = [1 / 3] * 3
frm = [x for x in fr if x["market"]]
report(fr, "JC 国际赛 friendlies Sep-Nov 2026 (no production model)", ["uniform", "B", "C", "D"])
report(frm, "JC 国际赛 with odds", ["uniform", "B", "C", "D", "market"])
json.dump(dict(nl=recs, friendlies=fr, ologit=list(map(float, ol))),
          open(out + "/forward_rows.json", "w"), ensure_ascii=False, indent=0)
