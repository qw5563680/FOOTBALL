"""照程序的规矩算：一次手动补采会真发几次「伤停」请求（只读，不联网）。用法：sim.py <仓库> <数据提交> <赛事号,…> <赛季> <端点>"""
import json, subprocess, sys
from datetime import UTC, datetime
from zucai.stats_schedule import due, injury_units, plan, unsupported, index_units
repo, sha, leagues, seasons, endpoints = sys.argv[1:6]
git = lambda *a: subprocess.run(["git", "-C", repo, *a], capture_output=True, check=True).stdout
now = datetime.now(UTC); records, denied, circuits = {}, {}, {}
want = set(leagues.split(","))
for path in git("ls-tree", "-r", "--name-only", sha, "state/stats_backfill_cursor").decode().split():
    parts = path.rsplit("/", 1)[1][:-5].split("-")
    if parts[0] == "apif" and len(parts) == 3 and parts[1] in want:
        d = json.loads(git("cat-file", "blob", f"{sha}:{path}")); r = d.get("records", d); records.update({k: v for k, v in r.items() if isinstance(v, dict) and "unit" in v})
try:
    top = json.loads(git("show", f"{sha}:state/stats_backfill_cursor.json")); denied.update(top.get("unsupported", {}))
except subprocess.CalledProcessError: pass
cursor = dict(records=records, unsupported=denied, empty_circuits=circuits)
sel = plan(leagues, seasons, endpoints, now); ask, skip = [], {}
for u in [*index_units(sel), *injury_units(sel)]:
    if not due(u, cursor, now): skip["记过了"] = skip.get("记过了", 0) + 1; continue
    r = unsupported(u, cursor)
    if r: skip[r] = skip.get(r, 0) + 1; continue
    ask.append((u["endpoint"], u["league"], u["season"]))
print("要问", len(ask), ask); print("不问", skip)
