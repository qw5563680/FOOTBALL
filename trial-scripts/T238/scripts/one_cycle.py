"""补采日志：打出某一遍存档从「publish_rows 开始」到推完之间的每一行（截短），看时间花在哪一段。只读。
用法 one_cycle.py <日志> <第几遍，从 1 数>"""
import re, sys, datetime as dt
want = int(sys.argv[2]); n = 0; on = False; out = []
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    m = re.match(r"^(\d{4}-\d\d-\d\dT(\d\d):(\d\d:\d\d))\.\d+Z (.*)$", line.rstrip("\n"))
    if not m: continue
    b = m.group(4)
    if "publish_rows 开始" in b:
        n += 1; on = (n == want)
    if on:
        hh = (int(m.group(2)) + 8) % 24
        out.append(f"{hh:02d}:{m.group(3)} {b[:150]}")
        if re.search(r"\s[0-9a-f]{7,}\.\.[0-9a-f]{7,}\s+\S+ -> data/football-feeds", b):
            break
print("行数", len(out))
for l in out[:70]: print(l)
if len(out) > 70: print("……省略", len(out) - 70, "行")
