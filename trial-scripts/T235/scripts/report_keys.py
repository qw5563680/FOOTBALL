"""T235 写单时试做：用程序自己的 report() 在线上开奖记录的副本上出报告，只打印和 C51、C52 有关的几个数。断网；在副本上跑（report 可能写状态文件）。
用法：report_keys.py <数据分支副本的根目录>
"""

import collections
import sys

import zucai.sfc_draws as d

r = d.report(sys.argv[1])
kinds = collections.Counter()
for key, items in r["自检差异"].items():
    for item in items:
        kinds["第 N 场比分" if item.endswith("场比分") else "第 N 场场序或赛果" if "场序或赛果" in item else item] += 1
print("总期数", r["总期数"], "｜自检不一致期数", r["自检不一致期数"], "｜自检差异各类", dict(kinds))
print("500网核对期数", r["500网核对期数"], "｜500网不一致期数", r["500网不一致期数"], "｜500网差异", {k: list(v) for k, v in r["500网差异"].items()}, "｜500网重读次数", r.get("500网重读次数", "（没有这个键）"))
