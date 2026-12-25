import sys, json, zipfile, hashlib
z = zipfile.ZipFile(sys.argv[1]); want = int(sys.argv[2])
for n in z.namelist():
    if not n.endswith(".json"): continue
    raw = z.read(n)
    if str(want).encode() not in raw: continue
    try: d = json.loads(raw)
    except ValueError: continue
    for it in (d.get("response") or []) if isinstance(d, dict) else []:
        fx = it.get("fixture") or {}
        if fx.get("id") == want:
            lg = it.get("league") or {}
            print(n[-70:], "|", lg.get("name"), "|", lg.get("round"), "|", (fx.get("status") or {}).get("short"), "|", fx.get("date"), "| sha256", hashlib.sha256(raw).hexdigest())
