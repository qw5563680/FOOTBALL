"""比分「算知道」的时刻比开球晚很多的：每个联赛多少场、晚多久、来源。用法：late_known.py <仓库> <数据提交>。只读。"""
import collections, datetime as dt, json, subprocess, sys
repo, sha = sys.argv[1:3]
def lines(n): return [json.loads(x) for x in subprocess.run(["git", "-C", repo, "cat-file", "blob", f"{sha}:state/{n}.jsonl"], check=True, capture_output=True, text=True).stdout.splitlines()]
def t(s): return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
M = {r[0]: r for r in lines("matches")}
C = collections.defaultdict(collections.Counter); D = collections.defaultdict(list)
for r in lines("results"):
    m = M.get(r[0])
    if not m or m[5] < "2025-08-01": continue
    if r[5] is None: C[m[2]]["没写"] += 1; continue
    late = (t(r[5]) - t(m[5])).total_seconds() / 86400
    C[m[2]]["晚 7 天以上" if late > 7 else "7 天以内"] += 1
    if late > 7: D[m[2]].append((m[5][:10], r[5][:10], r[6], m[1]))
for lg, c in sorted(C.items(), key=lambda x: -x[1]["晚 7 天以上"])[:14]:
    d = D[lg]; print(lg, dict(c), "开球", min(d)[0] if d else "", max(d)[0] if d else "", "算知道", collections.Counter(x[1] for x in d).most_common(3), collections.Counter((x[2], x[3]) for x in d).most_common(3))
