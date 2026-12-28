"""往期 49 处「比分和赛果对不上」：拿库里自己存的比分看哪边对。只读。用法：chk.py <all.jsonl> <feeds.db>"""
import json, re, sqlite3, sys, datetime as dt, collections
rows = {json.loads(l)["issue_no"]: json.loads(l) for l in open(sys.argv[1], encoding="utf-8")}
db = sqlite3.connect(f"file:{sys.argv[2]}?mode=ro&immutable=1", uri=True)
names = {i: [n] + json.loads(a or "[]") for i, n, a in db.execute("select id,name,aliases from teams")}
flat = lambda s: re.sub(r"\s", "", s or "")
want = lambda h, a: "3" if h > a else "1" if h == a else "0"
c = collections.Counter()
for k, r in rows.items():
    for m in r.get("matches") or []:
        x = re.fullmatch(r"\s*(\d+)\s*:\s*(\d+)\s*", str(m.get("score") or "")); res = str(m.get("result") or "")
        if not x or len(res) != 1 or res not in "310" or want(int(x[1]), int(x[2])) == res: continue
        d = dt.date.fromisoformat(m.get("date") or r["draw_date"]); lo, hi = (d - dt.timedelta(1)).isoformat(), (d + dt.timedelta(2)).isoformat()
        h, a = flat(m.get("home_short")), flat(m.get("away_short"))
        got = []
        for mid, lg, H, A, ko, hg, ag, src in db.execute("select m.match_id,m.league,m.home_team_id,m.away_team_id,m.kickoff_utc,r.home_goals,r.away_goals,m.source from matches m join results r using(match_id) where m.kickoff_utc>=? and m.kickoff_utc<?", (lo, hi)):
            f = lambda s, t: bool(s) and any(flat(n).startswith(s[:2]) for n in names[t] if not n.startswith("apif:"))
            if f(h, H) and f(a, A): got.append((mid, lg, hg, ag))
        side = "库里没有这一场" if not got else "赛果对" if all(want(g[2], g[3]) == res for g in got) else "比分对" if all((g[2], g[3]) == (int(x[1]), int(x[2])) for g in got) else "两边都不像"
        c[side] += 1; print(k, m["seq"], m.get("league"), m.get("date"), h, a, "比分", m["score"], "赛果", res, "→", side, got[:2])
print(c)
