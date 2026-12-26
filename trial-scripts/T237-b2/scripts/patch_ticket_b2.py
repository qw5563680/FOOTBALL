"""把补充二（T237-6）放进 T237 任务单：正文加 10 处指路，文末加补充二全文。先在内存里改完、全部断言过了才写。
用法 patch_ticket_b2.py <任务单> <补充二那一节> <写到哪>"""
import re, sys
src, sec, out = sys.argv[1:4]
s = open(src, encoding="utf-8").read(); section = open(sec, encoding="utf-8").read()
def rep1(a, b):
    global s
    assert s.count(a) == 1, (s.count(a), a[:30]); s = s.replace(a, b)
def sec1(a, b):
    global section
    assert section.count(a) == 1, (section.count(a), a[:30]); section = section.replace(a, b)
sec1("（脚本目录里的 `old_bindings.diff`；没带国别那一道", "（脚本目录里的 `relax.diff`；没带国别那一道")
sec1("Codex 补上——它照三关回头看过，319 个国别都过）", "Codex 补上——它拿并队用的 `legacy_reuse_reason` 把 319 个逐个跑过，全过，今天的结果不变）")
sec1("审查窗口的改法和重放脚本另放一个子目录，写明是它的。", "审查窗口的改法 `relax.diff` 和重放脚本 `retry25.py` 放在同一目录的 `review-window/` 下，是它私人试用的，Claude 对过 SHA-256、读过，没有运行。")
rep1("- 这张单分六部分：第一、二、四部分是 Codex 的活，", "- 这张单分七部分（第六部分 T237-6 是 12-26 加的，全文在文末补充二）：第一、二、四、六部分是 Codex 的活，")
a = "| T237-5 | 都并完以后的整库验收，往后 7 天每天盯 | 核对窗口派运行、盯；Claude 验收 | 回执贴在数据 PR 上，总表贴 #228 |\n"
rep1(a, a + "| T237-6 | 程序：老绑定入库照并队的规矩认，挡在库外的杯赛比赛补进来（任务表第 25 件；全文见文末补充二） | Codex | 分支 `codex/T237-6-old-bindings`，一个小 PR，先交；合并后跑一班整条链确认，可以整个退回 |\n")
a = "- **顺序**：T237-0 先做（别的部分的数都从它来）。"
rep1(a, a + "12-26 加：T237-6 是小 PR，不等别的部分，先交（要赶在 2027-01-06 以前，见补充二第 4 条）；T237-1 杯赛那个 PR 从 T237-6 合并以后的主干开分支。")
rep1("T237-1 第 5 件的小 PR、T237-2、T237-4 合并后只跑整条链确认，不并队。", "T237-1 第 5 件的小 PR、T237-2、T237-4、T237-6 合并后只跑整条链确认，不并队。")
a = "（补充一第 2 条）；第 5 件那个小 PR 不等。\n"
rep1(a, "（补充一第 2 条）；第 5 件那个小 PR 不等。12-26 又加：杯赛那个 PR 也等 T237-6 合并（都改 `resolve` 第 155–172 行这一段和 `identity_clubs.py`，见补充二第 2 条）。\n")
a = "- 两次都做完，做戊里的整库验收和往后 7 天的每天盯。\n"
rep1(a, a + "\n### T237-6 程序：老绑定入库照并队的规矩认（Codex；小 PR，先交）\n\n- 12-26 加的，全文在文末「补充二」：现状、做什么、不做、撞文件、验收、日子都在那一节。\n")
a = "另读前两个写出来的清单。\n"
rep1(a, a + "   - T237-6（12-26 加）：见补充二第 2 条「撞文件」。\n")
a = "逐条在 PR 里列出改了哪几条、为什么。\n"
rep1(a, a + "- T237-6：见补充二第 3 条。\n")
rep1("列当天每场预测的变化。\n\n### 丁", "列当天每场预测的变化。\n- T237-6：见补充二第 3 条。\n\n### 丁")
a = "- 往后 7 天：每天的日报里「今天新增」的每一支都写了名字和原因；Claude 当天讲给所有者。\n"
rep1(a, a + "- T237-6 那 77 场逐场有着落（补充二第 3 条）。\n")
assert s.endswith("\n") and not s.endswith("\n\n") and section.startswith("\n## 补充二")
s = s + section
for i, l in enumerate(s.split("\n"), 1):
    t = re.sub(r"`[^`]*`", "", l)
    assert t.count("**") % 2 == 0, ("粗体不成对", i)
    assert l.count("`") % 2 == 0, ("反引号不成对", i)
    assert l == l.rstrip() and "\t" not in l, ("行尾空格或制表符", i)
assert "old_bindings" not in s and s.count("T237-6") >= 12
open(out, "w", encoding="utf-8").write(s)
print("行", s.count("\n"), "字", len(s), "T237-6 出现", s.count("T237-6"))
