"""德岛那一场（apif:861751）：从两份接口原件里取事实。只读。用法：toku.py <天皇杯 2022 原件> <日乙 2022 原件> <out.json>"""
import collections
import json
import sys

cup = json.load(open(sys.argv[1], encoding="utf-8"))["response"]
j2 = json.load(open(sys.argv[2], encoding="utf-8"))["response"]


def row(f):
    fx, lg, t, g, sc = f["fixture"], f["league"], f["teams"], f["goals"], f["score"]
    return dict(fixture_id=fx["id"], kickoff_utc=fx["date"], competition=f"{lg['id']} {lg['name']} {lg['season']}", round=lg.get("round"), status=fx["status"]["short"],
                home=f"{t['home']['id']} {t['home']['name']}", away=f"{t['away']['id']} {t['away']['name']}", goals=[g["home"], g["away"]],
                extratime=[sc["extratime"]["home"], sc["extratime"]["away"]], penalty=[sc["penalty"]["home"], sc["penalty"]["away"]], venue=(fx.get("venue") or {}).get("name"))


def has(f, tid):
    return tid in (f["teams"]["home"]["id"], f["teams"]["away"]["id"])


cup299 = sorted((row(f) for f in cup if has(f, 299)), key=lambda r: r["kickoff_utc"])
cup15215 = sorted((row(f) for f in cup if has(f, 15215)), key=lambda r: r["kickoff_utc"])
j2_299 = sorted((row(f) for f in j2 if has(f, 299)), key=lambda r: r["kickoff_utc"])
j2ids = {t["id"] for f in j2 for t in (f["teams"]["home"], f["teams"]["away"])}
byday = collections.defaultdict(list)
for f in cup:
    byday[f["fixture"]["date"][:10]].append(f)
out = dict(cup_fixtures=len(cup), j2_fixtures=len(j2), j2_teams=len(j2ids), cup_299=cup299, cup_15215=cup15215,
           j2_299_near=[r for r in j2_299 if "2022-05-14" <= r["kickoff_utc"][:10] <= "2022-06-05"],
           cup_days={d: dict(fixtures=len(v), with_j2_team=sum(1 for f in v if j2ids & {f["teams"]["home"]["id"], f["teams"]["away"]["id"]}), rounds=sorted({f["league"]["round"] for f in v})) for d, v in sorted(byday.items()) if d <= "2022-06-30"})
json.dump(out, open(sys.argv[3], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("天皇杯 2022 原件", len(cup), "场；日乙 2022", len(j2), "场", len(j2ids), "队")
print("天皇杯里 299 的场：")
for r in cup299:
    print("  ", r["fixture_id"], r["kickoff_utc"][:16], r["round"], r["status"], r["home"], "-", r["away"], r["goals"], r["extratime"], r["penalty"], r["venue"])
print("天皇杯里 15215 的场：")
for r in cup15215:
    print("  ", r["fixture_id"], r["kickoff_utc"][:16], r["round"], r["status"], r["home"], "-", r["away"], r["goals"])
print("日乙 299 在 05-14 到 06-05：")
for r in out["j2_299_near"]:
    print("  ", r["fixture_id"], r["kickoff_utc"][:16], r["round"], r["status"], r["home"], "-", r["away"], r["goals"], r["venue"])
for d, v in out["cup_days"].items():
    print("天皇杯", d, v)
