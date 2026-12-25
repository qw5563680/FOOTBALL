# 把 T218-1 草稿里没核实的那个日子换成表里自己的日子。每处替换要求原文正好出现一次。
import sys
from pathlib import Path

p = Path(sys.argv[1])
t = p.read_text(encoding="utf-8")
for old, new in (
    ("头一批是 2027 年 2 月中的欧冠、欧罗巴淘汰赛。", "头一批是 2027 年 2 月的欧冠、欧罗巴淘汰赛（哪一天开打没核实）。"),
    ("要在 2027-02-16（欧冠淘汰赛头一场）以前随本单合并并确认；记进任务表 #228。", "要在 2027-01-28 以前随本单合并并确认（表里欧冠这一季到 01-27 为止；淘汰赛 2 月开打，哪一天没核实）；记进任务表 #228。"),
):
    assert t.count(old) == 1, old
    t = t.replace(old, new)
p.write_text(t, encoding="utf-8")
print("ok")
