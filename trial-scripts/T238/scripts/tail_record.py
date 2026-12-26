"""读存档清单里补采那一条记录（collection.stats_tail）：小的键值原样打，大的只打键名和大小。只读。用法 tail_record.py <feed_manifest.json>"""
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
t = m["collection"]["stats_tail"]
for k, v in t.items():
    s = json.dumps(v, ensure_ascii=False)
    if len(s) <= 420: print(k, "=", s)
    else: print(k, ": 大", len(s), "字；键", list(v.keys())[:14] if isinstance(v, dict) else type(v).__name__)
