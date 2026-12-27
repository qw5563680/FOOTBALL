# 只读：在技术附件里找这 49 场接口比赛的原件，取两队英文名、状态、比分、场地、裁判。用法：names.py <附件目录> <list.json> <输出 json>
import json, os, sys, zipfile
zdir = sys.argv[1]; want = {int(r["match_id"].split(":")[1]) for r in json.load(open(sys.argv[2], encoding="utf-8")) if r["match_id"].startswith("apif:")}
got = {}
for z in sorted(os.listdir(zdir)):
    if not z.endswith(".zip") or len(got) == len(want): continue
    with zipfile.ZipFile(os.path.join(zdir, z)) as f:
        for name in f.namelist():
            if "stats-fixture-batch" not in name or not name.endswith(".json") or name.endswith(".meta.json"): continue
            try: data = json.load(f.open(name))
            except Exception: continue
            for r in data.get("response") or []:
                fid = r["fixture"]["id"]
                if fid in want and fid not in got:
                    fx = r["fixture"]
                    got[fid] = dict(home=r["teams"]["home"]["name"], away=r["teams"]["away"]["name"], status=fx["status"], goals=r.get("goals"), score=r.get("score"),
                                    league=r["league"].get("name"), round=r["league"].get("round"), season=r["league"].get("season"), venue=(fx.get("venue") or {}).get("name"), referee=fx.get("referee"),
                                    n_events=len(r.get("events") or []), n_lineups=len(r.get("lineups") or []), n_stats=len(r.get("statistics") or []), n_players=len(r.get("players") or []), src=z + "/" + name)
json.dump(got, open(sys.argv[3], "w", encoding="utf-8"), ensure_ascii=False)
print("要找", len(want), "找到", len(got)); print("ok")
