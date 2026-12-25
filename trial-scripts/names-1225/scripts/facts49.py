"""第 3 件：认队清单里「要人看」的 49 组（manual 44＋collision 5）逐组四样事实，在当前数据上重数。只读。
用法：facts49.py <认队清单 csv> <matches.jsonl> <teams.jsonl> <主干 api_football.json> <没对上的接口队 csv> <out.json>"""
import collections
import csv
import json
import sys
from datetime import datetime

revp, mp, tp, mainp, ump, outp = sys.argv[1:7]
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
eng = {}
for r in csv.DictReader(open(ump, encoding="utf-8", newline="")):
    eng[(r["league"], r["team_id"])] = r["english_name"]
rows = [r for r in csv.DictReader(open(revp, encoding="utf-8", newline="")) if r["section"] in ("manual", "collision")]
out = []
for r in rows:
    pid, lg, proj = r["provider_team_id"], r["league"], int(r["canonical_team_row_id"])
    prov = rid.get("apif:team:" + pid)
    assert prov is not None, pid
    grp = [m for m in by_team[prov] if m[2] == lg and m[1] == "apif"]
    cn = T[proj]
    elsewhere = sorted((l, e[pid]["status"], e[pid].get("name")) for l, e in main.items() if isinstance(e, dict) and pid in e and isinstance(e[pid], dict) and e[pid].get("canonical") == cn)
    other_canon = sorted((l, e[pid].get("canonical")) for l, e in main.items() if isinstance(e, dict) and pid in e and isinstance(e[pid], dict) and e[pid].get("canonical") not in (cn, None))
    n_else = {l: sum(1 for m in by_team[proj] if m[2] == l) for l, _, _ in elsewhere}
    allm = {m[0]: m for m in by_team[proj]}
    allm.update({m[0]: m for m in grp})
    seq = sorted(allm.values(), key=lambda m: (m[5], m[0]))
    near, dup = [], 0
    for a, b in zip(seq, seq[1:]):
        h = (ts(b[5]) - ts(a[5])).total_seconds() / 3600
        if h <= 3:
            dup += 1
        elif h < 48:
            near.append((round(h, 2), a[0], a[2], a[5][:16], b[0], b[2], b[5][:16]))
    out.append(dict(section=r["section"], reason=r["reason"], league=lg, pid=pid, proj=proj, prov=prov, canonical=cn, csv_canonical=r["canonical"], csv_count=int(r["count"]), count=len(grp),
                    english=eng.get((lg, pid)), elsewhere=elsewhere, n_elsewhere=n_else, other_canonical=other_canon, same_match_twice=dup, near=near,
                    first=min(m[5] for m in grp)[:10] if grp else None, last=max(m[5] for m in grp)[:10] if grp else None,
                    statuses=dict(collections.Counter(m[7] for m in grp))))
json.dump(out, open(outp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("组", len(out), "场", sum(x["count"] for x in out), "；清单写的场数合计", sum(x["csv_count"] for x in out))
print("场数和清单不一样的", [(x["league"], x["pid"], x["csv_count"], x["count"]) for x in out if x["count"] != x["csv_count"]])
print("正式名和清单不一样的", [(x["league"], x["pid"], x["csv_canonical"], x["canonical"]) for x in out if x["canonical"] != x["csv_canonical"]])
print("别处没有生效对照的", [(x["league"], x["pid"], x["canonical"]) for x in out if not x["elsewhere"]])
print("同一队号别处对到另一个正式名的", [(x["league"], x["pid"], x["other_canonical"]) for x in out if x["other_canonical"]])
print("没有英文名的", [(x["league"], x["pid"]) for x in out if not x["english"]])
print("隔 3–48 小时的对：")
for x in out:
    for n in x["near"]:
        print("  ", x["section"], x["league"], x["pid"], x["canonical"], n)
