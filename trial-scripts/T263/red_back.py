import sqlite3, sys
from collections import Counter, defaultdict
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
cols = [r[1] for r in db.execute("PRAGMA table_info(match_events)")]; print(cols)
take = defaultdict(list)
for mid, side, el, ex, pid, raw in db.execute("SELECT match_id, side, elapsed, extra, player_id, raw_value FROM match_events WHERE event_type='Var' AND lower(detail)='red card cancelled'"): take[mid].append((side, el, ex, pid))
c = Counter(); ex = []
for mid, rows in take.items():
    reds = [(s, e, x, p) for s, e, x, p in db.execute("SELECT side, elapsed, extra, player_id FROM match_events WHERE match_id=? AND event_type='Card' AND lower(detail) IN ('red card','second yellow card','yellow red card')", (mid,))]
    subs = [(s, e, p) for s, e, p in db.execute("SELECT side, elapsed, player_id FROM match_events WHERE match_id=? AND event_type='subst'", (mid,))]
    for side, el, x, pid in rows:
        c["改回来"] += 1
        c["没编号"] += pid is None
        same = [r for r in reds if r[0] == side and r[3] == pid and pid is not None]
        if same: c["同一个人红牌还留着"] += 1; ex.append((mid, side, el, pid, same))
        near = [r for r in reds if r[0] == side and r[1] is not None and el is not None and abs(r[1]-el) <= 6]
        if near and not same: c["同队六分钟内有别人的红牌"] += 1
        if pid is not None and any(s == side and p == pid and (e or 0) >= (el or 0) for s, e, p in subs): c["这个人后来被换下"] += 1
print(dict(c)); 
for e in ex[:12]: print(e)
