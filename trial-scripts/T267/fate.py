"""早就存进来的赛程后来怎样了：某一天的存档里 football-data.org 来源、还没踢、往后第 4 天起的比赛，拿今天的存档对。
用法：fate.py <仓库> <今天的数据提交> <当天的数据提交>…"""
import collections, datetime as dt, json, subprocess, sys
repo, now, *shas = sys.argv[1:]; t = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
def rows(sha, name):
    p = subprocess.Popen(["git", "-C", repo, "cat-file", "blob", f"{sha}:state/{name}.jsonl"], stdout=subprocess.PIPE)
    for x in p.stdout:
        r = json.loads(x)
        if isinstance(r, list): yield r
later = {r[0]: r for r in rows(now, "matches")}; results = {r[0] for r in rows(now, "results")}
links = collections.defaultdict(set)
for r in later.values():
    if r[10]: links[r[10]].add(r[0])
for r in rows(now, "result_source_links"):
    s = [x for x in r if isinstance(x, str) and ":" in x and x.split(":")[0] in ("jc", "fdorg", "fd", "apif")]
    for a in s:
        for b in s:
            if a != b: links[a].add(b)
for sha in shas:
    at = t(subprocess.run(["git", "-C", repo, "show", "-s", "--format=%cI", sha], capture_output=True, text=True).stdout.strip())
    fate, moved, odd = collections.Counter(), [], []
    for r in rows(sha, "matches"):
        d = (t(r[5]).date() - at.date()).days
        if r[1] != "fdorg" or not 4 <= d <= 14 or r[7] != "scheduled": continue
        n = later.get(r[0])
        if n is None: fate["这一行没了"] += 1; odd.append((r[0], r[2], r[5], sorted(links.get(r[0], ()))[:2])); continue
        gap = abs((t(n[5]) - t(r[5])).total_seconds()) / 3600
        fate[f"{n[7]}{'，有比分' if n[0] in results else '，没比分'}{'，开球挪过' if gap else ''}"] += 1
        if gap: moved.append((r[0], r[2], r[5][:16], n[5][:16], round(gap, 1), n[7]))
        if n[7] != "finished": odd.append((r[0], r[2], r[5][:16], n[5][:16], n[7], sorted(links.get(r[0], ()))[:2]))
    print(sha[:8], at.strftime("%m-%d %H:%M"), "往后 4～14 天", sum(fate.values()), dict(fate)); [print("   挪", m) for m in moved[:12]]; [print("   别的", o) for o in odd[:12]]
