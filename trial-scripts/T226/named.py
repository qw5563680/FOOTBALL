# 只读：给 50 场补上接口英文队名（数据分支 state/audit/apif_unmatched_teams.csv 的 team_id → english_name；附件里找到原件的 6 场用原件）。
import csv, json, re, sys
rows = json.load(open(sys.argv[1], encoding="utf-8")); en = {}
for r in csv.DictReader(open(sys.argv[2], encoding="utf-8", newline="")): en.setdefault(r["team_id"], r["english_name"])
orig = json.load(open(sys.argv[3], encoding="utf-8"))
miss = 0
for r in rows:
    o = orig.get(r["match_id"].split(":")[-1])
    for side in ("home", "away"):
        m = re.search(r"〔(\d+)〕", r[side])
        if m: r[side + "_en"] = en.get(m.group(1)) or (o or {}).get(side); miss += r[side + "_en"] is None
        elif o: r[side + "_en"] = o[side]
    if o: r["orig"] = {k: o[k] for k in ("status", "goals", "score", "round", "venue", "referee", "n_events", "n_lineups", "n_stats", "n_players")}
json.dump(rows, open(sys.argv[4], "w", encoding="utf-8"), ensure_ascii=False)
for r in rows: print(r["date"], r["league"], r.get("home_en") or r["home"], r["score"], r.get("away_en") or r["away"], "原件" if "orig" in r else "", sep=" | ")
print("没查到英文名的队", miss, "ok")
