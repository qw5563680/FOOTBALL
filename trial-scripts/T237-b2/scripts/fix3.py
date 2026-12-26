"""T237 补充二推上去以后照审查窗口 12-26 09:36 指出的改两处，脚本一句跟着改。先在内存里改完、断言过了才写。
用法 fix3.py <任务单> <写到哪>"""
import re, sys
s = open(sys.argv[1], encoding="utf-8").read()
def rep1(a, b):
    global s
    assert s.count(a) == 1, (s.count(a), a[:30]); s = s.replace(a, b)
rep1("重试那一步自己的上限是 20 分钟，上一班合计 371 秒（审查窗口的数）。", "重试那一步自己的上限是 20 分钟；上一班（第 193 次补采）试了 23 页、127 秒（Claude 在按页那张表上数的；表里 48 行合计 371 秒，是 4 班加起来的），审查窗口放宽以后在副本上重试 13 页用了 87 秒。")
rep1("  - 重试：主干上有目标的页全记「身份没变」；PR 头上有目标的页都重试一遍，用时在 20 分钟上限里。", "  - 重试：主干上几页试、几页跳，照实贴（新存档要是在那几场前后三小时里多了比赛，主干自己也会试几页，不算错）；PR 头上有目标的页都重试一遍，用时在 20 分钟上限里。")
rep1("Claude 数数用的 7 份（`blocked.py`、`stuck.py`、`unmarked.py`、`jc_side.py`、`review_reasons.py`、`revoked.py`、`union_cov.py`），", "Claude 数数用的 8 份（`blocked.py`、`stuck.py`、`unmarked.py`、`jc_side.py`、`review_reasons.py`、`revoked.py`、`union_cov.py`、`retry_pages.py`），")
for i, l in enumerate(s.split("\n"), 1):
    t = re.sub(r"`[^`]*`", "", l)
    assert t.count("**") % 2 == 0 and l.count("`") % 2 == 0 and l == l.rstrip() and "\t" not in l, i
open(sys.argv[2], "w", encoding="utf-8").write(s); print("行", s.count("\n"), "字", len(s))
