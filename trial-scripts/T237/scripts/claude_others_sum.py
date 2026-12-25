"""数别的几张清单：接口没对上的队、杯赛提案、竞彩／football-data 没对上的名字、十四场没对上的。只读。"""
import csv, sys, collections, pathlib
d = pathlib.Path(sys.argv[1])
def rd(n):
    return list(csv.DictReader((d / n).open(encoding="utf-8-sig", newline="")))
u = rd("apif_unmatched_teams.csv")
ids = {r["team_id"] for r in u}
by = collections.Counter(r["league"] for r in u)
print(f"接口没对上的队（累计登记）：{len(u)} 行（赛事×队号），队号去重 {len(ids)}，赛事 {len(by)} 个；最早 {min(r['first_seen_utc'] for r in u)[:10]} 最晚 {max(r['first_seen_utc'] for r in u)[:10]}")
print("  前 25 个赛事：" + "；".join(f"{l} {n}" for l, n in by.most_common(25)))
c = rd("apif_cup_aliases.csv")
st = collections.Counter((r["status"], r["reason"][:24]) for r in c)
print(f"杯赛提案 apif_cup_aliases：{len(c)} 行")
for k, n in st.most_common(8): print("  ", k, n)
byl = collections.Counter(r["league"] for r in c if r["status"] == "proposed")
print("  proposed 按赛事：" + "；".join(f"{l} {n}" for l, n in byl.most_common(30)))
for n, key in (("jc_unmatched_teams.csv", "raw_name"), ("fd_unmatched_teams.csv", "raw_name"), ("fdorg_unmatched_teams.csv", "english_name")):
    r = rd(n); ts = [x.get("created_utc") or x.get("first_seen_utc") for x in r]
    print(f"{n}：{len(r)} 行，名字去重 {len({x[key] for x in r})}，最早 {min(ts)[:10]} 最晚 {max(ts)[:10]}；近 7 天（12-19 起）{sum(t >= '2026-12-19' for t in ts)} 行")
s = rd("sfc_unmatched.csv")
print(f"sfc_unmatched：{len(s)} 行，期数 {len({x['issue_no'] for x in s})}；原因 " + str(collections.Counter(x["reason"] for x in s).most_common(6)))
h = rd("apif_held_unbound.csv")
print(f"apif_held_unbound：{len(h)} 行；按赛事 " + "；".join(f"{l} {n}" for l, n in collections.Counter(x["league"] for x in h).most_common(12)))
