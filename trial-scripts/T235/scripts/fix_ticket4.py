"""T235 三处小字（审查窗口看第二版时指出一处，Claude 通读时另找到两处）。用法：fix_ticket4.py <仓库根目录>"""
import sys
from pathlib import Path

path = Path(sys.argv[1]) / "docs/tasks/T235-five-small-fixes.md"
t = path.read_text(encoding="utf-8")
n = t.count("\n")
for old, new in [
    (
        "4. 每读一次往 `sfc/draws-check.jsonl` 追加一行，老行不改；",
        "4. 每读全一次往 `sfc/draws-check.jsonl` 追加一行（没读全的不写行，见第 6 条），老行不改；",
    ),
    ("（#534 头 `7bbf94e1`、#532 头 `e9d17808`、#498 头 `1a530b3e`）", "（#534 头 `108b6a23`、#532 头 `e9d17808`、#498 头 `1a530b3e`）"),
    (
        "1. 周五（北京时间）出日报时：这一班带的成绩单是当天的、通过现成那一套校验，照旧用带的那一份；没带，或者带的不是当天的（周五手动补出以前某一周的成绩单时，带的是旧的那张：",
        "1. 周五（北京时间）出日报时：这一班带的成绩单通过现成那一套校验（是当天的、文件对得上），照旧用带的那一份；没带，或者带的那份没过校验（最常见的是带的不是当天的——周五手动补出以前某一周的成绩单时，带的是旧的那张：",
    ),
]:
    assert t.count(old) == 1, (t.count(old), old[:30])
    t = t.replace(old, new)
assert t.count("\n") == n
path.write_text(t, encoding="utf-8")
print("行数", n)
