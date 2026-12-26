"""把 T238 新单、T225 的「补充二」、T237 第 249 行的一处小改写进 claude/tickets-vu4wzz 的工作树。内存里改完、断言都过才写。
用法 build539.py <工作树> <T238 草稿> <T225-1 草稿>"""
import sys, re, pathlib
wt = pathlib.Path(sys.argv[1]); t238 = open(sys.argv[2], encoding="utf-8").read(); b2 = open(sys.argv[3], encoding="utf-8").read()
def parity(text, name):
    bad = [i + 1 for i, l in enumerate(text.split("\n")) if re.sub(r"`[^`]*`", "", l).count("**") % 2]
    assert not bad, (name, bad)
    assert "\t" not in text and "\r" not in text, name
# 1. T238
p238 = wt / "docs/tasks/T238-tail-save-cadence.md"; assert not p238.exists()
t238 = t238.rstrip("\n") + "\n"; assert t238.startswith("# T238 "); parity(t238, "T238")
# 2. T225 补充二
p225 = wt / "docs/tasks/T225-official-standings.md"; old225 = p225.read_text(encoding="utf-8")
assert old225.endswith("脚本随后交核对窗口。\n") and "补充二" not in old225
head_old = "## 补充二：T225-1 写全（探路样本 12-26 回来；任务表第 9 件）"
assert b2.count(head_old) == 1 and b2.startswith("\n" + head_old)
b2 = b2.replace(head_old, "## 补充二（2026-12-26）：T225-1 写全（探路样本回来了；任务表第 9 件）\n\n本单第二次补；第一次是上面的「补正一」。")
new225 = old225 + b2.rstrip("\n") + "\n"; parity(new225, "T225")
# 3. T237 第 249 行
p237 = wt / "docs/tasks/T237-team-names-all-at-once.md"; old237 = p237.read_text(encoding="utf-8")
a = "还没开工的 T210-4、T218-1、T225-1、T226、T231 也改 `apif_ingest.py`"
assert old237.count(a) == 1
new237 = old237.replace(a, "还没开工的 T210-4、T218-1、T226、T231 也改 `apif_ingest.py`"); parity(new237, "T237")
p238.write_text(t238, encoding="utf-8"); p225.write_text(new225, encoding="utf-8"); p237.write_text(new237, encoding="utf-8")
print("T238", len(t238), "字；T225", len(old225), "→", len(new225), "字，", len(new225.split("\n")) - 1, "行；T237 改 1 处")
