# 体检用的库里：伤停按「目录给伤停」读的三项赛事（欧冠、欧罗巴、俄超），表到头以后的比赛有没有索引行可以兜底
# 用法：window_end.py <db>
import sqlite3, sys
from collections import Counter
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
idx = {r[0]: r[1:] for r in db.execute("select match_id, provider_fixture_id, provider_league_id, season, kickoff_utc from apif_fixture_index")}
print("索引行，按赛事赛季", Counter((v[1], v[2]) for v in idx.values() if v[2] >= 2026))
for lg in ("欧冠", "欧罗巴", "俄超"):
    rows = db.execute("select match_id, source, status, kickoff_utc from matches where league=? and kickoff_utc>'2026-07-01'", (lg,)).fetchall()
    c = Counter((r[1], r[2], r[0] in idx) for r in rows)
    print(lg, c)
