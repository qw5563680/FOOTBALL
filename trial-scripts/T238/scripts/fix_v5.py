"""T238 草稿 v4 → v5：通读以后的四处小修。用法 fix_v5.py <v4> <v5>"""
import sys, re
s = open(sys.argv[1], encoding="utf-8").read()
def rep1(a, b):
    global s
    assert s.count(a) == 1, (s.count(a), a[:40])
    s = s.replace(a, b)
rep1("- 对照第 184 次：后面 3 遍只有人员页，日志里没有 `publish_rows`，每遍推的是「5 files changed」。",
     "- 对照第 184 次：后面 3 遍日志里没有 `publish_rows`，第 5、6 遍推的是「5 files changed」，第 7 遍（收尾）是「2 files changed, 6 insertions(+), 5 deletions(-)」。")
rep1("上一遍存完以后一次请求也没发、别的也没变（没有新下载、没有复查改动、没有待重连的伤停、没有待写的半场记号）：",
     "上一遍存完以后一次请求也没发、别的也没变（没有新下载的文件、没有复查改动、没有待重连的伤停、没有待处理的上下半场复查——以 `save_archive` 里现在判「要不要写」的那几样为准）：")
rep1("和第 184 次（119 分钟 276 次请求、4 遍）对着写。", "和第 184 次（119 分钟 276 次请求、存了 7 遍、其中 4 遍重写了技术行包）对着写。")
rep1("   - `docs/ARCHITECTURE.md` 几乎每张带程序的单都改：后交审的先把主干并进来。",
     "   - `docs/ARCHITECTURE.md`、`README.md` 几乎每张带程序的单都改（T225-1 也在这两个文件里各加几行）：同一个文件不同段，后交审的先把主干并进来。")
bad = [i + 1 for i, l in enumerate(s.split("\n")) if re.sub(r"`[^`]*`", "", l).count("**") % 2]
assert not bad, bad
open(sys.argv[2], "w", encoding="utf-8").write(s)
print(len(s), "字", len(s.split("\n")), "行")
