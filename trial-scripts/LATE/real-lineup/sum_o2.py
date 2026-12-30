"""临场量数汇总：try_o.py 开了口子的一趟（d、d全、e：两个候选都「不再多拉一遍」），和没开口子的底数（T269 那两趟：d14.jsonl 的 d、d全，f14.jsonl 的 e）逐场对上比。
差＝知道真首发 减 现在的做法，负数＝知道真首发更准；范围按周整块重抽 2,000 次（种子 3301）。只用 2025-08 以前的比赛。
（sum_o2.py：按有没有缺阵名单分开看）用法：sum_o2.py <开口子的输出.jsonl> <d14.jsonl> <f14.jsonl>"""
import datetime as dt, json, math, sys
import numpy as np
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
based = {r["id"]: r for r in map(json.loads, open(sys.argv[2], encoding="utf-8"))}
basee = {r["id"]: r for r in map(json.loads, open(sys.argv[3], encoding="utf-8"))}
assert len({r["id"] for r in rows}) == len(rows)
rows = [r for r in rows if r["id"] in based and r["id"] in basee]
worst = 0.0
for r in rows:
    d, e = based[r["id"]], basee[r["id"]]
    worst = max(worst, max(abs(x - y) for x, y in zip(r["p"]["底"], d["p"]["底"])))
    r["base"] = {"d": d, "d全": d, "e": e}
print(f"{len(rows)} 场对上了；里面那一步的底（不走人员这条路）两趟逐场最多差 {worst:.2e}")
def week(r): d = dt.datetime.fromisoformat(r["at"]).date(); return d - dt.timedelta(days=d.weekday())
def val(r, what, k): return -math.log(max(1e-15, r["p"][k]["hda".index(r["real"])])) if what == "胜平负" else r[{"比分": "s", "总进球": "t"}[what]][k]
WHAT = ("胜平负", "比分", "总进球"); KEYS = ("d", "d全", "e")
def official(r): return sum(bool(side[0]) for side in r["x"])
def used(r): return sum(side[1] is not None for side in r["x"])
print("真首发拿到手的：两边都有", sum(official(r) == 2 for r in rows), "场，只一边", sum(official(r) == 1 for r in rows), "场，都没有", sum(official(r) == 0 for r in rows), "场")
print("人员那一格真有数的（首发实力差不是空的）：两边都有", sum(used(r) == 2 for r in rows), "场，只一边", sum(used(r) == 1 for r in rows), "场，都没有", sum(used(r) == 0 for r in rows), "场")
def show(name, part):
    if len(part) < 20: print(f"【{name}】只有 {len(part)} 场"); return
    weeks = sorted({week(r) for r in part}); at = {w: i for i, w in enumerate(weeks)}
    idx = np.array([at[week(r)] for r in part]); draws = np.random.default_rng(3301).integers(0, len(weeks), size=(2000, len(weeks))); cnt = np.bincount(idx, minlength=len(weeks))
    print(f"【{name}】{len(part)} 场，{len(weeks)} 周")
    for k in KEYS:
        line = f"  {k}：知道真首发 减 现在："
        for w in WHAT:
            diff = np.array([val(r, w, k) - val(r["base"][k], w, k) for r in part]); d = np.bincount(idx, weights=diff, minlength=len(weeks)); b = d[draws].sum(1) / np.maximum(cnt[draws].sum(1), 1)
            line += f" {w} {diff.mean():+.4f} [{np.quantile(b, .025):+.4f}, {np.quantile(b, .975):+.4f}]"
            if w == "比分": line += f" {int(sum((d / np.maximum(cnt, 1)) < 0))}/{len(weeks)} 周"
        move = np.mean([max(abs(x - y) for x, y in zip(r["p"][k], r["base"][k]["p"][k])) for r in part]) * 100
        print(line + f"；胜平负三个数平均动 {move:.2f} 个点")
def listed(r): return sum(side[4] is not None for side in r["x"])
print("有缺阵名单人数的：两边都有", sum(listed(r) == 2 for r in rows), "场，只一边", sum(listed(r) == 1 for r in rows), "场，都没有", sum(listed(r) == 0 for r in rows), "场")
show("两边都有缺阵名单的", [r for r in rows if listed(r) == 2])
show("至少一边有缺阵名单的", [r for r in rows if listed(r) >= 1])
show("两边都没有缺阵名单的", [r for r in rows if listed(r) == 0])
show("两边都没有缺阵名单、真首发两边都有数的", [r for r in rows if listed(r) == 0 and used(r) == 2])
