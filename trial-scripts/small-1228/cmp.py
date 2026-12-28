import json, sys
from zucai.sfc_draws import _compare
from zucai.sfc_draws_pages import inspect_page
row = json.loads(open(sys.argv[1], encoding="utf-8").readline())
rec = inspect_page(open(sys.argv[2], "rb").read(), "https://kaijiang.500.com/shtml/sfc/26141.shtml", "kaijiang.500.com")["records"][0]
rec["对阵"] = []
v = _compare(row, rec, {})
for k, x in v["fields"].items(): print(k, x)
print([ (m["seq"], m.get("home"), m.get("away")) for m in row["matches"]][12])
