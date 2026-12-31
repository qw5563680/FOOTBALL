"""旧模型顶班的那几班：十四场报告（改前、改后）和当天日报，一场一场比那一格的词。words.py <仓库> <数据提交> <rr_old.json> <rr_new.json>"""
import json, subprocess, sys
from collections import Counter
repo, d = sys.argv[1:3]; old, new = (json.load(open(p, encoding="utf-8")) for p in sys.argv[3:5])
git = lambda *a: subprocess.run(["git", "-C", repo, *a], capture_output=True, check=True).stdout.decode()
days = git("ls-tree", "-r", "--name-only", d, "daily/").split("\n")
total = Counter()
for name, doc in new.items():
    if doc.get("model") != "dixon-coles" or "published" not in name: continue
    issue, run = name.split("~")[1], name.split("~")[3].split("-")[0]
    path = [p for p in days if f"/{run}-" in p and p.endswith(".md")]; assert len(path) == 1, (run, path)
    digest = {}
    for line in git("show", f"{d}:{path[0]}").split("\n"):
        cells = [c.strip() for c in line.split("|")]
        if len(cells) > 5 and cells[1] == f"14 场 {issue} 期" and cells[2].startswith("第 "): digest[cells[2].split()[1]] = cells[4]
    for seq, word in doc["words"].items():
        said = digest.get(seq)
        if said is None: total["日报那张表没列"] += 1; continue
        total["改后一样" if word == said else f"改后不一样 {word[:12]}／{said[:12]}", "改前一样" if old[name]["words"][seq] == said else "改前不一样"] += 1
    print(issue, run, len(digest), "场日报列了")
print(dict(total))
