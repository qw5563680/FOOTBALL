# 第二批改正（每处必须正好出现一次）。用法：fix2.py <单子>
import sys
from pathlib import Path

p = Path(sys.argv[1])
t = p.read_text(encoding="utf-8")
pairs = [
    ("一共 14 处。伤停同理：整份目录里还没开始的赛季 22 个，伤停全是「不给」。",
     "一共 14 处。伤停这一样，这份目录里找不到现成的例子（还没开始的 22 个赛季伤停都是「不给」，可它们上一季也是「不给」），所以新一季刚开始时伤停开关会不会晚开，没有证实，只能照另外四样推。"),
    ("   - 另起一个常量「每一季都问伤停」＝ 原来 11 项 + 欧冠（2）、欧罗巴（3）、俄超（235），只在 `unsupported_reason` 判伤停时用。",
     "   - 另起一个常量「每一季都问伤停」＝ 原来 11 项 + 欧冠（2）、欧罗巴（3）、俄超（235），只在 `unsupported_reason` 判伤停时用。这是保底：开关要是一开季就开着，名单什么也不改；要是晚开，名单保证不断档。这 3 项现在每天各问 1 次，请求数不变。"),
]
for old, new in pairs:
    n = t.count(old)
    assert n == 1, (n, old[:40])
    t = t.replace(old, new)
p.write_text(t, encoding="utf-8")
print("ok", len(pairs))
