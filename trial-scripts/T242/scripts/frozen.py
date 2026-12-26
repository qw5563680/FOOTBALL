"""31 份冻结报告：几期 14 场都有概率、几期有 14 场复式、几期有任九复式、赶没赶上停售。只读。用法 frozen.py <目录>"""
import sys, json, pathlib, collections
d = pathlib.Path(sys.argv[1])
full = []; combo14 = []; nine = []; late = []; miss = collections.Counter(); keys = collections.Counter()
for p in sorted(d.glob("sfc_*.json")):
    r = json.load(open(p, encoding="utf-8")); iss = p.stem[4:]
    rows = r.get("rows") or []
    have = sum(1 for x in rows if x.get("probabilities"))
    c = r.get("combo")
    pn = r.get("pick_nine") or r.get("pick_nine_combo") or r.get("pick_nine_plan")
    keys.update(k for k in r if "nine" in k or "combo" in k or "sale" in k)
    st = r.get("sale_state")
    if have == 14: full.append(iss)
    if c: combo14.append((iss, have, c.get("lines"), c.get("max_lines"), c.get("missing_forced_three")))
    if pn: nine.append(iss)
    if st != "published_before_deadline": late.append((iss, st))
    miss[14 - have] += 1
print("份数", len(list(d.glob("sfc_*.json"))))
print("14 场都有概率的期", len(full), full)
print("有 14 场复式的期", len(combo14)); print("  ", combo14)
print("带任九键的期", len(nine), nine)
print("没赶上停售的", late)
print("缺概率场数的分布", dict(sorted(miss.items())))
print("相关的键", dict(keys))
