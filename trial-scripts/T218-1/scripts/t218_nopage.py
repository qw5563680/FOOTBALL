# 没有整季原件页的接口比赛：按赛事、年份、有没有轮次那一行、轮次是哪天写的数
import json, sqlite3, sys
from collections import Counter
db, sj = sys.argv[1:3]
con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True); page = json.load(open(sj))
rows = [r for r in con.execute("select m.match_id,m.league,m.kickoff_utc,m.status,r.captured_utc from matches m left join match_rounds r on r.match_id=m.match_id and r.provider='apif' where m.source='apif'") if r[0] not in page]
print("共", len(rows), Counter(r[3] for r in rows))
by = Counter((r[1], r[2][:4], r[3], "有轮次" if r[4] else "没轮次") for r in rows)
[print(*k, n) for k, n in sorted(by.items())]
print("轮次写入最近 7 天内的", sum(1 for r in rows if r[4] and r[4] >= "2026-12-14"))
