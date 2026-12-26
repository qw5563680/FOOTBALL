"""对照表 api_football.json 的历史里，有没有「以前有、现在没有」的（赛事, 编号）；这些里有没有落在今天「没记号、没条目」的绑定上。
用法 revoked.py <仓库> <提交清单> <teams.jsonl>"""
import json, re, subprocess, sys
repo, commits, teams = sys.argv[1:4]
P = "data/team_aliases/api_football.json"
ever = {}; cur = None
for i, c in enumerate(open(commits).read().split()):
    try:
        d = json.loads(subprocess.run(["git", "-C", repo, "show", f"{c}:{P}"], capture_output=True, check=True).stdout)
    except Exception as e:
        print("读不了", c[:8], type(e).__name__); continue
    pairs = {(lg, k) for lg, v in d.items() if isinstance(v, dict) for k in v}
    if i == 0: cur = pairs
    for p in pairs: ever.setdefault(p, c[:8])
gone = set(ever) - cur
print("历史上出现过", len(ever), "现在有", len(cur), "以前有现在没有", len(gone))
pat = re.compile(r"^apif:([^:]+):team:(\d+)$")
bare = set()
for line in open(teams, encoding="utf-8"):
    tid, name, aliases = json.loads(line)
    if name.startswith(("apif:", "fdorg:", "fd:")): continue
    labels = json.loads(aliases)
    for lab in labels:
        m = pat.match(lab)
        if m and "t209:" + lab not in labels and m.groups() not in cur: bare.add(m.groups())
hit = sorted(gone & bare)
print("没记号没条目的", len(bare), "；其中以前在对照表里有过条目的", len(hit))
for p in hit[:30]: print("  ", p, "最后见于", ever[p])
print("以前有现在没有的（前 20）", sorted(gone)[:20])
