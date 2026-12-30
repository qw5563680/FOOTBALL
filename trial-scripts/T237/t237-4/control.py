"""用法：control.py <库>：把早就认得的竞彩球队假装认不得，一场一场、再按队，看会不会认错。只读。"""
import sqlite3, sys, time
from collections import Counter, defaultdict
from types import SimpleNamespace
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from zucai.models import Match, Result, Team
from zucai.predict.goal_pricing import new_teams as nt
uri = f"file:{sys.argv[1]}?mode=ro&immutable=1"
engine = create_engine("sqlite+pysqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
with Session(engine) as s:
    names, numbers, owners = {}, {}, defaultdict(set)
    for t, n, labels in s.execute(select(Team.id, Team.name, Team.aliases)):
        names[t] = n; numbers[t] = {m.groups() for x in (n, *(labels or ())) if (m := nt._NUMBER.fullmatch(x))}
        for k in numbers[t]: owners[k].add(t)
    fields = "match_id source league home_team_id away_team_id kickoff_utc counterpart_id".split()
    q = select(*(getattr(Match, f) for f in fields), Match.status, Result.home_goals, Result.away_goals).outerjoin(Result, Result.match_id == Match.match_id)
    jc = list(s.execute(q.where(Match.source == "jc")))
    # 一次读进来，免得每场都查一遍库
    at = defaultdict(list); by_team = defaultdict(list)
    for r in s.execute(q.where(Match.source.in_(nt.PROVIDERS))):
        at[r.kickoff_utc].append(r)
    for r in s.execute(q):
        by_team[r.home_team_id].append(r); by_team[r.away_team_id].append(r)
    class Fake:
        """只回答 _judge、_clash 会问的两句。"""
        def execute(self, query):
            text = query.compile(compile_kwargs={"literal_binds": True}).string
            import re
            if "matches.source IN" in text:
                return at[re.search(r"kickoff_utc = '([^']+)'", text)[1]]
            return by_team[int(re.search(r"home_team_id = (\d+)", text)[1])]
    fake = Fake(); tally, wrong, whole = Counter(), [], Counter(); t0 = time.time()
    games = defaultdict(list)
    for r in jc:
        for side in ("home", "away"):
            team = getattr(r, side + "_team_id")
            if not numbers[team]: tally["本来就认不得"] += 1; continue
            games[team].append(r)
    def ask(team, rows):
        hidden = dict(numbers); hidden[-1] = set(); names2 = dict(names); names2[-1] = names[team]
        moved = [SimpleNamespace(**dict(r._mapping, **{f"{s}_team_id": -1 for s in ("home", "away") if getattr(r, s + "_team_id") == team})) for r in rows]
        return nt._judge(fake, q, -1, moved, names2, hidden, owners, {}, nt.load_exclusions())
    for team, rows in games.items():
        for r in rows:
            x = ask(team, [r]); ok = x.borrowed_id == team
            tally["认对" if x.reason is None and ok else "认错" if x.reason is None else x.reason] += 1
            if x.reason is None and not ok or x.reason in (nt.SCORE, nt.CLASHED, nt.SEVERAL, nt.SHARED, nt.ITSELF): wrong.append((x.reason, r.match_id, r.league, names[team], x.number, names.get(x.borrowed_id), str(r.kickoff_utc)[:16], [(w[1], w[4]) for w in x.witnesses]))
        x = ask(team, rows); whole["认对" if x.reason is None and x.borrowed_id == team else "认错" if x.reason is None else x.reason] += 1
    print("一场一场", dict(tally)); print("按队", dict(whole), round(time.time() - t0, 1), "秒")
    for w in wrong[:60]: print("  ", w)
