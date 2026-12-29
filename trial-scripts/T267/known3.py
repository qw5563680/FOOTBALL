"""竞彩比赛的「下一场」：当天的库看得见几个边，事后的库看得见几个边。
用法：PYTHONPATH=src python known.py <仓库> <后来的数据提交> <出口.json> <当天的数据提交>…（在带 src 的干净副本里跑，断网）"""
import collections, json, subprocess, sys
from pathlib import Path
import pandas as pd
from sqlalchemy.orm import Session
sys.path.insert(0, str(Path(__file__).parent))
from mini2 import build
from zucai.predict.base import utc
from zucai.predict.goal_pricing.history import _read_fixtures
from zucai.predict.goal_pricing.known_schedule import MotivationSchedule, read_schedule_rounds
from zucai.predict.goal_pricing.league_standings import read_league_zones
repo, later, out, *days = sys.argv[1:]
zones = read_league_zones()
def load(sha, labels=None):
    engine = build(repo, sha)
    with Session(engine) as session: fixtures, rounds = _read_fixtures(session), read_schedule_rounds(session)
    engine.dispose(); rounds = {**(labels or {}), **rounds}  # 老存档没有轮次表时，借后来的轮次名
    return fixtures, MotivationSchedule(fixtures, zones, rounds, full_profile=True), rounds
after, hindsight, labels = load(later)
seen = []
for sha in days:
    at = utc(subprocess.run(["git", "-C", repo, "show", "-s", "--format=%cI", sha], capture_output=True, text=True).stdout.strip())
    fixtures, schedule, rounds = load(sha, labels)
    last = at.normalize() + pd.Timedelta(days=13)  # 往后十二天的窗口：到第 13 天零点为止
    more = {k: r for k, r in after.items() if r["source"] == "fdorg" and at < r["kickoff_utc"] < last and k not in fixtures}
    wider = MotivationSchedule({**fixtures, **more}, zones, rounds, full_profile=True)
    rows = [r for r in fixtures.values() if r["source"] == "jc" and at < r["kickoff_utc"] <= at + pd.Timedelta(hours=48)]
    for r in rows:
        for side in ("home", "away"):
            seen.append(dict(sha=sha, at=str(at), match_id=r["match_id"], league=r["league"], side=side, day=schedule.next_match(r, side, at), wide=wider.next_match(r, side, at)))
    print(sha[:8], at, len(rows), "场", sum(x["day"] is not None for x in seen if x["sha"] == sha), "边知道；多取的场次", len(more), flush=True)
fixtures, schedule, lost = after, hindsight, 0
for x in seen:
    r = fixtures.get(x["match_id"])
    if r is None: lost += 1; x["later"] = "没有这一场"; continue
    x["later"] = schedule.next_match(r, x["side"], utc(x["at"]))
for x in seen:
    for k in ("day", "later", "wide"):
        if isinstance(x[k], dict): x[k] = {a: str(b) for a, b in x[k].items()}
json.dump(seen, open(out, "w"), ensure_ascii=False)
C = collections.defaultdict(lambda: [0, 0, 0, 0, 0])
for x in seen:
    if isinstance(x["later"], str): continue
    c = C[x["league"]]; c[0] += 1; c[1] += x["day"] is not None; c[2] += x["later"] is not None
    c[4] += x["wide"] is not None
    c[3] += x["day"] is not None and x["later"] is not None and x["day"]["match_id"] != x["later"]["match_id"] and x["day"]["kickoff_utc"] != x["later"]["kickoff_utc"]
print("后来的库里没有的边", lost); print("赛事 | 边 | 当天知道 | 事后知道 | 两边说的不是同一场 | 往后取十二天的话知道")
for k, v in sorted(C.items(), key=lambda kv: -kv[1][0]): print(k, *v, sep=" | ")
print("合计", *[sum(v[i] for v in C.values()) for i in range(5)], sep=" | ")
