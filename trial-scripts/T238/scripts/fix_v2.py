"""T238 草稿 v1 → v2：几处说过头或没核实的话改掉。用法 fix_v2.py <v1> <v2>"""
import sys, re
s = open(sys.argv[1], encoding="utf-8").read()
def rep1(a, b):
    global s
    assert s.count(a) == 1, (s.count(a), a[:40])
    s = s.replace(a, b)
rep1("`tests/test_t174_people_checkpoints.py`（要是它钉着 50）、`docs/ARCHITECTURE.md` 第 1225 行、`docs/DATA_SOURCES.md` 第 1445 行附近。",
     "`tests/test_t174_people_checkpoints.py`（要是它靠着 50 这个数）、`docs/ARCHITECTURE.md` 第 1225 行。`docs/DATA_SOURCES.md` 第 1445 行写的是「每 50 次检查发现写队列需要让路」，照范围第 2 条还成立，不用改。")
rep1("`publish_people_rows`（`stats_people_rows.py` 第 180–245 行：三张人员表每遍整张重新压一遍，变了的整张重传，传之前把上一份下回来核）",
     "`publish_people_rows`（`stats_people_rows.py` 第 180–245 行：人员那几张表每遍整张重新压一遍，变了的整张重传，传之前把上一份下回来核）")
rep1("6. **文档**：`docs/ARCHITECTURE.md` 第 1225 行「每 50 次请求或约 15 分钟」、`docs/DATA_SOURCES.md` 第 1445 行附近，照新规矩改。",
     "6. **文档**：`docs/ARCHITECTURE.md` 第 1225 行「每 50 次请求或约 15 分钟」照新规矩改。")
rep1("人员三张表还是整张重压", "人员那几张表还是整张重压")
rep1("第 193 次是 149 分钟问了 749 次，约每小时 300 次；目标每小时 900 次以上。",
     "第 193 次收集那一步 171 分钟问了 750 次，约每小时 260 次；目标：整次补采平均每小时 800 次以上（照日志里的间隔估，15 分钟能问 375–390 次，后面跟一遍不重写技术行包的存档）。")
rep1("不比现在久（第 193 次：排上以后约 16 分钟才开始，其中一遍是白存的）。",
     "不比现在久（第 193 次，审查窗口的数：探测 08:00:17 排上、08:16:21 才开始，其中一遍是白存的）。")
rep1("人员表按表分包），另出单。", "人员表按表分包），另出单。")
bad = [i + 1 for i, l in enumerate(s.split("\n")) if re.sub(r"`[^`]*`", "", l).count("**") % 2]
assert not bad, bad
open(sys.argv[2], "w", encoding="utf-8").write(s)
print(len(s), "字", s.count("\n"), "行")
