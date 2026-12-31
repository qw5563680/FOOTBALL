"""cover3.py <存档 state 目录> <名字文件的文件夹>：2023 年以来踢完的比赛，按赛事数有多少有裁判名字。"""
import collections as C, csv, glob, json, sys
S, F = sys.argv[1:3]; name = {}
for f in glob.glob(F + "/apif_referees_*.csv"):
    for r in csv.DictReader(open(f, encoding="utf-8", newline="")): name[f"apif:{r['provider_match_id']}"] = r["referee"]
rows = {}; other = {}
for l in open(S + "/matches.jsonl", encoding="utf-8"):
    r = json.loads(l); rows[r[0]] = r; other.setdefault(r[0], set())
    if r[10]: other[r[0]].add(r[10]); other.setdefault(r[10], set()).add(r[0])
for l in open(S + "/match_rounds.jsonl", encoding="utf-8"):
    r = json.loads(l)
    if r[1] == "apif": other.setdefault(r[0], set()).add(r[2])
index = set()
for l in open(S + "/apif_fixture_index.jsonl", encoding="utf-8"):
    r = json.loads(l); other.setdefault(r[3], set()).add(f"apif:{r[0]}"); index.add(r[3])
done = {json.loads(l)[0] for l in open(S + "/results.jsonl", encoding="utf-8")}
tot = C.defaultdict(lambda: [0, 0, 0, 0]); 
for k in done:
    r = rows[k]
    if r[5] < "2023-01-01": continue
    ids = {k, *other.get(k, ())}; t = tot[r[2]]; t[0] += 1; t[1] += any(i in name for i in ids); t[2] += k in index; t[3] += any(i.startswith("apif:") for i in ids)
s = [sum(v[i] for v in tot.values()) for i in range(4)]; print("2023 起踢完", s[0], "行，有名字", s[1], "，在桥接索引里", s[2], "，有接口编号", s[3])
for k, v in sorted(tot.items(), key=lambda t: t[1][1] / t[1][0]):
    if v[0] >= 200: print(f"{k} {v[0]} {100 * v[1] / v[0]:.0f}%（索引 {v[2]}，有编号 {v[3]}）", end="；")
print()
