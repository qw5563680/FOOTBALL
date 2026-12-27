"""T246 写单时试改法用：把审查窗口试定的改法套到主干的 stats_direct.py 上，写出改好的文件。只做文字替换，不联网、不跑项目程序。
用法：python3 -I apply_fix.py <主干的 stats_direct.py> <输出文件>"""
import sys

s = open(sys.argv[1], encoding="utf-8").read()
old = '''        if (
            match is None
            or match.source != "apif"
            or not (
                match.status == "finished"
                or _pregame_row(row, match)
                or self._linked_finished(match)
            )
        ):
            raise ValueError("直连技术数据分片缺少接口来源的已完赛比赛")
'''
new = '''        # Status is checked once, when a row enters the database (validate_direct_row).
        # A saved row stays true after its match is voided, moved or loses its linked score.
        if match is None or match.source != "apif":
            raise ValueError("直连技术数据分片缺少接口来源的比赛")
'''
assert s.count(old) == 1
t = s.replace(old, new)
open(sys.argv[2], "w", encoding="utf-8").write(t)
print("改好；_pregame_row 还用", t.count("_pregame_row("), "处；_linked_finished 还用", t.count("_linked_finished("), "处")
