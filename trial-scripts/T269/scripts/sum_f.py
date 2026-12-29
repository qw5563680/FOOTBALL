"""T269：try_f.py 那一趟（a、b、e、f：e＝a 出预测不拉；f＝b 的底改用里层拉开以后的数、上面不再拉）汇总，并和 try_d.py 那一趟的 d 逐场对上比。
差＝前者减后者，负数＝前者更准；范围按周整块重抽 2,000 次（种子 3301）。用法：sum_f.py <f 的输出.jsonl> <d 的输出.jsonl>"""
import datetime as dt, json, math, sys
import numpy as np
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
other = {r["id"]: r for r in map(json.loads, open(sys.argv[2], encoding="utf-8"))}
assert len({r["id"] for r in rows}) == len(rows) and {r["id"] for r in rows} == set(other)
worst = 0.0
for r in rows:
    o = other[r["id"]]
    for k in ("底", "b", "b全"):
        worst = max(worst, max(abs(x - y) for x, y in zip(r["p"][k], o["p"][k])), abs(r["s"][k] - o["s"][k]), abs(r["t"][k] - o["t"][k]))
    for k in ("d", "d全"):
        r["p"][k], r["s"][k], r["t"][k] = o["p"][k], o["s"][k], o["t"][k]
print("两趟里都有的 底、b、b全，逐场最多差", f"{worst:.2e}")
def week(r): d = dt.datetime.fromisoformat(r["at"]).date(); return d - dt.timedelta(days=d.weekday())
def val(r, what, k): return -math.log(max(1e-15, r["p"][k]["hda".index(r["real"])])) if what == "胜平负" else r[{"比分": "s", "总进球": "t"}[what]][k]
WHAT = ("胜平负", "比分", "总进球")
KEYS = ("底", "a", "b", "d", "e", "f", "a全", "b全", "d全", "e全", "f全")
PAIRS = (("f", "d"), ("f全", "d全"), ("f", "b"), ("f全", "b全"), ("d", "b"), ("d全", "b全"), ("e", "a"), ("e全", "a全"), ("e", "d"), ("e全", "d全"), ("f全", "f"), ("d全", "d"), ("f", "底"), ("d", "底"), ("e", "底"))
def show(name, part):
    if len(part) < 20: print(f"【{name}】只有 {len(part)} 场"); return
    weeks = sorted({week(r) for r in part}); at = {w: i for i, w in enumerate(weeks)}
    idx = np.array([at[week(r)] for r in part]); draws = np.random.default_rng(3301).integers(0, len(weeks), size=(2000, len(weeks))); cnt = np.bincount(idx, minlength=len(weeks))
    print(f"【{name}】{len(part)} 场，{len(weeks)} 周")
    print("  各自的平均：", {k: " / ".join(f"{np.mean([val(r, w, k) for r in part]):.4f}" for w in WHAT) for k in KEYS})
    print("  平均主胜：", {k: round(float(np.mean([r['p'][k][0] for r in part])) * 100, 1) for k in KEYS}, "真的", round(sum(r['real'] == 'h' for r in part) / len(part) * 100, 1))
    for new, old in PAIRS:
        line = f"  {new} 减 {old}："
        for w in WHAT:
            diff = np.array([val(r, w, new) - val(r, w, old) for r in part]); d = np.bincount(idx, weights=diff, minlength=len(weeks)); b = d[draws].sum(1) / np.maximum(cnt[draws].sum(1), 1)
            line += f" {w} {diff.mean():+.4f} [{np.quantile(b, .025):+.4f}, {np.quantile(b, .975):+.4f}]"
            if w == "胜平负": better = int(sum((d / np.maximum(cnt, 1)) < 0)); line += f" {better}/{len(weeks)} 周"
        print(line)
show("全部", rows); show("联赛", [r for r in rows if r["group"] == "league"]); show("五大联赛", [r for r in rows if r["league"] in {"英超", "西甲", "意甲", "德甲", "法甲"}]); show("非联赛", [r for r in rows if r["group"] != "league"])
