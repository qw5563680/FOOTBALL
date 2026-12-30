"""口子 3 的补充分组：只一边用上的、非联赛、按赛事大类。用法：sum_o3.py <出口.jsonl> <d14.jsonl>；只读。"""
import json, sys, math, collections
new = {json.loads(l)["id"]: json.loads(l) for l in open(sys.argv[1], encoding="utf-8")}
old = {json.loads(l)["id"]: json.loads(l) for l in open(sys.argv[2], encoding="utf-8")}
ids = [i for i in new if i in old]; K = {"h": 0, "d": 1, "a": 2}
def row(i, c="d"):
    a, b = new[i], old[i]; k = K[a["real"]]
    return (-math.log(a["p"][c][k]) + math.log(b["p"][c][k]), a["s"][c] - b["s"][c], a["t"][c] - b["t"][c], a["at"][:10])
def week(day):
    import datetime as D
    d = D.date.fromisoformat(day); return (d - D.timedelta(days=d.weekday())).isoformat()
def show(name, pick):
    rows = [row(i) for i in pick]
    if len(rows) < 30: print(name, len(rows), "场，太少"); return
    out = []
    for q, word in enumerate(("胜平负", "比分", "总进球")):
        by = collections.defaultdict(list)
        for r in rows: by[week(r[3])].append(r[q])
        s = [sum(v) for v in by.values()]; n = len(rows); m = sum(s) / n; g = len(s)
        e = 1.96 * math.sqrt(max(sum(x * x for x in s) - sum(s) ** 2 / g, 0)) / n
        out.append(f"{word} {m:+.4f} [{m - e:+.4f}, {m + e:+.4f}]")
    print(f"【{name}】{len(rows)} 场，{len({week(r[3]) for r in rows})} 周：", "  ".join(out))
used = lambda i: [s[1] is not None for s in new[i]["x"]]
BIG = {"英超", "西甲", "意甲", "德甲", "法甲"}
show("全部", ids); show("两边都用上", [i for i in ids if all(used(i))]); show("只一边用上", [i for i in ids if sum(used(i)) == 1])
show("联赛", [i for i in ids if new[i]["group"] == "league"]); show("非联赛", [i for i in ids if new[i]["group"] != "league"])
show("非联赛、至少一边用上", [i for i in ids if new[i]["group"] != "league" and any(used(i))]); show("非联赛、两边都用上", [i for i in ids if new[i]["group"] != "league" and all(used(i))])
show("五大", [i for i in ids if new[i]["league"] in BIG]); show("别的联赛、至少一边用上", [i for i in ids if new[i]["group"] == "league" and new[i]["league"] not in BIG and any(used(i))])
print("分组名：", sorted(collections.Counter(new[i]["group"] for i in ids).items()))
