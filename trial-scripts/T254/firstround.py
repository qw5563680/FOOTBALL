"""Read-only: for every cross-year league and year, is the first match after 1 July a first round?"""
import sqlite3, sys, json
c = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
sys.path.insert(0, sys.argv[2])
from zucai.predict.goal_pricing.known_schedule import _verified_competitions
from zucai.predict.seasons import CALENDAR_LEAGUES, LEAGUE_SEASON_RULES
kinds, names = _verified_competitions()
leagues = [r[0] for r in c.execute("SELECT DISTINCT league FROM matches")]
odd = []; checked = 0
for l in sorted(leagues):
    if kinds.get(names.get(l, l)) != "league" or l in CALENDAR_LEAGUES or l in ("韩职", "日职", "日乙", "中超"): continue
    ys = [int(y) for (y,) in c.execute("SELECT DISTINCT substr(kickoff_utc,1,4) FROM matches WHERE league=?", (l,))]
    for y in sorted(ys):
        rows = c.execute("""SELECT m.kickoff_utc, m.match_id, (SELECT group_concat(DISTINCT round_label) FROM match_rounds r WHERE r.match_id=m.match_id)
          FROM matches m WHERE league=? AND kickoff_utc>=? AND kickoff_utc<? ORDER BY 1 LIMIT 3""", (l, f"{y}-07-01", f"{y+1}-07-01")).fetchall()
        if not rows: continue
        checked += 1
        lab = rows[0][2]
        if lab is None or not lab.rstrip().endswith("- 1"): odd.append((l, y, rows[0][0][:16], lab, rows[1][2] if len(rows) > 1 else None))
print("查了", checked, "个联赛季；头一场不是第 1 轮的", len(odd))
for o in odd: print("  ", o)
