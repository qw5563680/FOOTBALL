"""每天的存档里，football-data.org 来源、还没踢的比赛最远排到哪天。用法：horizon.py <仓库> <数据提交>…"""
import collections, datetime as dt, json, subprocess, sys
repo, *shas = sys.argv[1:]; t = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
for sha in shas:
    at = t(subprocess.run(["git", "-C", repo, "show", "-s", "--format=%cI", sha], capture_output=True, text=True).stdout.strip())
    p = subprocess.Popen(["git", "-C", repo, "cat-file", "blob", f"{sha}:state/matches.jsonl"], stdout=subprocess.PIPE)
    days = collections.Counter(); leagues = collections.Counter()
    for x in p.stdout:
        r = json.loads(x)
        if isinstance(r, list) and r[1] == "fdorg" and t(r[5]) > at: days[(t(r[5]).date() - at.date()).days] += 1; leagues[r[2]] += 1
    print(sha[:8], at.strftime("%m-%d %H:%M"), "还没踢", sum(days.values()), "往后第几天", dict(sorted(days.items())), dict(leagues.most_common(10)))
