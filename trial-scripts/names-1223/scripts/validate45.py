"""第 28 件：把 50 条草稿去掉库里已经绑上的，剩下的当作已批放进主干对照表（只在内存里），跑程序自己的两道检查；再对着今天的 teams.jsonl 查撞不撞。只读，除了写出 45 条的草稿文件。
用法：validate45.py <50 条草稿> <主干对照表> <今天的 teams.jsonl> <输出的 45 条草稿>"""
import collections, copy, hashlib, json, sys
from zucai.sources.apif_aliases import validate_approvals
from zucai.cloud_identity import validate_global_ids
draft = json.load(open(sys.argv[1], encoding="utf-8")); main = json.load(open(sys.argv[2], encoding="utf-8"))
bound = {}; rows = {}
for line in open(sys.argv[3], encoding="utf-8"):
    tid, name, aliases = json.loads(line)
    al = json.loads(aliases) if isinstance(aliases, str) else aliases
    rows[name] = rows.get(name, []) + [(tid, al)]
    for a in al:
        if a.startswith("apif:") and ":team:" in a: bound.setdefault(a, []).append(name)
kept = {}; dropped = []
for lg, ent in draft.items():
    for k, e in ent.items():
        if f"apif:{lg}:team:{k}" in bound: dropped.append((lg, k, e["canonical"], bound[f"apif:{lg}:team:{k}"]))
        else: kept.setdefault(lg, {})[k] = e
text = json.dumps(kept, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
open(sys.argv[4], "w", encoding="utf-8").write(text)
print("留下", sum(len(v) for v in kept.values()), "条；去掉", len(dropped), [(d[0], d[1], d[2]) for d in dropped])
print("按赛事", {lg: len(v) for lg, v in kept.items()})
print("45 条草稿 sha256", hashlib.sha256(text.encode("utf-8")).hexdigest(), "字节", len(text.encode("utf-8")))
merged = copy.deepcopy(main)
for lg, ent in kept.items():
    for k, e in ent.items():
        assert k not in merged.get(lg, {}), (lg, k)
        x = copy.deepcopy(e); x.update(status="approved", approved_by="qw5563680", approved_utc="2026-12-24T00:00:00Z", approval_pr="https://github.com/qw5563680/FOOTBALL/pull/1")
        merged.setdefault(lg, {})[k] = x
validate_approvals(merged, require_metadata=True); print("validate_approvals（要求批准信息）过")
validate_global_ids(merged, {}); print("validate_global_ids 过")
# 对着今天的库：正式队名正好一行；这一行在本赛事没有绑别的接口编号；这个接口编号在别的赛事绑的正式队名和草稿一样
bad = collections.Counter(); other = []
for lg, ent in kept.items():
    for k, e in ent.items():
        r = rows.get(e["canonical"], [])
        if len(r) != 1: bad["正式队名不是正好一行"] += 1; continue
        tid, al = r[0]
        if any(a.startswith(f"apif:{lg}:team:") for a in al): bad["这支队在本赛事已绑别的接口编号"] += 1
        for a, names in bound.items():
            p = a.split(":")
            if p[-1] == k and p[1] != lg:
                other.append((lg, k, e["canonical"], p[1], names))
                if names != [e["canonical"]]: bad["同一接口编号在别的赛事绑了别的队"] += 1
print("对库不过的", dict(bad))
print("同一接口编号在别的赛事已经绑着（名字一样）的", len(other), other[:8])
print("ok")
