"""全场统计存着几版、口径各是什么：每一版都要 90 才算（#585 现在），和只看最后一次采到的那一份，差多少场。只读。用法：chk_basis.py <库>"""
import collections, sqlite3, sys, time
t = time.time(); db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
seen = collections.defaultdict(dict); value = collections.Counter()
for f, c, b, n in db.execute("select provider_fixture_id, captured_utc, period_basis, sum(value is not null) from match_stats where provider='apif' and endpoint='statistics' group by 1,2,3"):
    seen[f].setdefault(c, set()).add(b); value[f, c] += n
allv = {f for f, v in seen.items() if set().union(*v.values()) == {"90"} and sum(value[f, c] for c in v)}
last = {f for f, v in seen.items() if v[max(v)] == {"90"} and value[f, max(v)]}
print("有全场统计的", len(seen), "｜每一版都是 90", len(allv), "｜最后一版是 90", len(last), "｜差", len(last - allv), "｜反过来", len(allv - last), "｜", round(time.time() - t), "秒")
league = dict(db.execute("select provider_fixture_id, league || ' ' || season from apif_fixture_index"))
C = collections.Counter(league.get(f, "没登记") for f in last - allv); print(C.most_common(14)); K = collections.Counter()
for f in last - allv: K[tuple(sorted((c[:10], "/".join(sorted(b))) for c, b in seen[f].items()))] += 1
print(K.most_common(4))
