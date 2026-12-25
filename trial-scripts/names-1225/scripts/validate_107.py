"""第 28 件 58 条＋第 3 件 49 条草稿，当作已批放进主干对照表（只在内存里），跑程序自己的两道检查。只读。
用法：validate_107.py <主干 api_football.json> <草稿文件…>"""
import copy
import json
import sys

from zucai.cloud_identity import validate_global_ids
from zucai.sources.apif_aliases import validate_approvals

main = json.load(open(sys.argv[1], encoding="utf-8"))
merged = copy.deepcopy(main)
n = 0
clash = []
for p in sys.argv[2:]:
    for lg, ent in json.load(open(p, encoding="utf-8")).items():
        for k, e in ent.items():
            before = merged.get(lg, {}).get(k)
            if before is not None:
                # 主干上的占位条目（proposed、canonical 空、英文名一样）：批了以后是把它升成批准
                assert before.get("status") == "proposed" and before.get("canonical") is None and before.get("name") == e["name"], (lg, k, before)
                clash.append((lg, k, e["canonical"]))
            x = copy.deepcopy(e)
            x.update(status="approved", approved_by="qw5563680", approved_utc="2026-12-25T00:00:00Z", approval_pr="https://github.com/qw5563680/FOOTBALL/pull/1")
            merged.setdefault(lg, {})[k] = x
            n += 1
print("放进去", n, "条；其中把主干占位条目升成批准的", clash)
validate_approvals(merged, require_metadata=True)
print("validate_approvals（要求批准信息）过")
validate_global_ids(merged, {})
print("validate_global_ids 过")
names = {}
for lg, ent in merged.items():
    for k, e in ent.items():
        if isinstance(e, dict) and e.get("status") in ("approved", "auto_verified"):
            names.setdefault(k, set()).add(e["canonical"])
print("同一队号对到两个正式名的", [(k, sorted(v)) for k, v in names.items() if len(v) > 1])
