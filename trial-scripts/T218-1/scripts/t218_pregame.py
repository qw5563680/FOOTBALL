# 赛前首发那一路：还没踢的直连比赛，现在走不走得通、挡在哪；另把 12-17 凌晨两场英联赛杯放回开球前重走一遍
# t218_pregame.py <源码根> <arc>
import json, pathlib, sys
from collections import Counter
from datetime import UTC, datetime
root, arc = sys.argv[1:3]; sys.path.insert(0, root + "/src")
from zucai import pregame_schedule as P
from zucai.sources.apif_stats import instant
arc = pathlib.Path(arc); feed = json.loads((arc / "feed_manifest.json").read_text(encoding="utf-8"))
now = datetime(2026, 12, 21, 20, 24, tzinfo=UTC); games = P.read_games(arc, feed)
fx = P.FixtureRoutes(arc, feed, games, now); teams = P._teams(arc, feed)
c = Counter(); by = Counter()
for fixture, key in fx.direct.items():
    g = games[key]
    if g.status != "scheduled" or instant(g.kickoff_utc) <= now or fixture in fx.index: continue
    r = P.Route(fixture, g, set(), True); P._candidate(r, None, [g], teams, now, fx.selection, fx.cursor)
    k = "走得通" if r.candidate else f"{r.category}／{r.reason}"
    c[k] += 1
    if "赛季" in k: by[g.league] += 1
print(root.rsplit("/", 1)[-1], sum(c.values()), c.most_common(12)); print("  赛季挡的", by.most_common(20))
at = datetime(2026, 12, 16, 18, 45, tzinfo=UTC)
for k in ("jc:2043491", "jc:2043492", "apif:1647901", "apif:1647902"): games[k].status = "scheduled"
for r in P.linked_games(arc, feed, games, {"jc:2043491", "jc:2043492"}, at):
    print("  重走", r.fixture, r.peers, "走得通" if r.candidate else f"{r.category}／{r.reason}")
