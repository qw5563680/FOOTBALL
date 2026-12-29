"""从数据分支的一次提交拼一个内存小库（没有技术数据）。"""
import json, subprocess, time
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from zucai.models import Base
def build(repo, sha):
    def lines(name):
        p = subprocess.Popen(["git", "-C", repo, "cat-file", "blob", f"{sha}:state/{name}.jsonl"], stdout=subprocess.PIPE, text=True, encoding="utf-8")
        for line in p.stdout: yield json.loads(line)
        assert p.wait() == 0 or name in ("match_rounds", "match_kickoff_moves"), name  # 早些的存档还没有这两张表
    def cell(v): return json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}); Base.metadata.create_all(engine)
    raw = engine.raw_connection().driver_connection; raw.execute("PRAGMA foreign_keys=OFF")
    order = dict(teams=("id", "name", "aliases"), matches=("match_id", "source", "league", "home_team_id", "away_team_id", "kickoff_utc", "jc_num", "status", "result_checked_utc", "result_provider", "counterpart_id"),
                 results=("match_id", "home_goals", "away_goals", "ht_home_goals", "ht_away_goals", "available_utc", "available_source"))
    for name in ("teams", "matches", "results", "match_rounds", "apif_fixture_index", "result_source_links", "result_source_identities", "match_kickoff_moves", "fd_stats_links"):
        columns = order.get(name) or tuple(c.name for c in Base.metadata.tables[name].columns)
        rows = lines(name)
        if name == "fd_stats_links": rows = (r for r in rows if isinstance(r, list))
        sql = f"INSERT INTO {name} ({','.join(columns)}) VALUES ({','.join('?' * len(columns))})"; batch = []
        for r in rows:
            r = list(r) + [None] * (len(columns) - len(r))  # 老存档少后加的列
            batch.append([cell(v) for v in r])
            if len(batch) == 5000: raw.executemany(sql, batch); batch = []
        raw.executemany(sql, batch); raw.commit()
    return engine
