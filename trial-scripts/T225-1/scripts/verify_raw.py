"""T225-0 验收第 2 条：从附件库取回的原件逐份对 SHA256，和报告逐行对。只读，不解包到盘上。
用法 verify_raw.py <standings_probe.json> <原件 zip>"""
import hashlib, json, sys, zipfile
from collections import Counter
d = json.load(open(sys.argv[1], encoding="utf-8")); z = zipfile.ZipFile(sys.argv[2])
names = set(z.namelist()); print("zip 里文件", len(names), "报告里季", len(d["seasons"]))
c = Counter(); bad = []
used = set()
for s in d["seasons"]:
    m = s["member"]
    if m not in names: c["zip 里没有"] += 1; bad.append((s["league"], s["season"], "没有")); continue
    used.add(m); raw = z.read(m)
    if hashlib.sha256(raw).hexdigest() != s["raw_sha256"]: c["SHA 不同"] += 1; bad.append((s["league"], s["season"], "SHA")); continue
    c["SHA 相同"] += 1
    j = json.loads(raw); resp = j.get("response") or []
    if j.get("errors") not in ([], {}, None): c["原件带 errors"] += 1
    if len(resp) != 1: c["response 不是一条"] += 1; bad.append((s["league"], s["season"], "response", len(resp))); continue
    lg = resp[0]["league"]
    if (lg["id"], lg["season"], lg["country"], lg["name"]) != (s["returned_id"], s["returned_year"], s["country"], s["name"]) or lg["id"] != s["league_id"] or lg["season"] != s["year"]:
        c["赛事或年份不同"] += 1; bad.append((s["league"], s["season"], lg["id"], lg["season"], lg["country"], lg["name"]))
    tabs = lg["standings"]
    if len(tabs) != len(s["tables"]) or len(tabs) != s["table_count"]: c["表数不同"] += 1; bad.append((s["league"], s["season"], "表数")); continue
    same = True
    for a, b in zip(tabs, s["tables"]):
        if len(a) != len(b["teams"]) or len(a) != b["team_count"]: same = False; break
        if {r.get("group") for r in a} != {b["group"]}: same = False; break
        for r, t in zip(a, b["teams"]):
            al = r["all"]
            x = (r["team"]["id"], r["team"]["name"], r["rank"], al["played"], al["win"], al["draw"], al["lose"], al["goals"]["for"], al["goals"]["against"], r["points"], r.get("description"), r.get("status"), r.get("update"))
            y = (t["team_id"], t["name"], t["rank"], t["played"], t["win"], t["draw"], t["lose"], t["goals_for"], t["goals_against"], t["points"], t["description"], t["status"], t["update"])
            if x != y: same = False; bad.append((s["league"], s["season"], x[:3], y[:3])); break
        if not same: break
    c["逐行相同" if same else "逐行不同"] += 1
print(dict(c)); print("zip 里没用到的文件", len(names - used), sorted(names - used)[:5]); print("有问题的", bad[:10])
print("asset 键", sorted(d["seasons"][0]["asset"].keys()), Counter(s["asset"].get("name") for s in d["seasons"]))
print("member 目录", Counter(s["member"].rsplit("/", 1)[0] for s in d["seasons"]))
