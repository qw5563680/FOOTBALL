"""用法：asof.py <数据提交,…>：把公开仓库数据分支上那一次提交的球队、比赛、赛果拼成内存小库，让程序自己判一遍，写出认了谁。
只读公开仓库，不发体育接口请求。当时还没有「记在库外面的比分」那份清单，所以踢完的只看库里有没有比分。"""
import json, subprocess, sys, time
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from zucai.models import Base, Match
from zucai.predict.goal_pricing.new_teams import recognise
ORDER = dict(teams=("id", "name", "aliases"), matches=("match_id", "source", "league", "home_team_id", "away_team_id", "kickoff_utc", "jc_num", "status", "result_checked_utc", "result_provider", "counterpart_id"),
             results=("match_id", "home_goals", "away_goals", "ht_home_goals", "ht_away_goals", "available_utc", "available_source"))
def cell(v): return json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
for sha in sys.argv[1].split(","):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}); Base.metadata.create_all(engine)
    raw = engine.raw_connection().driver_connection; raw.execute("PRAGMA foreign_keys=OFF")
    for name, columns in ORDER.items():
        p = subprocess.Popen(["curl", "-sSfL", "--max-time", "90", f"https://raw.githubusercontent.com/qw5563680/FOOTBALL/{sha}/state/{name}.jsonl"], stdout=subprocess.PIPE, text=True, encoding="utf-8")
        rows = [[cell(v) for v in json.loads(line)] for line in p.stdout]; assert p.wait() == 0, (sha, name)
        n = len(rows[0]); raw.executemany(f"INSERT INTO {name} ({','.join(columns[:n])}) VALUES ({','.join('?' * n)})", rows); raw.commit()
    with Session(engine) as s:
        t = time.time(); found = recognise(s); used = round(time.time() - t, 2)
        names = dict(s.execute(select(Match.match_id, Match.kickoff_utc)).all())
        def games(team): return s.scalar(select(func.count()).select_from(Match).where((Match.home_team_id == team) | (Match.away_team_id == team), Match.status == "finished"))
        print(sha[:12], "判了", len(found), "支，", used, "秒")
        for x in found.values():
            if x.reason is None: print("  认了", x.name, x.league, x.provider, x.number, "踢完的老比赛", games(x.borrowed_id), "正式" if x.confirmed else "先认", [(w.match_id, w.provider_match_id, str(w.kickoff)[:16], w.score, w.provider_score) for w in x.witnesses])
        late = [x for x in found.values() if x.reason and any(k[1] >= "2026-12-03" for k in s.execute(select(Match.match_id, Match.kickoff_utc).where(Match.source == "jc", (Match.home_team_id == x.team_id) | (Match.away_team_id == x.team_id))).all())]
        for x in late: print("  没认", x.name, x.league, x.reason)
    engine.dispose()
