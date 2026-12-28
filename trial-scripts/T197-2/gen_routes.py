"""试做：把两批 241 个赛事写进登记表和类别表（只为看哪些测试钉着旧数）。用法：python3 -I gen_routes.py <batch.json> <apif-raw.json> <仓库副本>"""
import json, sys, hashlib, pathlib
b = json.load(open(sys.argv[1], encoding="utf-8")); rawb = open(sys.argv[2], "rb").read(); raw = json.loads(rawb); root = pathlib.Path(sys.argv[3]); sha = hashlib.sha256(rawb).hexdigest()
OFFICIAL = {42: "英乙", 144: "比甲", 179: "苏超", 128: "阿甲", 265: "智利甲", 262: "墨超", 147: "比利时杯", 181: "苏足总杯", 185: "苏联赛杯", 130: "阿根廷杯", 267: "智利杯"}
at = {r["league"]["id"]: i for i, r in enumerate(raw["response"])}
p = root / "data/league_map.json"; m = json.loads(p.read_text(encoding="utf-8")); q = root / "data/identity_categories.json"; k = json.loads(q.read_text(encoding="utf-8"))
for r in b:
    code = str(r["code"]); assert code not in m["providers"]["apif"], code
    name = OFFICIAL.get(r["code"], f"{r['country']} {r['name']}")
    m["providers"]["apif"][code] = dict(status="verified", mode="import", groups=["B"], relevant=True, daily=False, backfill=True, config=dict(league=name, api_name=r["name"], api_country=r["country"], api_type=r["type"], seasons_available=[], catalogue_seasons=sorted(set(r["all_years"]))), evidence=[dict(kind="apif_raw_catalogue", path="state/catalogue/51867779286-1/apif-raw.json", sha256=sha, pointer=f"/response/{at[r['code']]}", claim="t")])
    k["competitions"][code] = dict(league=name, category="club/men/senior/first", status="approved", evidence=[dict(path="data/league_map.json", sha256="0" * 64, pointer=f"/providers/apif/{code}", claim="t")], review_url="https://github.com/qw5563680/FOOTBALL/pull/1", owner_approval=dict(by="qw5563680", utc="2026-12-28T00:00:00Z", basis="t"))
names = [e["config"]["league"] for e in m["providers"]["apif"].values() if e["mode"] == "import"]; assert len(names) == len(set(names)), [n for n in names if names.count(n) > 1]
p.write_text(json.dumps(m, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"); q.write_text(json.dumps(k, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"); print("写了", len(b), "个；登记表", p.stat().st_size, "字节")
