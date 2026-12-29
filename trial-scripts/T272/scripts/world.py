"""第 27 件重数：接口目录里 World 类的赛事，哪些登记了、哪些没有；现在还在踢的、场次多少看目录的赛季。用法：world.py <仓库> <主干> <目录 json> <出口.json>"""
import json, subprocess, sys
repo, main, cat, out = sys.argv[1:5]
def show(p): return json.loads(subprocess.run(["git", "-C", repo, "show", f"{main}:{p}"], capture_output=True, check=True).stdout)
m = show("data/league_map.json"); have = {}
for c in m["competitions"]:
    for x in c.get("mappings", []):
        if x.get("provider") == "apif" and x.get("code"): have[int(x["code"])] = (c.get("name") or c.get("canonical") or c.get("league"), c.get("status"), x.get("status"), x.get("mode"))
raw = json.load(open(cat)); rows = raw["response"] if isinstance(raw, dict) else raw
W = [r for r in rows if r["country"]["name"] == "World"]
print("目录", len(rows), "World", len(W), "登记了", sum(r["league"]["id"] in have for r in W))
left = []
for r in W:
    s = r["seasons"]; last = max(s, key=lambda x: x["year"]); left.append(dict(id=r["league"]["id"], name=r["league"]["name"], type=r["league"]["type"], seasons=[x["year"] for x in s], last=last["year"], start=last["start"], end=last["end"], current=last["current"], have=have.get(r["league"]["id"]), stats=last["coverage"]["fixtures"]["statistics_fixtures"], odds=last["coverage"].get("odds")))
json.dump(left, open(out, "w"), ensure_ascii=False, indent=0)
print(json.dumps(m["competitions"][0], ensure_ascii=False)[:700])
for x in sorted(left, key=lambda x: (x["have"] is None, x["id"])): print(x["id"], x["name"], x["last"], x["start"], x["end"], "登记 " + str(x["have"]) if x["have"] else "")
