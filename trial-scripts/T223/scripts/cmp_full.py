"""比两份整套测试的输出：最后一行汇总、不过和出错的测试清单的差别。用法：cmp_full.py <试改版输出> <主干输出>"""
import re, sys
def read(p):
    t = open(p, encoding="utf-8", errors="replace").read().split("\n")
    bad = {}
    for l in t:
        m = re.match(r"^(FAILED|ERROR) (\S+)", l)
        if m: bad[m.group(2)] = m.group(1)
    summ = [l for l in t if re.search(r"\d+ (passed|failed|error)", l) and " in " in l]
    ex = [l for l in t if l.startswith("exit ")]
    return bad, (summ[-1] if summ else "没有汇总行"), (ex[-1] if ex else "没有 exit 行")
a, sa, ea = read(sys.argv[1]); b, sb, eb = read(sys.argv[2])
print("试改版", sa.strip("= "), ea); print("主干  ", sb.strip("= "), eb)
print("试改版不过或出错", len(a), "主干", len(b), "两边都有", len(set(a) & set(b)))
for name in sorted(set(a) - set(b)): print("只在试改版：", a[name], name)
for name in sorted(set(b) - set(a)): print("只在主干：", b[name], name)
for name in sorted(set(a) & set(b)):
    if a[name] != b[name]: print("两边不一样：", name, a[name], b[name])
print("ok")
