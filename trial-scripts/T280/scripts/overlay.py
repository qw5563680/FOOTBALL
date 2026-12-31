"""在只读的库上面盖一层临时表：多出来的比赛只在内存里，库一个字不写。"""
import json, re, sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from zucai.national_team_scope import senior_competitions
from zucai.predict.goal_pricing.history import HistoryCorpus

NUM = re.compile(r"(?:t209:)?apif:(?:[^:]+:)?team:(\d+)$")
NAMES = {24: "东南亚锦标赛", 35: "亚洲杯预选赛", 860: "阿拉伯杯", 25: "海湾杯", 1008: "中亚杯", 1247: "国际足联东盟杯", 1038: "泰王杯"}
STAMP = "%Y-%m-%dT%H:%M:%S.000000Z"


def extras(database, games, wanted):
    """→ 要加的比赛行、赛果行、球队行；已经在库里的（同两支队、48 小时以内）不加。"""
    c = sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    teams = c.execute("select id,name,aliases from teams").fetchall()
    national = set(senior_competitions().values()) | {"国际赛"}
    used, pairs = Counter(), defaultdict(list)
    for league, home, away, kickoff in c.execute("select league,home_team_id,away_team_id,kickoff_utc from matches"):
        if league in national:
            used[home] += 1; used[away] += 1
            pairs[frozenset((home, away))].append(datetime.fromisoformat(kickoff.replace("Z", "+00:00")))
    owners = defaultdict(set)
    for i, name, aliases in teams:
        for label in [name, *json.loads(aliases or "[]")]:
            m = NUM.match(label)
            if m: owners[int(m[1])].add(i)
    own = {n: max(ids, key=lambda i: (used[i], -i)) for n, ids in owners.items()}
    top = max(i for i, *_ in teams); new = {}
    rows, results, skipped = [], [], 0
    for fixture, league, season, kickoff, status, home, hname, away, aname, hg, ag, round_ in games:
        if league not in wanted or status not in ("FT", "AET", "PEN") or hg is None: continue
        ids = []
        for n in (home, away):
            if n not in own:
                top += 1; own[n] = top; new[n] = top
            ids.append(own[n])
        at = datetime.fromisoformat(kickoff).astimezone(timezone.utc)
        if any(abs(k - at) < timedelta(hours=48) for k in pairs[frozenset(ids)]): skipped += 1; continue
        rows.append((f"apif:{fixture}", "apif", NAMES.get(league, f"世界赛事{league}"), *ids, at.strftime(STAMP), None, "finished", None, "apif", None))
        results.append((f"apif:{fixture}", hg, ag, None, None, (at + timedelta(hours=3)).strftime(STAMP), "assumed"))
    c.close()
    return rows, results, [(i, f"apif:team:{n}", "[]") for n, i in new.items()], skipped, own


def corpus(database, rows=(), results=(), teams=()):
    path = Path(database).resolve(strict=True)
    def connect():
        c = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
        c.execute("pragma temp_store=memory")
        for table, more in (("matches", rows), ("results", results), ("teams", teams)):
            if not more: continue
            c.execute(f"create temp table {table} as select * from main.{table}")
            c.executemany(f"insert into temp.{table} values ({','.join('?' * len(more[0]))})", more)
        if rows:
            c.execute("create index temp.i_m on matches(match_id)"); c.execute("create index temp.i_r on results(match_id)")
        c.commit(); return c
    engine = create_engine("sqlite+pysqlite://", creator=connect)
    with Session(engine) as session:
        return HistoryCorpus(session, with_absences=False, absence_root=path.parent)
