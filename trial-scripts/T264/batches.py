"""每天出预测那一批里，同一场有没有占两行。用法：batches.py <仓库> <数据提交> <从哪天>"""
import collections, datetime as dt, json, subprocess, sys
repo, sha, since = sys.argv[1:4]
def out(*a): return subprocess.run(["git", "-C", repo, *a], check=True, capture_output=True, text=True).stdout
def t(s): return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
teams = {}; M = {}; L = collections.defaultdict(set)
for x in out("cat-file", "blob", f"{sha}:state/matches.jsonl").splitlines():
    r = json.loads(x); M[r[0]] = (r[3], r[4], t(r[5]), r[10], r[2])
for x in out("cat-file", "blob", f"{sha}:state/result_source_links.jsonl").splitlines():
    ids = [v for v in json.loads(x) if isinstance(v, str) and v in M]
    for k in ids: L[k].update(ids)
for k, m in M.items():
    if m[3]: L[k].add(m[3]); L[m[3]].add(k)
runs = collections.defaultdict(dict)
for p in out("ls-tree", "-r", "--name-only", sha, "forecasts").splitlines():
    day, run, name = p.split("/")[1:4]
    if day >= since and name == "forecast.json": runs[run][day] = p
total = 0; bad = collections.Counter(); show = {}
for run, days in sorted(runs.items()):
    rows = {}
    for p in days.values():
        d = json.loads(out("cat-file", "blob", f"{sha}:{p}"))
        for r in (d.get("predictions") or []): rows.setdefault(r["match_id"], []).append((r["league"], r["home"], r["away"], r["kickoff_utc"][:16], r.get("status"), r.get("sfc_only")))
    total += len(rows); keys = list(rows)
    for i, x in enumerate(keys):
        for y in keys[i + 1:]:
            a, b = M.get(x), M.get(y)
            if y in L[x] or (a and b and abs((a[2] - b[2]).total_seconds()) < 3 * 3600 and {a[0], a[1]} & {b[0], b[1]}):
                bad[tuple(sorted((x, y)))] += 1; show[tuple(sorted((x, y)))] = (rows[x], rows[y], run)
print("班", len(runs), "行", total, "同一场占两行的（按比赛数）", len(bad))
for k, n in bad.most_common(40): print("  ", n, "班", k, show[k][0][0], show[k][1][0], show[k][2])
