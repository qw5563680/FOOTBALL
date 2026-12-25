# 轮次表加一列赛季、从存着的整季原件补一遍：补几行、多几行、文件多大
# t218_fill.py <db> <seasons.json 全部页上的> <out.jsonl>
import gzip, json, sqlite3, sys
from collections import Counter
db, pages, out = sys.argv[1:4]
page = {json.loads(l)[0]: json.loads(l) for l in open(pages, encoding="utf-8")}
con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
cols = [r[1] for r in con.execute("pragma table_info(match_rounds)")]
rows = [dict(zip(cols, r)) for r in con.execute("select * from match_rounds")]
api = {r[0] for r in con.execute("select match_id from matches where source='apif'")}
c = Counter(); own = set()
for r in rows:
    if r["provider"] != "apif": r["season"] = None; c["football-data.org 那一路"] += 1; continue
    p = page.get(r["provider_match_id"]); r["season"] = p[2] if p else None
    if r["match_id"] in api: own.add(r["match_id"])
    c[("接口那一行" if r["match_id"] in api else "竞彩、football-data 那一行", "补上" if p else "页上没有")] += 1
add = [k for k in page if k in api and k not in own]
for k in add: rows.append(dict(match_id=k, provider="apif", provider_match_id=k, round_label=None, matchday=None, via="own_row", captured_utc=page[k][3], origin_sha256=page[k][4], season=page[k][2]))
rows.sort(key=lambda r: (r["match_id"], r["provider"]))
b = "".join(json.dumps([r[k] for k in (*cols, "season")], ensure_ascii=False, separators=(",", ":")) + "\n" for r in rows).encode()
old = "".join(json.dumps([r[k] for k in cols], ensure_ascii=False, separators=(",", ":")) + "\n" for r in rows if r["round_label"] or r["matchday"] is not None).encode()
open(out, "wb").write(b)
print(dict(c), "只有赛季没有轮次、新加的行", len(add), "一共", len(rows), "字节", len(old), "→", len(b), "压缩后", len(gzip.compress(old, 6)), "→", len(gzip.compress(b, 6)))
