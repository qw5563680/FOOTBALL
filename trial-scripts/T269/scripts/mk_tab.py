"""T269 附一的表：从 try_f.py、try_d.py 两趟的逐场输出做 Markdown 表。范围按周整块重抽 2,000 次（种子 3301），和 sum_f.py 同一套。
用法：mk_tab.py <f 的输出.jsonl> <d 的输出.jsonl>"""
import datetime as dt, json, math, sys
import numpy as np
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
other = {r["id"]: r for r in map(json.loads, open(sys.argv[2], encoding="utf-8"))}
assert len({r["id"] for r in rows}) == len(rows) and {r["id"] for r in rows} == set(other)
for r in rows:
    o = other[r["id"]]
    for k in ("底", "b", "b全"):
        assert max(abs(x - y) for x, y in zip(r["p"][k], o["p"][k])) < 1e-12 and abs(r["s"][k] - o["s"][k]) < 1e-12
    for k in ("d", "d全"):
        r["p"][k], r["s"][k], r["t"][k] = o["p"][k], o["s"][k], o["t"][k]
def week(r): d = dt.datetime.fromisoformat(r["at"]).date(); return d - dt.timedelta(days=d.weekday())
def val(r, what, k): return -math.log(max(1e-15, r["p"][k]["hda".index(r["real"])])) if what == "胜平负" else r[{"比分": "s", "总进球": "t"}[what]][k]
WHAT = ("胜平负", "比分", "总进球")
NAMES = {"d": "b 关掉", "e": "a 关掉", "f": "另一种改法", "b": "b 现在", "a": "a 现在", "底": "里面那一步", "d全": "b 关掉（全开）", "b全": "b 现在（全开）", "e全": "a 关掉（全开）", "a全": "a 现在（全开）", "f全": "另一种改法（全开）"}
PAIRS = (("d", "b"), ("d全", "b全"), ("e", "a"), ("e全", "a全"), ("f", "d"), ("f全", "d全"), ("e", "d"), ("e全", "d全"), ("d", "底"), ("e", "底"))
def table(name, part):
    weeks = sorted({week(r) for r in part}); at = {w: i for i, w in enumerate(weeks)}
    idx = np.array([at[week(r)] for r in part]); draws = np.random.default_rng(3301).integers(0, len(weeks), size=(2000, len(weeks))); cnt = np.bincount(idx, minlength=len(weeks))
    print(f"\n**{name}：{len(part):,} 场，{len(weeks)} 周**\n\n| 谁减谁 | 胜平负 | 比分 | 总进球 | 比分变准的周 |\n| --- | --- | --- | --- | --- |")
    for new, old in PAIRS:
        cells = []
        for w in WHAT:
            diff = np.array([val(r, w, new) - val(r, w, old) for r in part]); d = np.bincount(idx, weights=diff, minlength=len(weeks)); b = d[draws].sum(1) / np.maximum(cnt[draws].sum(1), 1)
            cells.append(f"{diff.mean():+.4f} [{np.quantile(b, .025):+.4f}, {np.quantile(b, .975):+.4f}]".replace("-", "−"))
            if w == "比分": better = f"{int(sum((d / np.maximum(cnt, 1)) < 0))}/{len(weeks)}"
        print(f"| {NAMES[new]} 减 {NAMES[old]} | " + " | ".join(cells) + f" | {better} |")
    print("\n平均主胜（百分点）：" + "、".join(f"{NAMES[k]} {np.mean([r['p'][k][0] for r in part]) * 100:.1f}" for k in ("底", "b", "d", "a", "e", "f")) + f"；真的 {sum(r['real'] == 'h' for r in part) / len(part) * 100:.1f}。")
table("全部", rows); table("五大联赛", [r for r in rows if r["league"] in {"英超", "西甲", "意甲", "德甲", "法甲"}])
