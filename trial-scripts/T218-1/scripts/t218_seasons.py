# 从存着的整季原件页取每场接口比赛的赛季；量两种存法的大小
# t218_seasons.py <arc> <db> <out.json> <out.jsonl>
import glob, gzip, hashlib, json, sqlite3, sys, time
arc, db, out, jl = sys.argv[1:5]
t0 = time.time(); seen = {}; pages = 0; bad = 0
for p in sorted(glob.glob(f"{arc}/state/catalogue/*/backfill/api-football/*/fixtures_*.json")):
    if p.endswith(".meta.json"): continue
    raw = open(p, "rb").read(); sha = hashlib.sha256(raw).hexdigest(); pages += 1
    meta = json.load(open(p + ".meta.json", encoding="utf-8")); at = meta["fetched_at_utc"]
    assert meta["sha256"] == sha, p
    for g in json.loads(raw)["response"]:
        k = f"apif:{g['fixture']['id']}"; v = (g["league"]["id"], g["league"]["season"], at, sha)
        o = seen.get(k)
        if o and o[:2] != v[:2]: bad += 1
        if o is None or at < o[2]: seen[k] = v
con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
have = {r[0] for r in con.execute("select match_id from matches where source='apif'")}
rows = {k: v for k, v in seen.items() if k in have}
json.dump({k: v[:2] for k, v in rows.items()}, open(out, "w"))
with open(jl, "w", encoding="utf-8") as f:
    for k in sorted(rows): f.write(json.dumps([k, *rows[k]], ensure_ascii=False, separators=(",", ":")) + "\n")
b = open(jl, "rb").read()
print("页", pages, "页上比赛", len(seen), "两页赛季不一样的", bad, "库里接口比赛", len(have), "记得下的", len(rows), "记不下的", len(have - seen.keys()))
print("一场一行的文件", len(b), "字节，压缩后", len(gzip.compress(b, 6)), "用时", round(time.time() - t0, 1), "秒")
