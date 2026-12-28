"""500 网开奖页读出来是什么（断网、只读）。用法：look.py <附件 zip>"""
import json, sys, zipfile
from zucai.sfc_draws_pages import inspect_page, complete, FIELDS
z = zipfile.ZipFile(sys.argv[1])
for n in z.namelist():
    if "/check_" in n and n.endswith(".html"):
        meta = json.loads(z.read(n + ".meta.json")); raw = z.read(n)
        p = inspect_page(raw, meta.get("url") or meta.get("source_url") or "", "kaijiang.500.com")
        print(n[-60:], meta.get("url") or list(meta), p.get("result"), "记录", len(p.get("records", [])))
        for r in p.get("records", [])[:2]:
            print("  期号", r.get("期号"), "齐", complete(r), "空的", [k for k in FIELDS if not r.get(k)])
            print("  ", {k: v for k, v in r.items() if k != "对阵"})
            for row in r["对阵"]: print("    ", row)
