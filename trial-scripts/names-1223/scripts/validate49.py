"""第 28 件：48 条草稿（45＋3）加里昂 1 条，当作已批放进主干对照表（只在内存里），跑程序自己的两道检查。只读。
用法：validate49.py <主干 api_football.json> <draft45> <draft3> <entry_lyon>"""
import copy, json, sys
from zucai.sources.apif_aliases import validate_approvals
from zucai.cloud_identity import validate_global_ids
main = json.load(open(sys.argv[1], encoding="utf-8")); merged = copy.deepcopy(main); n = 0
for p in sys.argv[2:5]:
    for lg, ent in json.load(open(p, encoding="utf-8")).items():
        for k, e in ent.items():
            assert k not in merged.get(lg, {}), (lg, k)
            x = copy.deepcopy(e); x.update(status="approved", approved_by="qw5563680", approved_utc="2026-12-25T00:00:00Z", approval_pr="https://github.com/qw5563680/FOOTBALL/pull/1")
            merged.setdefault(lg, {})[k] = x; n += 1
print("放进去", n, "条")
validate_approvals(merged, require_metadata=True); print("validate_approvals（要求批准信息）过")
validate_global_ids(merged, {}); print("validate_global_ids 过")
names = {}
for lg, ent in merged.items():
    for k, e in ent.items():
        if isinstance(e, dict) and e.get("status") in ("approved", "auto_verified"):
            names.setdefault(k, set()).add(e["canonical"])
print("接口队号 80 在各赛事的正式名", names["80"], "；102", names["102"])
print("同一队号对到两个正式名的", sum(1 for v in names.values() if len(v) > 1))
