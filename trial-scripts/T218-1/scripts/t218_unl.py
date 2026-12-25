# 认不出赛季的 27 场欧国联：库里那一行、轮次表那一行是哪天哪份原件写的
import sqlite3, sys
con = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
q = """select m.match_id,m.league,substr(m.kickoff_utc,1,16),m.status,r.round_label,r.via,substr(r.captured_utc,1,16),substr(r.origin_sha256,1,8)
from matches m left join match_rounds r on r.match_id=m.match_id and r.provider='apif'
where m.source='apif' and m.league='欧国联' and ((m.kickoff_utc>='2027-03-25' and m.kickoff_utc<'2027-03-31') or m.match_id in ('apif:810183','apif:810185','apif:963192')) order by m.kickoff_utc"""
rows = con.execute(q).fetchall(); print(len(rows)); [print(*r) for r in rows[:6] + rows[-3:]]
print(con.execute("select min(kickoff_utc),max(kickoff_utc),count(*) from matches where source='apif' and league='欧国联' and kickoff_utc>='2026-08-01'").fetchone())
