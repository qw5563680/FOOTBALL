"""T235 写单时试做：C63 在线上真的周成绩单上试。用试改副本里的 current_card 和主干就有的 digest_card。只读、断网。
用法：c63_real.py <数据分支副本的根目录（里面有 scoreboard/weekly/）>
"""

import sys
from datetime import date

from zucai.scoreboard.weekly import current_card, digest_card

root = sys.argv[1]
for day in (date(2026, 12, 25), date(2026, 12, 18), date(2026, 12, 11), date(2026, 12, 4), date(2026, 12, 24)):
    path = current_card(root, day)
    print(day, ["一", "二", "三", "四", "五", "六", "日"][day.weekday()], "存档里当天的成绩单：", path, "｜日报写不写那一行：", bool(path and digest_card(root, path, day)))
