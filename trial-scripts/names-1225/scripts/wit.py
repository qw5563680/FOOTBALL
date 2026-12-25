"""洲际杯 2026 赛季页原件里，三场见证各是什么；同一开球时刻、同一比分在这一份原件里是不是只有一场。只读。
用法：wit.py <原件 json> <接口比赛号…>"""
import collections
import hashlib
import json
import sys

raw = open(sys.argv[1], "rb").read()
doc = json.loads(raw)
rows = doc.get("response", [])
print("原件 SHA256", hashlib.sha256(raw).hexdigest(), "字节", len(raw), "场数", len(rows), "参数", doc.get("parameters"))
key = collections.Counter((r["fixture"]["date"], r["score"]["fulltime"]["home"], r["score"]["fulltime"]["away"]) for r in rows)
for r in rows:
    fid = str(r["fixture"]["id"])
    mark = "★" if fid in sys.argv[2:] else " "
    k = (r["fixture"]["date"], r["score"]["fulltime"]["home"], r["score"]["fulltime"]["away"])
    print(mark, fid, r["fixture"]["date"], r["fixture"]["status"]["short"], r["league"].get("round"),
          r["teams"]["home"]["id"], r["teams"]["home"]["name"], "-", r["teams"]["away"]["id"], r["teams"]["away"]["name"],
          "全场", r["score"]["fulltime"], "半场", r["score"]["halftime"], "加时", r["score"]["extratime"], "点球", r["score"]["penalty"],
          "同时刻同比分的场数", key[k])
