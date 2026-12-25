import json, os, re, sys, zipfile
held = json.load(open(sys.argv[1], encoding="utf-8")); zdir = sys.argv[2]
for r in held:
    if r["fixture"] in ("1545629", "1630758") and r["endpoint"] == "events":
        m = re.match(r"release:[^/]+/([^#]+)#(.+)\?fixture=(\d+)/(\w+)$", r["raw"]); z, member, fid, ep = m.groups()
        with zipfile.ZipFile(os.path.join(zdir, z)) as f:
            name = member if member in f.namelist() else next(n for n in f.namelist() if n.endswith(member.split("/")[-1]))
            row = {str(x["fixture"]["id"]): x for x in json.load(f.open(name))["response"]}[fid]
        evs = row["events"]; print(fid, row["league"]["name"], row["teams"]["home"]["name"], "-", row["teams"]["away"]["name"], row["fixture"]["date"][:10], row["fixture"]["status"]["short"], "score", row["score"].get("penalty"), "事件", len(evs))
        for i, e in enumerate(evs):
            if not isinstance(e.get("type"), str) or not (e.get("type") or "").strip(): print("  第", i + 1, "条", json.dumps(e, ensure_ascii=False)[:330])
        print("  最后 3 条:", [(x["time"]["elapsed"], x["time"]["extra"], x.get("type"), x.get("detail"), x.get("comments")) for x in evs[-3:]])
        print("  点球大战的条数:", sum(1 for x in evs if x.get("comments") == "Penalty Shootout"), "没有球员编号的条数:", sum(1 for x in evs if not (x.get("player") or {}).get("id")))
