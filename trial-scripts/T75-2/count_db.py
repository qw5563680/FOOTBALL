"""有多少场要问半场：接口全场统计有数、90 分钟、2024 赛季起。按赛季、按赛事数。用法：count_db.py <库>"""
import sqlite3, sys, collections, re, time
t0 = time.time(); db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
q = """select s.provider_fixture_id, max(s.match_id), max(s.parser_version), max(s.period_basis), sum(s.value is not null), min(s.period_basis)
from match_stats s where s.provider='apif' and s.endpoint='statistics' group by s.provider_fixture_id"""
R = db.execute(q).fetchall(); print("问过、存了行的场", len(R), round(time.time() - t0), "秒")
idx = dict(db.execute("select provider_fixture_id, season from apif_fixture_index").fetchall())
ko = dict(db.execute("select match_id, kickoff_utc from matches")); lg = dict(db.execute("select match_id, league from matches"))
S = collections.Counter(); L = collections.Counter(); per = collections.Counter(); ver = collections.Counter(); size = 0
for fid, m, v, p, n, p2 in R:
    mm = re.search(r"\+t139-direct:(\d{4})$", v or ""); ver[re.sub(r"\d{3,}", "#", v or "")[:60]] += 1
    season = idx.get(fid) or (int(mm.group(1)) if mm else None)
    per[(p, p2)] += 1
    if not n: S[("空的", season)] += 1; continue
    S[("有数", season)] += 1
    if (season or 0) >= 2024 and p == "90": L[lg.get(m)] += 1
print(ver.most_common(6)); print(per)
for k, v in sorted(S.items(), key=str): print(k, v)
print("2024 起、90 分钟、有数", sum(L.values()), L.most_common(60))
print(db.execute("select count(*) from match_stats").fetchone(), round(time.time() - t0), "秒")
