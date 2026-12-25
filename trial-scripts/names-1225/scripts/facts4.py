"""队名这一批后加的 4 组（核对窗口试并 107 条以后新冒出来的「要人看」）逐组事实，在数据分支的状态文件上数。只读。
用法：facts4.py <4 行 csv> <matches.jsonl> <teams.jsonl> <主干 api_football.json> <没对上的接口队 csv> <out.json> <本批草稿文件…>"""
import collections
import csv
import json
import os
import sys
from datetime import datetime

revp, mp, tp, mainp, ump, outp = sys.argv[1:7]
drafts = sys.argv[7:]
ts = lambda s: datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")
T = {}
for line in open(tp, encoding="utf-8"):
    r = json.loads(line)
    T[r[0]] = r[1]
rid = {v: k for k, v in T.items()}
by_team = collections.defaultdict(list)
for line in open(mp, encoding="utf-8"):
    r = json.loads(line)
    by_team[r[3]].append(r)
    by_team[r[4]].append(r)
main = json.load(open(mainp, encoding="utf-8"))
bound = collections.defaultdict(list)  # 队号 → [(赛事, 正式名, 状态, 英文名, 出处, 见证场数)]
for lg, ent in main.items():
    for k, e in ent.items():
        if isinstance(e, dict) and e.get("canonical"):
            bound[k].append((lg, e["canonical"], e.get("status"), e.get("name"), "主干", None))
n_draft = 0
for p in drafts:
    for lg, ent in json.load(open(p, encoding="utf-8")).items():
        for k, e in ent.items():
            wit = sum(len(ev.get("witnesses", [])) for ev in e["evidence"])
            bound[k].append((lg, e["canonical"], "本批草稿（还没生效）", e.get("name"), os.path.basename(p), wit or None))
            n_draft += 1
eng = {}
for r in csv.DictReader(open(ump, encoding="utf-8", newline="")):
    eng[(r["league"], r["team_id"])] = r["english_name"]
rows = list(csv.DictReader(open(revp, encoding="utf-8", newline="")))
out = []
for r in rows:
    pid, lg, proj = r["provider_team_id"], r["league"], int(r["canonical_team_row_id"])
    prov = rid.get("apif:team:" + pid)
    assert prov is not None, pid
    cn = T[proj]
    pm = [m for m in by_team[prov] if m[1] == "apif"]
    grp = [m for m in pm if m[2] == lg]
    elsewhere = sorted(b for b in bound[pid] if b[1] == cn and b[0] != lg)
    other = sorted(b for b in bound[pid] if b[1] != cn)
    here = [b for b in bound[pid] if b[0] == lg]
    n_else = {b[0]: dict(formal=sum(1 for m in by_team[proj] if m[2] == b[0]), provisional=sum(1 for m in pm if m[2] == b[0])) for b in elsewhere}
    allm = {m[0]: m for m in by_team[proj]}
    for b in elsewhere:
        allm.update({m[0]: m for m in pm if m[2] == b[0]})
    allm.update({m[0]: m for m in grp})
    sib = sorted(o["league"] for o in rows if o["provider_team_id"] == pid and o["league"] != lg)  # 这 4 行里同一个队号的另一行
    for l in sib:
        allm.update({m[0]: m for m in pm if m[2] == l})
    seq = sorted(allm.values(), key=lambda m: (m[5], m[0]))
    near, dup = [], []
    for a, b in zip(seq, seq[1:]):
        h = (ts(b[5]) - ts(a[5])).total_seconds() / 3600
        if h <= 3:
            dup.append((round(h, 2), a[0], a[2], b[0], b[2], a[5][:16]))
        elif h < 48:
            near.append((round(h, 2), a[0], a[2], a[5][:16], b[0], b[2], b[5][:16]))
    left = collections.Counter(m[2] for m in pm if m[2] != lg and m[2] not in n_else and m[2] not in sib)
    out.append(dict(row=dict(r), league=lg, pid=pid, proj=proj, prov=prov, canonical=cn, csv_canonical=r["canonical"], csv_count=int(r["count"]), count=len(grp),
                    english=eng.get((lg, pid)), main_placeholder=main.get(lg, {}).get(pid), here=here, elsewhere=elsewhere, n_elsewhere=n_else, other_canonical=other,
                    merged_total=len(seq), siblings=sib, same_match_twice=dup, near=near, provisional_other_leagues=dict(left),
                    first=min(m[5] for m in grp)[:10] if grp else None, last=max(m[5] for m in grp)[:10] if grp else None,
                    statuses=dict(collections.Counter(m[7] for m in grp)), example_in_group=any(m[0] == r["example"] for m in grp)))
json.dump(out, open(outp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("本批草稿条数", n_draft, "；后加的组", len(out), "场", sum(x["count"] for x in out), "；清单写的场数合计", sum(x["csv_count"] for x in out))
for x in out:
    print("==", x["league"], x["pid"], x["canonical"], "｜清单正式名", x["csv_canonical"], "｜场数 清单", x["csv_count"], "库里", x["count"], "｜", x["first"], "→", x["last"], x["statuses"], "｜例子在组里", x["example_in_group"])
    print("   英文名", x["english"], "｜主干占位", x["main_placeholder"], "｜本赛事已有条目", x["here"])
    print("   别处同一支", [(b[0], b[2], b[3], b[4], b[5]) for b in x["elsewhere"]], x["n_elsewhere"], "｜别处对到别的队", x["other_canonical"])
    print("   并完一共", x["merged_total"], "场；同一场记两份", x["same_match_twice"], "；隔 3–48 小时", x["near"], "；这个队号别的赛事还挂着", x["provisional_other_leagues"], "；同队号另一行", x["siblings"])
