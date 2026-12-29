"""换人缺编号的那几条：名字在不在、能不能在首发页里认出人来。只读。用法：miss_names.py <库>"""
import sqlite3, sys, json, collections
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
q = "select match_id, side, elapsed, player_id, assist_id, raw_value, value, captured_utc from match_events where event_type='subst' and (player_id is null or assist_id is null)"
rows = db.execute(q).fetchall(); print("条数", len(rows))
for r in rows[:4]: print(r[:5], str(r[5])[:260], "|", str(r[6])[:200])
c = collections.Counter()
for m, side, el, p, a, raw, val, cap in rows:
    try: v = json.loads(raw) if isinstance(raw, str) else raw
    except Exception: v = None
    pn = (v or {}).get("player", {}).get("name") if isinstance(v, dict) else None
    an = (v or {}).get("assist", {}).get("name") if isinstance(v, dict) else None
    c[("缺下场" if p is None else "", "缺上场" if a is None else "", "有下场名" if pn else "无下场名", "有上场名" if an else "无上场名")] += 1
for k, n in c.most_common(): print(n, k)
