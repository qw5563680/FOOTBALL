"""竞彩这一季卖过的每个赛事：库里往后排好的比赛从哪来、最远到几天以后。用法：ahead_by_league.py <仓库> <数据提交> <现在 ISO Z>"""
import collections, datetime as dt, json, subprocess, sys
repo, sha, now = sys.argv[1:4]; t = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00")); now = t(now)
p = subprocess.Popen(["git", "-C", repo, "cat-file", "blob", f"{sha}:state/matches.jsonl"], stdout=subprocess.PIPE)
rows = [r for r in map(json.loads, p.stdout) if isinstance(r, list)]
sold = collections.Counter(r[2] for r in rows if r[1] == "jc" and t(r[5]) >= now - dt.timedelta(days=150))
season = collections.defaultdict(collections.Counter); far = collections.defaultdict(lambda: collections.defaultdict(list))
for r in rows:
    if r[2] not in sold: continue
    k = t(r[5])
    if k >= now - dt.timedelta(days=150): season[r[2]][r[1]] += 1
    if k > now and r[7] == "scheduled": far[r[2]][r[1]].append((k - now).total_seconds() / 86400)
print("赛事 | 竞彩近 150 天卖过 | 这段时间各来源几行 | 往后排好的（来源：几场、最远几天）")
for l, n in sold.most_common():
    print(l, n, dict(season[l]), {s: (len(v), round(max(v), 1)) for s, v in far[l].items()}, sep=" | ")
