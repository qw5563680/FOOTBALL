import sqlite3, sys
from collections import Counter, defaultdict
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro&immutable=1", uri=True)
by = defaultdict(Counter); lg = Counter(); both = 0; page = defaultdict(set)
for league, kick, mid, side, d, el in db.execute("""SELECT m.league, m.kickoff_utc, m.match_id, e.side, e.detail, e.elapsed FROM match_events e JOIN matches m ON m.match_id=e.match_id
  WHERE e.event_type='Var' AND (e.detail LIKE 'Goal cancelled%' OR e.detail LIKE 'Goal Disallowed%')"""):
    w = "cancelled" if d.lower().startswith("goal cancelled") else "disallowed"
    by[kick[:7]][w] += 1; page[mid, side].add((w, el))
    if w == "disallowed": lg[league] += 1
for k in sorted(by)[-26:]: print(k, dict(by[k]))
print("只有 disallowed 的赛事", lg.most_common(12))
n = sum(1 for v in page.values() if len({w for w, _ in v}) == 2); print("同一队同一场两种字都有", n, "其中同一分钟", sum(1 for v in page.values() if any(("disallowed", el) in v for w, el in v if w == "cancelled")))
