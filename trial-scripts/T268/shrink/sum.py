"""松紧试验合计：每个松紧和「现在的写法」（力道 1）比。用法：sum.py <a1.jsonl>[,…] [基准松紧，默认 1]"""
import collections, json, sys
import numpy as np
rows, weeks = [], []
for p in sys.argv[1].split(","):
    for l in open(p, encoding="utf-8"):
        r = json.loads(l); (rows if "id" in r else weeks).append(r)
base = sys.argv[2] if len(sys.argv) > 2 else "1"
BIG = {"英超", "西甲", "意甲", "德甲", "法甲"}; keys = list(rows[0]["s"]); names = sorted({k.split("|")[0] for k in keys}, key=lambda x: (len(x), x)); levels = list(dict.fromkeys(k.split("|")[1] for k in keys))
print("周", len(weeks), "场", len(rows), "有名单", sum(bool(r["l"]) for r in rows))
def show(title, part, slot="s"):
    part = [r for r in part if r[slot]]
    if len(part) < 20: return
    print(f"—— {title} {len(part)} 场{'（换上名单）' if slot == 'l' else ''}：胜平负／31 档比分，差＝这一档 − 力道 {base}")
    for name in names:
        if f"{name}|{base}" not in part[0][slot]: continue
        B = np.array([r[slot][f"{name}|{base}"] for r in part]); out = f"  {name:<4} 力道 {base} 时 {B[:, 0].mean():.4f}／{B[:, 1].mean():.4f}；"
        for level in levels:
            if level == base: continue
            A = np.array([r[slot][f"{name}|{level}"] for r in part]); d = A[:, :2] - B[:, :2]; by = collections.defaultdict(list)
            for r, x in zip(part, d): by[r["week"]].append(x)
            s = np.array([np.sum(v, 0) for v in by.values()]); n = np.array([len(v) for v in by.values()]); m = d.mean(0)
            se = np.sqrt(((s - n[:, None] * m) ** 2).sum(0) * len(by) / max(1, len(by) - 1)) / n.sum() if len(by) > 1 else d.std(0) / len(d) ** .5
            out += f" [{level}] {m[0]:+.4f}±{se[0]:.4f}／{m[1]:+.4f}±{se[1]:.4f} 动{np.abs(A[:, 2] - B[:, 2]).mean() * 100:.1f}"
        print(out)
kind = lambda r: r["kind"]
show("全部", rows); show("联赛", [r for r in rows if kind(r) == "league"]); show("五大联赛", [r for r in rows if r["league"] in BIG]); show("国内杯赛", [r for r in rows if kind(r) == "cup"]); show("欧战", [r for r in rows if kind(r) == "uefa"])
show("后来有名单的", rows, "l")
both = [r for r in rows if r["l"]]
if len(both) > 20:
    print("—— 名单本身值多少：同一档里，换上名单 − 没名单")
    for name in names:
        out = f"  {name:<4}"
        for level in levels:
            k = f"{name}|{level}"
            if k not in both[0]["l"]: continue
            d = np.array([[a - b for a, b in zip(r["l"][k][:2], r["s"][k][:2])] for r in both]); mv = np.mean([abs(r["l"][k][2] - r["s"][k][2]) for r in both]) * 100
            out += f" [{level}] {d[:, 0].mean():+.4f}±{d[:, 0].std() / len(d) ** .5:.4f}／{d[:, 1].mean():+.4f}±{d[:, 1].std() / len(d) ** .5:.4f} 动{mv:.2f}"
        print(out)
if len(sys.argv) > 3:
    for w in weeks:
        for k in sys.argv[3].split(","):
            print(w["week"], k, {s: {a: round(b, 3) for a, b in c["people"].items()} | {"近况合计": c["ratio"], "长期": round(c["ref"], 3)} for s, c in w["coef"][k].items()})
