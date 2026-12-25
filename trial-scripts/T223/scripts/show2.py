import json, sys, collections
held = json.load(open(sys.argv[1], encoding="utf-8")); res = json.load(open(sys.argv[2], encoding="utf-8"))
for r in held:
    if r["fixture"] in ("1545629", "1630758", "1649553"):
        print(r["fixture"], r["endpoint"], r["league"], r["reason"][:50], "errors", r["errors"], "|", {k: v for k, v in (res.get(r["key"]) or {}).items() if k in ("ok", "rows", "rejected", "error")})
c = collections.Counter()
for k, v in res.items():
    if v.get("ok") and v["ep"] == "events":
        for x in v["rejected"]: c[x] += 1
print("事件里被挡的行（按原因）", dict(c))
print("原因字段的种类", collections.Counter(r["reason"][:40] for r in held).most_common(8))
