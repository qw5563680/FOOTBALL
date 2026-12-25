"""另一类挡下（fd 多来源冲突）背后的 3 支队：照第 28 件草稿的写法出 3 条条目草稿，和 45 条一起当作已批放进主干对照表（只在内存里），
跑程序自己的两道检查，再对着今天的球队表查撞不撞。只读，除了写出 3 条草稿和 48 行的表。
用法：mk3.py <wit3.json> <45 条草稿> <主干对照表> <今天的 teams.jsonl> <输出 3 条草稿> <45 行的表> <输出 48 行的表>"""
import collections, copy, hashlib, json, sys
from zucai.sources.apif_aliases import validate_approvals
from zucai.cloud_identity import validate_global_ids
wit = json.load(open(sys.argv[1], encoding="utf-8")); d45 = json.load(open(sys.argv[2], encoding="utf-8")); main = json.load(open(sys.argv[3], encoding="utf-8"))
rows = {}; bound = {}; byid = {}
for line in open(sys.argv[4], encoding="utf-8"):
    tid, name, aliases = json.loads(line); al = json.loads(aliases) if isinstance(aliases, str) else aliases
    rows.setdefault(name, []).append((tid, al)); byid[tid] = name
    for a in al:
        if a.startswith("apif:") and ":team:" in a: bound.setdefault(a, []).append(name)
WANT = {("挪超", "2142"): ("Bryne", "布莱尼"), ("芬超", "1167"): ("Rops", "Rovaniemi"), ("芬超", "10669"): ("PK-35", "PK-35")}
ev0 = next(iter(next(iter(d45.values())).values()))["evidence"][0]
out = {}
for (lg, k), (api_name, canon) in WANT.items():
    ws = []
    for x in wit:
        if x["league"] != lg: continue
        side = "home" if str(x["home"][0]) == k else ("away" if str(x["away"][0]) == k else None)
        if side is None: continue
        assert (x["home"][1] if side == "home" else x["away"][1]) == api_name, (x["id"], api_name)
        opp = x["away"] if side == "home" else x["home"]
        assert opp[2] is not None, x["id"]
        hit = [f for f in x["fd"] if (f[1] if side == "home" else f[2]) == canon and (f[2] if side == "home" else f[1]) == opp[2] and f[3] == x["ft"]]
        assert len(hit) == 1, (x["id"], len(hit))
        ws.append(dict(apif_fixture_id=int(x["id"]), kickoff_utc=x["kickoff"], apif_home=x["home"][:2], apif_away=x["away"][:2], apif_status=x["status"], apif_fulltime=x["ft"],
                       counterpart_id=hit[0][0], counterpart_score=hit[0][3], side=side, opponent="已有生效对照", opponent_project_name=opp[2],
                       fd_matches_same_minute=len(x["fd"]), original=x["path"], original_sha256=x["sha256"]))
    assert len(rows[canon]) == 1
    prov = [t for t, n in byid.items() if n == "apif:team:" + k]; assert len(prov) == 1
    out.setdefault(lg, {})[k] = dict(name=api_name, canonical=canon, status="proposed", binding_scope=dict(category="club/men/senior/first", leagues=[lg]),
        evidence=[dict(kind="owner_reviewed_fixture", data_commit=ev0["data_commit"], archive_manifest_sha256=ev0["archive_manifest_sha256"], library_commit="74fda78c5e247bbe1420e1507f3c781d28d87432",
                       note="见证是重试名单上被「fd 多来源赛果关系有身份冲突或多候选」挡下的接口比赛：同一联赛、开球同一分钟，football-data 那一场的对手已有生效对照且主客同一边，90 分钟比分一样，这样的 football-data 比赛只有一场。原件是数据分支存着的赛季页。",
                       project_team_id=str(rows[canon][0][0]), provisional_team_row_id=str(prov[0]), witnesses=sorted(ws, key=lambda w: w["kickoff_utc"]))])
    print(lg, k, api_name, "→", canon, "见证", len(ws), "主", sum(w["side"] == "home" for w in ws), "客", sum(w["side"] == "away" for w in ws), "同分钟只有一场 fd 的", sum(w["fd_matches_same_minute"] == 1 for w in ws))
text = json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + "\n"; open(sys.argv[5], "w", encoding="utf-8").write(text)
print("3 条草稿 sha256", hashlib.sha256(text.encode()).hexdigest(), "字节", len(text.encode()))
merged = copy.deepcopy(main); n = 0
for src in (d45, out):
    for lg, ent in src.items():
        for k, e in ent.items():
            assert k not in merged.get(lg, {}), (lg, k); x = copy.deepcopy(e)
            x.update(status="approved", approved_by="qw5563680", approved_utc="2026-12-24T00:00:00Z", approval_pr="https://github.com/qw5563680/FOOTBALL/pull/1"); merged.setdefault(lg, {})[k] = x; n += 1
validate_approvals(merged, require_metadata=True); validate_global_ids(merged, {}); print("合进去", n, "条；validate_approvals（要求批准信息）过；validate_global_ids 过")
bad = collections.Counter(); other = []
for lg, ent in out.items():
    for k, e in ent.items():
        tid, al = rows[e["canonical"]][0]
        if any(a.startswith(f"apif:{lg}:team:") for a in al): bad["这支队在本赛事已绑别的接口编号"] += 1
        for a, names in bound.items():
            p = a.split(":")
            if p[-1] == k: other.append((a, names))
print("对库不过的", dict(bad), "；这三个编号在别处绑着的", other)
T = open(sys.argv[6], encoding="utf-8").read().rstrip("\n").split("\n"); assert len(T) == 46
extra = [f"{lg} | {k} | {e['name']} | {e['canonical']} | {e['binding_scope']['category']} | {lg}" for lg, ent in sorted(out.items()) for k, e in sorted(ent.items(), key=lambda kv: int(kv[0]))]
t48 = "\n".join(T + ["（下面 3 行是另一类：football-data 那边有这支队、接口这边没认上，接口比赛被「fd 多来源冲突」挡着，33 场）"] + extra) + "\n"
open(sys.argv[7], "w", encoding="utf-8").write(t48); print("48 行的表 字数", len(t48), "sha256", hashlib.sha256(t48.encode()).hexdigest()); print("\n".join(extra)); print("ok")
