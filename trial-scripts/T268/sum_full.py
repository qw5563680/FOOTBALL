"""T268：新模型本身那一趟（try_full.py 的输出）汇总。每种底子 × 每个候选，和「现在」同一个候选比；差＝改后减改前，负数＝更准；范围按周整块重抽 2,000 次。
用法：sum_full.py <输出.jsonl> [只看哪几个候选，逗号隔开]"""
import collections, datetime as dt, json, math, sys
import numpy as np
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
KINDS = sys.argv[2].split(",") if len(sys.argv) > 2 else ["底", "a", "b", "a全", "b全"]
assert len({r["id"] for r in rows}) == len(rows)
def week(r): d = dt.datetime.fromisoformat(r["at"]).date(); return d - dt.timedelta(days=d.weekday())
def loss(r, k): return -math.log(max(1e-15, r["p"][k]["hda".index(r["real"])]))
weeks_all = sorted({week(r) for r in rows}); print("场", len(rows), "周", len(weeks_all), *(w.isoformat() for w in weeks_all))
def show(name, part):
    if len(part) < 20: print(f"【{name}】只有 {len(part)} 场"); return
    weeks = sorted({week(r) for r in part}); at = {w: i for i, w in enumerate(weeks)}
    idx = np.array([at[week(r)] for r in part]); draws = np.random.default_rng(3301).integers(0, len(weeks), size=(2000, len(weeks))); cnt = np.bincount(idx, minlength=len(weeks))
    print(f"【{name}】{len(part)} 场，{len(weeks)} 周，真的主胜 {sum(r['real'] == 'h' for r in part) / len(part) * 100:.1f}")
    for kind in KINDS:
        base = {"胜平负": np.array([loss(r, "现在" + kind) for r in part]), "比分": np.array([r["s"]["现在" + kind] for r in part])}
        line = f"  {kind:<3} 现在 胜平负 {base['胜平负'].mean():.4f} 比分 {base['比分'].mean():.4f} 主胜 {np.mean([r['p']['现在' + kind][0] for r in part]) * 100:.1f}"
        for way in ("分层", "两样"):
            new = {"胜平负": np.array([loss(r, way + kind) for r in part]), "比分": np.array([r["s"][way + kind] for r in part])}
            line += f" | {way}"
            for what in ("胜平负", "比分"):
                d = np.bincount(idx, weights=new[what] - base[what], minlength=len(weeks)); b = d[draws].sum(1) / np.maximum(cnt[draws].sum(1), 1)
                line += f" {(new[what] - base[what]).mean():+.4f} [{np.quantile(b, .025):+.4f}, {np.quantile(b, .975):+.4f}]"
            line += f" 主胜 {np.mean([r['p'][way + kind][0] for r in part]) * 100:.1f}"
        print(line)
show("全部", rows)
show("联赛", [r for r in rows if r["group"] == "league"]); show("五大联赛", [r for r in rows if r["league"] in {"英超", "西甲", "意甲", "德甲", "法甲"}])
show("国内杯赛", [r for r in rows if r["group"].startswith("杯")]); show("杯赛里两队都有国内联赛记录的", [r for r in rows if r["group"] in ("杯·同联赛", "杯·不同联赛")]); show("杯·同联赛", [r for r in rows if r["group"] == "杯·同联赛"])
show("三个欧战", [r for r in rows if r["group"] == "uefa"]); show("国家队", [r for r in rows if r["group"] == "national"])
moves = collections.defaultdict(list)
for r in rows:
    for kind in KINDS: moves[kind].append(max(abs(x - y) for x, y in zip(r["p"]["两样" + kind], r["p"]["现在" + kind])) * 100)
print("每场三个概率最多变几个点（两样 对 现在）：", {k: f"平均 {np.mean(v):.2f} 九成以内 {np.quantile(v, .9):.2f} 最多 {max(v):.1f}" for k, v in moves.items()})
