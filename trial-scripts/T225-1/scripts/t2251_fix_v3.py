"""T225 补充二草稿 v2 → v3：撞文件那一小节照实改（T218-1 改的是另一个工作流文件，不碰本单的文件）。内存里改完才写。
用法 fix_v3.py <v2> <v3>"""
import re, sys
s = open(sys.argv[1], encoding="utf-8").read()
def rep1(a, b):
    global s
    assert s.count(a) == 1, (s.count(a), a[:40]); s = s.replace(a, b)
rep1("""  - T218-1：也改工作流文件和 `cloud_feeds.py`（第 739 行一带）。**T225-1 排在 T218-1 合并以后开工。**
""", """  - `football-feeds.yml`：开着的 PR 和写好没开工的单子现在都不改它。T218-1 改的是另一个工作流文件（`football-pregame-lineups.yml`），T197 补正一写明不改工作流。
  - `cloud_feeds.py`：T237-2 也要往存档白名单里加文件，#388 也改它；T237 第 250 行已经写了「后交审的先把主干并进来」，本单照办。本单只在第 143、815 行一带加两个文件名。
  - T218-1：改采比赛、存轮次那一批文件，不碰本单要改的。它合并以后轮次文件换成第 2 版，体检和本单读轮次走的是同一个函数，跟着就对了，不用等它。
""")
rep1("""  - #498（T212）：只改 `predict/goal_pricing/` 下另外几个文件，不碰本单要改的。
""", """  - #498（T212）：只改 `predict/goal_pricing/` 下另外几个文件，不碰本单要改的。
- **开工**：所有者发「做 T225-1」以后就能开，不用等上面哪一张；和它们互不影响（不改同一段、不靠它们没合并的改动、不等它们的验收）。
""")
for i, l in enumerate(s.split("\n"), 1):
    assert re.sub(r"`[^`]*`", "", l).count("**") % 2 == 0, i
    assert l.count("`") % 2 == 0, i
assert "T218-1 合并以后开工" not in s and "\t" not in s
open(sys.argv[2], "w", encoding="utf-8").write(s)
print(len(s), "字", len(s.split("\n")), "行")
