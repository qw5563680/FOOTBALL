import json, sys
from collections import Counter, defaultdict
sys.path.insert(0, "/tmp/claude-0/-home-user-FOOTBALL/74d8e85b-803c-5b48-9c14-b3fca2ca2435/scratchpad/wf4/error-map/scripts")
from lib import WORK, History, parse, boot_mean_ci, boot_sum_share_ci
recs = json.load(open(WORK + "/hist_recs.json"))
H = History()
tot = sum(r["m_ll"] - r["k_ll"] for r in recs)
# promoted direction
rows = []
for r in recs:
    if not r.get("promoted"):
        continue
    hp, ap = r["prev_counts"]
    m = H.match[r["match_id"]]
    sides = []
    if hp == 0: sides.append(0)
    if ap == 0: sides.append(2)
    early = (r.get("season_games_min") or 0) < 10
    for s in sides:
        rows.append((early, s, r))
for early in (True, False):
    sel = [(s, r) for e, s, r in rows if e == early and not (r["prev_counts"][0] == 0 and r["prev_counts"][1] == 0)]
    n = len(sel)
    mp = sum(r["m_p"][s] for s, r in sel) / n
    kp = sum(r["k_p"][s] for s, r in sel) / n
    act = sum(1 for s, r in sel if r["actual"] == s) / n
    # opponent win
    mo = sum(r["m_p"][2 - s] for s, r in sel) / n
    ko = sum(r["k_p"][2 - s] for s, r in sel) / n
    ao = sum(1 for s, r in sel if r["actual"] == 2 - s) / n
    md = sum(r["m_p"][1] for s, r in sel) / n; kd = sum(r["k_p"][1] for s, r in sel) / n; ad = sum(1 for s, r in sel if r["actual"] == 1) / n
    print("early" if early else "later", "n", n, f"promoted win model {mp:.3f} closing {kp:.3f} actual {act:.3f} | draw {md:.3f} {kd:.3f} {ad:.3f} | opp win {mo:.3f} {ko:.3f} {ao:.3f}")
    # spread: mean abs diff model vs closing on promoted side
    ab = sum(abs(r["m_p"][s] - r["k_p"][s]) for s, r in sel) / n
    up = sum(1 for s, r in sel if r["m_p"][s] > r["k_p"][s] + 0.05); dn = sum(1 for s, r in sel if r["m_p"][s] < r["k_p"][s] - 0.05)
    print("   mean |model-closing| on promoted-side win", round(ab, 3), "model higher by >5pp:", up, "lower by >5pp:", dn)
# by number of top-flight matches in last 3 seasons for promoted team (how stale its history is)
def lastgap(team, lg, before):
    arr = H.by_team_league.get((team, lg), [])
    import bisect
    i = bisect.bisect_left(arr, before)
    return arr[i-1] if i else None
cat = defaultdict(list)
for e, s, r in rows:
    if not e: continue
    m = H.match[r["match_id"]]
    team = m[2] if s == 0 else m[3]
    ko = parse(m[4])
    # last league match before current season start: approximate as last match before ko-60d excluding current season games
    import bisect
    arr = H.by_team_league.get((team, r["league"]), [])
    sg = (r.get("season_games_min") or 0)
    # find last match older than 75 days (prior to summer/winter break)
    i = bisect.bisect_left(arr, ko.replace(tzinfo=ko.tzinfo) - __import__("datetime").timedelta(days=75))
    last = arr[i-1] if i else None
    if last is None:
        k = "该联赛无旧记录"
    else:
        yrs = (ko - last).days / 365.25
        k = "旧记录<=2年前" if yrs <= 2 else "旧记录2-5年前" if yrs <= 5 else "旧记录>5年前"
    cat[k].append(r)
for k, rs in cat.items():
    d = [r["m_ll"] - r["k_ll"] for r in rs]
    print(k, len(rs), round(sum(d)/len(d), 4), [round(x, 4) for x in boot_mean_ci(d)])
# away >= 0.8 bucket
ext = [r for r in recs if r["m_p"][2] >= 0.8 or r["m_p"][0] >= 0.85]
print("extreme model probs", len(ext), Counter(r["league"] for r in ext).most_common(8), Counter(bool(r.get("promoted")) for r in ext), Counter(r.get("season_games_min", 99) < 10 for r in ext))
for r in sorted(ext, key=lambda r: -(r["m_ll"] - r["k_ll"]))[:12]:
    m = H.match[r["match_id"]]
    print(r["league"], r["match_id"], H.team_name.get(m[2]), "v", H.team_name.get(m[3]), [round(x, 2) for x in r["m_p"]], [round(x, 2) for x in r["k_p"]], r["actual"], r.get("prev_counts"), r.get("season_games_min"), r.get("histlg365_min"))
# share of disagreement >0.10 from promoted-early
def dis(r): return max(abs(a - b) for a, b in zip(r["m_p"], r["k_p"]))
pe = [r for r in recs if r.get("promoted") and (r.get("season_games_min") or 0) < 10]
print("promoted-early share of matches", len(pe)/len(recs), "share with dis>0.10", sum(1 for r in pe if dis(r) > 0.10)/len(pe), "vs others", sum(1 for r in recs if not (r.get("promoted") and (r.get("season_games_min") or 0) < 10) and dis(r) > 0.10)/(len(recs)-len(pe)))
mask = [bool(r.get("promoted") and (r.get("season_games_min") or 0) < 10) for r in recs]
print("share CI promoted-early", boot_sum_share_ci([r["m_ll"] - r["k_ll"] for r in recs], mask, reps=500))
mask2 = [r["histlg365_min"] < 10 for r in recs]
print("share CI hist<10", boot_sum_share_ci([r["m_ll"] - r["k_ll"] for r in recs], mask2, reps=500))
both = [a or b for a, b in zip(mask, mask2)]
print("union n", sum(both), "share", sum(r["m_ll"] - r["k_ll"] for r, b in zip(recs, both) if b) / tot)
rest = [r for r, b in zip(recs, both) if not b]
d = [r["m_ll"] - r["k_ll"] for r in rest]
print("rest n", len(rest), "diff", sum(d)/len(d), boot_mean_ci(d))
# by season x promoted-early
for s in ["2425", "2526", "2627", "2024", "2025", "2026"]:
    for flag in (True, False):
        rs = [r for r, b in zip(recs, both) if r["season"] == s and b == flag]
        if rs:
            d = [r["m_ll"] - r["k_ll"] for r in rs]
            print(s, "thin" if flag else "rest", len(rs), round(sum(d)/len(d), 4))
