"""从数据分支的一次提交拼一个内存小库（没有技术数据），照现在的程序读历史，数附加赛认出几场。只读，断网。
用法：mini_marks.py <仓库> <数据提交> <截点> <出口.json>"""
import collections, json, subprocess, sys, time
import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from zucai.models import Base
from zucai.predict.goal_pricing.history import HistoryCorpus
repo, sha, cutoff, out = sys.argv[1], sys.argv[2], pd.Timestamp(sys.argv[3]), sys.argv[4]
def lines(name):
    p = subprocess.Popen(["git", "-C", repo, "cat-file", "blob", f"{sha}:state/{name}.jsonl"], stdout=subprocess.PIPE, text=True, encoding="utf-8")
    for line in p.stdout: yield json.loads(line)
    assert p.wait() == 0, name
def cell(v): return json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
t = time.time(); engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}); Base.metadata.create_all(engine)
raw = engine.raw_connection()
tables = Base.metadata.tables
order = dict(teams=("id", "name", "aliases"), matches=("match_id", "source", "league", "home_team_id", "away_team_id", "kickoff_utc", "jc_num", "status", "result_checked_utc", "result_provider", "counterpart_id"),
             results=("match_id", "home_goals", "away_goals", "ht_home_goals", "ht_away_goals", "available_utc", "available_source"))
for name in ("teams", "matches", "results", "match_rounds", "apif_fixture_index", "result_source_links", "result_source_identities", "match_kickoff_moves", "fd_stats_links"):
    columns = order.get(name) or tuple(c.name for c in tables[name].columns)
    rows = (r for r in lines(name)); n = 0
    if name == "fd_stats_links":
        rows = (r for r in rows if isinstance(r, list))  # 前几行是队名对照的底稿，配对用不着
    batch = []
    sql = f"INSERT INTO {name} ({','.join(columns)}) VALUES ({','.join('?' * len(columns))})"
    raw.driver_connection.execute("PRAGMA foreign_keys=OFF")
    for r in rows:
        assert len(r) == len(columns), (name, len(r), len(columns)); batch.append([cell(v) for v in r]); n += 1
        if len(batch) == 5000: raw.driver_connection.executemany(sql, batch); batch = []
    raw.driver_connection.executemany(sql, batch); raw.driver_connection.commit(); print(name, n, flush=True)
print("小库", round(time.time() - t), "秒", flush=True)
with Session(engine) as session:
    t = time.time(); corpus = HistoryCorpus(session); print("读历史", round(time.time() - t), "秒", "带附加赛标签的编号", len(corpus._playoffs.late_rounds), "手写", len(corpus._playoffs.listed), flush=True)
    rows = corpus._published_results(cutoff)[0]
marked = [r for r in rows if r.get("promotion_playoff")]
print("训练", len(rows), "认出", len(marked), dict(collections.Counter(r["league"] for r in marked).most_common()))
print("照年份", dict(sorted(collections.Counter(r["kickoff_utc"].year for r in marked).items())))
json.dump([dict(match_id=r["match_id"], members=sorted(r["member_ids"]), league=r["league"], home=r["home"], away=r["away"], day=str(r["kickoff_utc"])[:16]) for r in marked], open(out, "w", encoding="utf-8"), ensure_ascii=False)
if len(sys.argv) > 5:  # 再查几个编号在不在训练里、有没有标签
    at = {k: r for r in rows for k in r["member_ids"]}
    for key in sys.argv[5].split(","):
        r = at.get(key); print(key, "在训练里" if r else "不在训练里", "有附加赛标签" if key in corpus._playoffs.late_rounds else "没有附加赛标签", bool(r and r.get("promotion_playoff")))
