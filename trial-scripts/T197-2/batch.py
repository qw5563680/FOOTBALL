"""两批 241 个赛事：接口目录里的名字、国家、2023 年起的季和起止。用法：python3 -I batch.py <单子.md> <apif-raw.json> <出 json>"""
import re, sys, json
t = open(sys.argv[1], encoding="utf-8").read(); raw = json.load(open(sys.argv[2], encoding="utf-8")); out = sys.argv[3]
sec = t[t.index("### 八、两批的编号清单"):t.index("### 九、怎么数的")]
def codes(label):
    line = next(l for l in sec.split("\n") if l.startswith(f"- {label}："))
    body = line.split("：", 1)[1]
    return [int(x) for x in (re.findall(r"（(\d+)）", body) if "（" in body else re.findall(r"\d+", body))]
want = [(b, k, c) for b, k in ((1, "联赛"), (1, "杯赛"), (2, "联赛"), (2, "杯赛")) for c in codes(f"第{'一' if b == 1 else '二'}批{k}")]
cat = {r["league"]["id"]: r for r in raw["response"]}
rows = []
for b, k, c in want:
    r = cat[c]; S = [s for s in r["seasons"] if s["year"] >= 2023]
    rows.append(dict(batch=b, kind=k, code=c, name=r["league"]["name"], type=r["league"]["type"], country=r["country"]["name"], seasons=[dict(year=s["year"], start=s["start"], end=s["end"], current=s["current"], stats=s["coverage"]["fixtures"]["statistics_fixtures"], events=s["coverage"]["fixtures"]["events"], lineups=s["coverage"]["fixtures"]["lineups"], players=s["coverage"]["fixtures"]["statistics_players"], injuries=s["coverage"]["injuries"]) for s in S], all_years=[s["year"] for s in r["seasons"]]))
json.dump(rows, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
import collections
print(len(rows), collections.Counter((r["batch"], r["kind"]) for r in rows), collections.Counter((r["kind"], r["type"]) for r in rows))
print("季数", sum(len(r["seasons"]) for r in rows), "；有伤停的本季", sum(any(s["injuries"] and s["current"] for s in r["seasons"]) for r in rows))
print("同名", [k for k, n in collections.Counter(r["name"] for r in rows).items() if n > 1][:60])
