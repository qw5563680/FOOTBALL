"""T217-2 开工前：今天数据分支上点球胜负多少行；单子第 122–124 行那 16 行在不在。只读。用法：cnt.py <match_shootouts.jsonl>"""
import sys, json
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8") if l.strip()]
print("行数", len(rows)); print("头一行", json.dumps(rows[0], ensure_ascii=False)[:200])
ids = set()
for r in rows:
    ids.add(r[0] if isinstance(r, list) else r.get("match_id"))
want = ["fdorg:451665", "fdorg:451668", "fdorg:451679", "fdorg:524100", "fdorg:524102", "fdorg:552096",
        "apif:157412", "apif:810183", "apif:1035174", "apif:1316546", "apif:1316548", "apif:1377654",
        "apif:1649492", "jc:2042845", "apif:1649504", "fd:USA:20261129:portland-timbers:fc-dallas"]
assert len(want) == 16
print("16 行里已经在库里的", [w for w in want if w in ids])
import collections
print(collections.Counter(i.split(":")[0] for i in ids).most_common())
