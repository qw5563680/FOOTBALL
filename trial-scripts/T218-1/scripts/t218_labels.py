# 两份整季原件轮次写法不同、所以一直没存轮次的那些场：照「采到更晚的那份」补上，写进库的副本，再跑体检看什么会变
# t218_labels.py <arc> <库副本，会写> <清单输出>
import glob, json, sqlite3, sys
from collections import Counter, defaultdict
arc, db, out = sys.argv[1:4]
con = sqlite3.connect(db)
api = {r[0]: (r[1], r[2], r[3]) for r in con.execute("select match_id,league,kickoff_utc,status from matches where source='apif'")}
have = {r[0]: r[1] for r in con.execute("select match_id,round_label from match_rounds where provider='apif'")}
seen = defaultdict(list)
for f in glob.glob(arc + "/state/catalogue/*/backfill/api-football/*/fixtures_*.json"):
    if f.endswith(".meta.json"): continue
    m = json.load(open(f + ".meta.json", encoding="utf-8"))
    for r in json.load(open(f, encoding="utf-8"))["response"]:
        seen[f"apif:{r['fixture']['id']}"].append((m["fetched_at_utc"], " ".join(r["league"]["round"].split()), m["sha256"], r["league"]["season"]))
rows = []; how = Counter(); later = Counter()
for k, v in seen.items():
    v.sort()
    if len({x[1] for x in v}) > 1: later[(api[k][0] if k in api else "不在库", "库里有轮次" if k in have else "库里没有轮次", "库里就是最新写法" if have.get(k) == v[-1][1] else "")] += 1
    if k in api and k not in have:
        last = v[-1][1]; first = next(x for x in v if x[1] == last and all(y[1] == last for y in v if y[0] >= x[0]))
        rows.append((k, "apif", k, last, None, "own_row", first[0], first[2])); how[(api[k][0], v[0][1], "→", last)] += 1
links = con.execute("select count(*) from matches where counterpart_id in (%s)" % ",".join("?" * len(rows)), [r[0] for r in rows]).fetchone()[0] if rows else 0
con.executemany("insert into match_rounds (match_id,provider,provider_match_id,round_label,matchday,via,captured_utc,origin_sha256) values (?,?,?,?,?,?,?,?)", rows); con.commit()
json.dump(rows, open(out, "w"), ensure_ascii=False)
print("补上", len(rows), dict(how)); print("别的行指着它们", links); print("写法不同的全部", dict(later))
print("开球", min(api[r[0]][1] for r in rows), max(api[r[0]][1] for r in rows), Counter(api[r[0]][2] for r in rows))
