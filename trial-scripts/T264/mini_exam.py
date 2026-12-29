"""从数据分支的一次提交拼一个内存小库（没有技术数据），数大考的考题里同一场占两行的、去重和换赛事以后剩几行。只读，断网。
用法：mini_exam.py <仓库> <数据提交> <截点> <出口.json>"""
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
    t = time.time(); corpus = HistoryCorpus(session); print("读历史", round(time.time() - t), "秒", flush=True)
from zucai.predict.goal_pricing.history import _full_training_rows
from zucai.predict.goal_pricing.national_targets import route_national_target
result = {}
for name, start, end in (("挑参数", "2025-08-01T00:00:00Z", "2026-07-01T00:00:00Z"), ("留出", "2026-07-01T00:00:00Z", cutoff)):
    rows = corpus.matches(start, end); before = {r["match_id"]: (r["league"], r["home"], r["away"], str(r["kickoff_utc"])[:16], r["home_goals"], r["away_goals"]) for r in rows}
    kept = _full_training_rows([dict(r) for r in rows]); after = {r["match_id"] for r in kept}
    groups = collections.defaultdict(list)
    for r in rows: groups[r["home_id"], r["away_id"], r["kickoff_utc"]].append(r)
    twice = [g for g in groups.values() if len(g) > 1]
    gone = [k for k in before if k not in after]; same = {r["match_id"] for g in twice for r in g}
    odd = [k for k in gone if k not in same]
    t = time.time(); routed = {}
    for r in kept:
        target, route = route_national_target(corpus.fixture(r["match_id"]), corpus._fixtures)
        if route is not None: routed[r["match_id"]] = (r["league"], target["league"], route["status"])
    print(name, "考题", len(rows), "→", len(kept), "占两行的", len(twice), dict(collections.Counter("+".join(sorted(x["league"] for x in g)) for g in twice)), "因为别的（主客写反、比分不同）去掉", len(odd), "换赛事", len(routed), dict(collections.Counter(routed.values())), round(time.time() - t, 1), "秒")
    for g in twice: print("   ", [(x["match_id"], x["league"], x["source"]) for x in g], g[0]["home"], g[0]["away"], str(g[0]["kickoff_utc"])[:16], len({(x["home_goals"], x["away_goals"]) for x in g}))
    for k in odd: print("    去掉", k, before[k])
    # 去重以后还剩下的：同两支队（不分主客）、开球差两天以内的
    near = collections.defaultdict(list)
    for r in kept: near[frozenset((r["home_id"], r["away_id"]))].append(r)
    for g in near.values():
        g.sort(key=lambda r: r["kickoff_utc"])
        for x, y in zip(g, g[1:]):
            if (y["kickoff_utc"] - x["kickoff_utc"]).total_seconds() <= 2 * 86400:
                print("    还像同一场", x["match_id"], x["league"], x["home"], x["away"], str(x["kickoff_utc"])[:16], (x["home_goals"], x["away_goals"]), "|", y["match_id"], y["league"], y["home"], y["away"], str(y["kickoff_utc"])[:16], (y["home_goals"], y["away_goals"]))
    result[name] = dict(twice=[[x["match_id"] for x in g] for g in twice], odd=odd, routed=routed)
json.dump(result, open(out, "w", encoding="utf-8"), ensure_ascii=False)

for key in ("apif:1653412", "jc:2043360", "apif:1655914", "jc:2043449", "apif:1657014", "jc:2043490"):
    print(key, corpus.fixture(key))
