"""football-data.org 来源的行现在各是什么样：已经过了开球、还写着「没踢」的有多少、有没有连到竞彩那一行。用法：twins.py <仓库> <数据提交>"""
import collections, datetime as dt, json, subprocess, sys
repo, sha = sys.argv[1:3]; t = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
at = t(subprocess.run(["git", "-C", repo, "show", "-s", "--format=%cI", sha], capture_output=True, text=True).stdout.strip())
def rows(name):
    p = subprocess.Popen(["git", "-C", repo, "cat-file", "blob", f"{sha}:state/{name}.jsonl"], stdout=subprocess.PIPE)
    for x in p.stdout:
        r = json.loads(x)
        if isinstance(r, list): yield r
M = {r[0]: r for r in rows("matches")}; links = collections.defaultdict(set)
for r in rows("result_source_links"):
    s = [x for x in r if isinstance(x, str) and x.split(":")[0] in ("jc", "fdorg", "fd", "apif", "c500") and x in M]
    for a in s:
        for b in s:
            if a != b: links[a].add(b)
for r in M.values():
    if r[10] and r[10] in M: links[r[0]].add(r[10]); links[r[10]].add(r[0])
C, W, lone = collections.Counter(), collections.Counter(), []
for r in M.values():
    if r[1] != "fdorg": continue
    past = t(r[5]) < at - dt.timedelta(hours=6); k = ("过了" if past else "还没到") + "开球／" + r[7] + ("／连着别的行" if links[r[0]] else "／单独")
    C[k] += 1
    if past and r[7] == "scheduled":
        W[t(r[5]).strftime("%Y-%m")] += 1
        if not links[r[0]]: lone.append((r[0], r[2], r[5][:16]))
print(sha[:8], sum(C.values())); [print("  ", v, k) for k, v in C.most_common()]; print("过了开球还写没踢的，照月份", dict(sorted(W.items()))); print("其中没连到别的行", len(lone), lone[:20])
