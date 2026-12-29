"""把审查窗口的 gates3.py 放在内存小库上跑（不落盘）。用法：run_gates.py <scratchpad> <仓库> <数据提交> <gates3.py> <三个 csv 的目录> <排除清单> <出口.json>"""
import json, runpy, sqlite3, sys
sp, repo, sha, script, audit, excl, out = sys.argv[1:8]
sys.path.insert(0, sp + "/dup")
from mini import build
engine = build(repo, sha); raw = engine.raw_connection().driver_connection
have = {r[0] for r in raw.execute("select name from sqlite_master where type='table'")}
n = raw.execute("select count(*) from match_shootouts").fetchone()[0] if "match_shootouts" in have else None
if n == 0:
    import subprocess
    cols = [r[1] for r in raw.execute("pragma table_info(match_shootouts)")]
    lines = subprocess.run(["git", "-C", repo, "cat-file", "blob", f"{sha}:state/match_shootouts.jsonl"], capture_output=True, text=True, encoding="utf-8").stdout.splitlines()
    raw.executemany(f"insert into match_shootouts ({','.join(cols[:8])}) values ({','.join('?' * 8)})", [json.loads(x)[:8] for x in lines]); raw.commit()
    n = len(lines)
print("点球", n, "轮次", raw.execute("select count(*), count(season) from match_rounds").fetchone())
sqlite3.connect = lambda *a, **k: raw
sys.argv = [script, "x", audit, excl, out]
runpy.run_path(script, run_name="__main__")
