"""把各批原件目录（backfill.json）里的「赛事编号／赛季 → 原件文件」列成一张表，只留要的赛事。只读。
用法：scopes.py <目录文件夹> <out.json> <赛事编号…>"""
import glob
import json
import os
import sys

d, outp, codes = sys.argv[1], sys.argv[2], set(sys.argv[3:])
out = []
for p in sorted(glob.glob(os.path.join(d, "bf_*.json"))):
    run = os.path.basename(p)[3:-5] + "-1"
    for s in json.load(open(p, encoding="utf-8")).get("scopes", []):
        raw = s.get("raw") or {}
        if str(s.get("code")) in codes and raw.get("path"):
            out.append(dict(run=run, code=str(s["code"]), season=s.get("season"), league=s.get("league"), path="state/catalogue/" + run + "/backfill/" + raw["path"], sha256=raw.get("sha256"), fetched=raw.get("fetched_at_utc"), url=raw.get("url", "").split("?", 1)[-1], parsed=s.get("parsed_matches"), status=s.get("status")))
json.dump(out, open(outp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("条数", len(out))
for c in sorted(codes):
    print(c, sorted({(x["season"], x["run"][:11]) for x in out if x["code"] == c}))
