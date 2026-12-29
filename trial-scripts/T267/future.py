"""库里和接口场次表里，各赛事还没踢的比赛有多少、最远到哪天。用法：future.py <仓库> <数据提交> <现在 ISO>"""
import collections, datetime as dt, json, subprocess, sys
repo, sha, now = sys.argv[1:4]
t = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
now = t(now)
def lines(path):
    p = subprocess.Popen(["git", "-C", repo, "cat-file", "blob", f"{sha}:{path}"], stdout=subprocess.PIPE)
    for x in p.stdout: yield json.loads(x)
M = {}
fut = collections.defaultdict(list)
for r in lines("state/matches.jsonl"):
    if not isinstance(r, list): continue
    M[r[0]] = r
    if r[7] == "scheduled" and t(r[5]) > now: fut[r[2]].append((t(r[5]), r[1]))
idx = collections.defaultdict(lambda: [0, 0, None]); nomatch = collections.Counter()
for r in lines("state/apif_fixture_index.jsonl"):
    if not isinstance(r, list): continue
    k = t(r[7])
    if k <= now: continue
    e = idx[(r[4], r[5])]; e[0] += 1; e[1] += r[3] is None; e[2] = max(e[2] or k, k)
names = ["英超","西甲","意甲","德甲","法甲","荷甲","葡超","英冠","法乙","巴甲","欧冠","欧罗巴","欧协联","英甲","英乙","德乙","荷乙","德丙","葡甲","日职","日乙","澳超","沙职","韩职","中超","美职"]
for n in names:
    f = sorted(fut.get(n, [])); s = collections.Counter(x[1] for x in f)
    i = [(k, v) for k, v in idx.items() if k[0] == n]
    print(n, "库里还没踢", len(f), "最远", f[-1][0].date() if f else None, dict(s), "| 接口场次表未来行", [(k[1], v[0], "没挂比赛的", v[1], str(v[2].date())) for k, v in i])
