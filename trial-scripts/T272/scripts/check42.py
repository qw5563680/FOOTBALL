"""T272：42 个世界级赛事、106 页的清单，对着目录原件和主干的登记表再核一遍，出单子附一的表和清单文件草稿。只读。
用法：check42.py <仓库> <主干提交> <数据提交> <pick42.json> <输出清单.json>"""
import json, re, subprocess, sys
repo, main, data, pick, out = sys.argv[1:6]
def show(c, p): return subprocess.run(["git", "-C", repo, "show", f"{c}:{p}"], capture_output=True, check=True).stdout
latest = json.loads(show(data, "state/catalogue/latest.json"))["providers"]["apif"]
raw = json.loads(show(data, latest["path"].replace("apif.json", "apif-raw.json")))["response"]
cat = {r["league"]["id"]: r for r in raw}
text = show(main, "data/league_map.json").decode()
reg = set(int(x) for x in re.findall(r'"apif"\s*:\s*\{[^{}]*?"id"\s*:\s*(\d+)', text)) | set(int(x) for x in re.findall(r'"apif_id"\s*:\s*(\d+)', text))
P = json.load(open(pick)); rows = []
for kind in ("nat", "club"):
    for i, (name, years) in P[kind].items():
        i = int(i); r = cat[i]; assert r["league"]["name"] == name and r["country"]["name"] == "World", (i, name)
        have = {s["year"]: s for s in r["seasons"]}; assert all(y in have for y in years), (i, years)
        cov = [have[y]["coverage"] for y in years]
        rows.append(dict(id=i, name=name, kind="国家队" if kind == "nat" else "俱乐部", type=r["league"]["type"], seasons=years, registered=i in reg,
                         stats=sum(c["fixtures"]["statistics_fixtures"] for c in cov), events=sum(c["fixtures"]["events"] for c in cov), lineups=sum(c["fixtures"]["lineups"] for c in cov), injuries=sum(bool(c.get("injuries")) for c in cov)))
print("赛事", len(rows), "页", sum(len(r["seasons"]) for r in rows), "已登记的", [r["id"] for r in rows if r["registered"]], "登记表里认出的接口编号", len(reg))
print("目录原件", latest["path"], latest["raw_sha256"])
for r in sorted(rows, key=lambda r: (r["kind"], r["id"])):
    print(f"| {r['id']} | {r['name']} | {r['kind']} | {'、'.join(map(str, r['seasons']))} | {len(r['seasons'])} | {r['stats']} | {r['events']} | {r['lineups']} | {r['injuries']} |")
json.dump([dict(league_id=r["id"], name=r["name"], seasons=r["seasons"]) for r in sorted(rows, key=lambda r: r["id"])], open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
