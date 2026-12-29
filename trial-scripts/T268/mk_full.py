"""把新模型那一趟（full1.jsonl、full1.log）写成单子附一里的一段和 @FOLD@。用法：mk_full.py <输出.jsonl> <日志> <出口.md> <出口_fold.txt>"""
import datetime as dt, json, math, re, statistics, sys
import numpy as np
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]; log = open(sys.argv[2], encoding="utf-8").read()
def week(r): d = dt.datetime.fromisoformat(r["at"]).date(); return d - dt.timedelta(days=d.weekday())
def loss(r, k): return -math.log(max(1e-15, r["p"][k]["hda".index(r["real"])]))
BIG = {"英超", "西甲", "意甲", "德甲", "法甲"}
PARTS = [("全部", lambda r: True), ("联赛", lambda r: r["group"] == "league"), ("其中五大联赛", lambda r: r["league"] in BIG), ("**国内杯赛**", lambda r: r["group"].startswith("杯")), ("其中两队都有联赛记录的", lambda r: r["group"] in ("杯·同联赛", "杯·不同联赛")), ("三个欧战", lambda r: r["group"] == "uefa"), ("国家队", lambda r: r["group"] == "national")]
def cell(part, kind, wide):
    weeks = sorted({week(r) for r in part}); at = {w: i for i, w in enumerate(weeks)}; idx = np.array([at[week(r)] for r in part])
    draws = np.random.default_rng(3301).integers(0, len(weeks), size=(2000, len(weeks))); cnt = np.bincount(idx, minlength=len(weeks)); out = []
    for a, b in ((np.array([loss(r, "两样" + kind) for r in part]), np.array([loss(r, "现在" + kind) for r in part])), (np.array([r["s"]["两样" + kind] for r in part]), np.array([r["s"]["现在" + kind] for r in part]))):
        d = np.bincount(idx, weights=a - b, minlength=len(weeks)); x = d[draws].sum(1) / np.maximum(cnt[draws].sum(1), 1)
        out.append(f"{(a - b).mean():+.4f}".replace("-", "−") + (f" [{np.quantile(x, .025):+.4f}, {np.quantile(x, .975):+.4f}]".replace("-", "−") if wide else ""))
    return "／".join(out)
weeks = sorted({week(r) for r in rows}); lines = ["| 哪些比赛 | 场 | 候选 a | 候选 b | 候选 b，近况、动力、对手修正全开 |", "| --- | ---: | --- | --- | --- |"]; small = []
for name, ok in PARTS:
    part = [r for r in rows if ok(r)]
    if len(part) < 60: small.append(f"{name} {len(part)} 场"); continue
    lines.append(f"| {name} | {len(part):,} | {cell(part, 'a', False)} | {cell(part, 'b', True)} | {cell(part, 'b全', False)} |")
fold = {k: [int(x) for x in re.findall(rf" {k} \d+ 场 折 (\d+) 秒", log)] for k in ("现在", "分层", "两样")}
move = [max(abs(x - y) for x, y in zip(r["p"]["两样b"], r["p"]["现在b"])) * 100 for r in rows]
head = (f"**新模型本身，在老周次上走一遍**：上面两张表量的是「长期实力」那一层。新模型在它上面还有近况、动力、技术数据、球员好几层，会不会把好处吃掉？拿带参考改法的程序，照大考那样一周一折地走：{len(weeks)} 个老周次（"
        + "、".join(w.isoformat() for w in weeks) + f"）{len(rows):,} 场，两个候选都用挑参数的起点。每格是两样都开减现在，前胜平负、后比分 31 档，负数＝更准。")
tail = (f"好处没有被吃掉。候选 b 每场三个概率里动得最多的那个，平均动 {np.mean(move):.1f} 个点，九成场次在 {np.quantile(move, .9):.1f} 个点以内。**这些周是手挑的**，特意多挑了杯赛多的周，所以「全部」那一行比平常偏大；只用来看方向，不拿来挑参数。"
        + (f"场次太少没列的：{'、'.join(small)}。" if small else ""))
open(sys.argv[3], "w", encoding="utf-8").write(head + "\n\n" + "\n".join(lines) + "\n\n" + tail + "\n")
med = {k: statistics.median(v) for k, v in fold.items()}
open(sys.argv[4], "w", encoding="utf-8").write(f"{med['现在']:.0f} {med['两样']:.0f}\n"); print("折秒", fold, med, "周", len(weeks), "场", len(rows))
