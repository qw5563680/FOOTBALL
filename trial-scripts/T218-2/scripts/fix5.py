# 第五批改正（每处必须正好出现一次）。用法：fix5.py <单子>
import sys
from pathlib import Path

p = Path(sys.argv[1])
t = p.read_text(encoding="utf-8")
pairs = [
    ("「今天要刷新几季」「要重新探测目录几项」用程序自己的",
     "「今天要刷新几季」和小结里那份名单几项，用程序自己的"),
    ("`catalogue_scopes`（第 88–135 行）整个报错",
     "`catalogue_scopes`（第 88 行起，报错在第 127 行）整个报错"),
    ("`refresh_before_stats`（第 543–573 行）把错吞掉",
     "`refresh_before_stats`（第 543–572 行，第 569–570 行）把错吞掉"),
    ("12 样文件（第 80–92 行）", "12 样文件（第 81–92 行）"),
    ("数据分支上另一份 `43539439430-1` 是同一份回答。",
     "数据分支上另一份 `43539439430-1` 和它逐字节相同。"),
]
for old, new in pairs:
    n = t.count(old)
    assert n == 1, (n, old[:40])
    t = t.replace(old, new)
p.write_text(t, encoding="utf-8")
print("ok", len(pairs))
