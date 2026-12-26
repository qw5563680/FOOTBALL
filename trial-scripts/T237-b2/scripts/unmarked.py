"""数正式球队行上「有接口绑定、没有自动标记、对照表这个赛事也没有这一条」的绑定（第 25 件那一类），按赛事；和被挡过的标签对一下。
用法 unmarked.py <teams.jsonl> <data/team_aliases/api_football.json> <apif_rejected_rows.csv>"""
import csv, json, re, sys
from collections import Counter
MARK = "t209:"          # 主干 identity_clubs.py 第 30 行
KEY = "新别名未获核准"
table = json.load(open(sys.argv[2], encoding="utf-8"))
blocked = {r["reason"].split("：", 1)[1] for r in csv.DictReader(open(sys.argv[3], encoding="utf-8", newline="")) if KEY in r["reason"]}
pat = re.compile(r"^apif:([^:]+):team:(\d+)$")
tot = Counter(); bare = Counter(); entry_status = Counter(); bare_set = set(); formal = 0; marked = 0
for line in open(sys.argv[1], encoding="utf-8"):
    tid, name, aliases = json.loads(line)
    if name.startswith(("apif:", "fdorg:", "fd:")):
        continue
    formal += 1
    labels = json.loads(aliases) if isinstance(aliases, str) else aliases
    for lab in labels:
        m = pat.match(lab)
        if not m: continue
        league, key = m.groups(); tot[league] += 1
        if MARK + lab in labels:
            marked += 1; continue
        ent = table.get(league, {}).get(key)
        if ent is not None:
            entry_status[ent.get("status")] += 1; continue
        bare[league] += 1; bare_set.add(lab)
print("正式球队", formal, "；接口绑定", sum(tot.values()), "；带自动标记", marked, "；对照表有这一条", sum(entry_status.values()), dict(entry_status))
print("没标记、对照表也没有", sum(bare.values()), "个，", len(bare), "个赛事")
for k, v in bare.most_common(): print("  ", k, v)
print("被挡过的 62 个标签里属于这一类的", len(blocked & bare_set), "；不属于的", sorted(blocked - bare_set)[:6])
print("这一类里还没挡过的", len(bare_set - blocked))
