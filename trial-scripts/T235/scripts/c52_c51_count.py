"""T235 写单时试做：C52（比分写法）、C51（500 网对照）在线上开奖记录上的数。
用主干程序自己的函数（zucai.sfc_draws.read_draws / _self_check / _lines），只读、断网。
用法：c52_c51_count.py <数据分支副本的根目录（里面有 sfc/）> <out.json>
"""

import collections
import json
import re
import sys

import zucai.sfc_draws as d

root, out = sys.argv[1], sys.argv[2]
rows = d.read_draws(root)
OLD = r"(\d+):(\d+)"
NEW = r"(\d+)[:：-](\d+)"


class _Re:
    """只把第 782 行那一个写法换掉，别的照旧交给标准库。"""

    def __init__(self, new):
        self.new = new

    def __getattr__(self, name):
        return getattr(re, name)

    def fullmatch(self, pattern, text, *args):
        return re.fullmatch(self.new if pattern == OLD else pattern, text, *args)


def score_failures():
    found = {}
    for key, row in sorted(rows.items()):
        for item in d._self_check(row):
            if item.endswith("场比分"):
                index = int(item.split()[1])
                game = row["matches"][index - 1]
                found[(key, index)] = (game["score"], game["result"])
    return found


shapes = collections.Counter()
for row in rows.values():
    for game in row["matches"] or []:
        score = game["score"]
        shapes[re.sub(r"\d+", "9", score) if isinstance(score, str) else repr(score)] += 1

before = score_failures()
d.re = _Re(NEW)
after = score_failures()
d.re = re
fixed = sorted(set(before) - set(after))
assert set(after) <= set(before)

checks = d._lines(d._Archive(root).folder / "draws-check.jsonl")
per_issue = collections.defaultdict(list)
for row in checks:
    per_issue[row["issue_no"]].append(row)
bad = {}
for key, items in per_issue.items():
    last = items[-1]
    fields = {k: v for k, v in last["fields"].items() if v["status"] == "不一致"}
    if fields:
        bad[key] = {"captured_at_utc": last.get("captured_at_utc"), "draw_date": rows[key]["draw_date"], "fields": fields}

result = {
    "总期数": len(rows),
    "比分写法各多少场": dict(shapes.most_common()),
    "改前「第 N 场比分」": len(before),
    "改后「第 N 场比分」": len(after),
    "改好的": [[k, i, *before[(k, i)]] for k, i in fixed],
    "改后还剩的按期": dict(sorted(collections.Counter(k for k, _ in after).items())),
    "改后还剩的": [[k, i, *after[(k, i)]] for k, i in sorted(after)],
    "500网对照行数": len(checks),
    "500网对照期数": len(per_issue),
    "一期多行的": {k: len(v) for k, v in per_issue.items() if len(v) > 1},
    "最后一行有不一致的": bad,
}
json.dump(result, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("总期数", result["总期数"])
print("写法", result["比分写法各多少场"])
print("比分自查 改前", len(before), "改后", len(after), "改好", len(fixed))
print("改好的期", dict(collections.Counter(k for k, _ in fixed)))
print("还剩的期数", len(result["改后还剩的按期"]), "期：", " ".join(result["改后还剩的按期"]))
print("500 网：行", len(checks), "期", len(per_issue), "一期多行", result["一期多行的"])
for key, item in bad.items():
    print("不一致", key, item["draw_date"], item["captured_at_utc"], {k: (v["official"], v["check"]) for k, v in item["fields"].items()})
