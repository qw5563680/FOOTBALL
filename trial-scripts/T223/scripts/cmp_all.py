# T223 试改：主干和试改两棵树把同一批原件各读一遍，逐份比。只读。
import collections, json, sys
d, out = sys.argv[1], sys.argv[2]
def load(tree):
    m = {}
    for s in (0, 1):
        for l in open("%s/%s.%d.jsonl" % (d, tree, s), encoding="utf-8"):
            r = json.loads(l); m[tuple(r["k"])] = r
    return m
a, b = load("main"), load("proto")
assert set(a) == set(b), (len(a), len(b))
fx = {k[2] for k in a}; print("原件份数（场×份）", len(a) // 4, "不同的比赛", len(fx), "逐份记录", len(a))
c = collections.Counter(); changed = []
for k in sorted(a):
    x, y = a[k], b[k]; ep = k[3]
    same = (x.get("ok"), x.get("d"), x.get("rej"), x.get("skip")) == (y.get("ok"), y.get("d"), y.get("rej"), y.get("skip")) and (ep == "statistics" or x.get("gate") == y.get("gate"))
    if same: c[(ep, "一样")] += 1; continue
    kind = []
    if ep == "events":
        if y.get("ok") and x.get("ok"):
            if y["neg"]: kind.append("负分钟的牌进库")
            if any(s == "事件没有类型" for s in y["skip"]): kind.append("没类型的事件跳过")
            if x["d"] != y["d0"] and not any(s == "事件没有类型" for s in y["skip"]): kind.append("别的行也变了")
            if x.get("gate") != y.get("gate"): kind.append("结构检查由挡变放")
        else: kind.append("读法变了:%s→%s" % (x.get("err"), y.get("err")))
    else:
        if not x.get("ok") and y.get("ok"): kind.append("整份由挡变放（%s）" % (x.get("err") or "")[:30])
        elif x.get("ok") and y.get("ok"): kind.append("都读得进但不一样")
        else: kind.append("别的:%s→%s" % (x.get("err"), y.get("err")))
    c[(ep, "变了：" + "＋".join(kind))] += 1
    changed.append(dict(k=list(k), kind=kind, main=dict(ok=x.get("ok"), err=x.get("err"), n=x.get("n"), rej=x.get("rej")), proto=dict(ok=y.get("ok"), n=y.get("n"), rej=y.get("rej"), skip=y.get("skip"), neg=y.get("neg"), starts=y.get("starts"), team=y.get("team")), st=x.get("st"), lid=x.get("lid"), se=x.get("se")))
for k, v in sorted(c.items()): print(k, v)
json.dump(changed, open(out, "w", encoding="utf-8"), ensure_ascii=False)
# 变了的按比赛数
byfx = collections.defaultdict(set)
for r in changed: byfx[(r["k"][3], "＋".join(r["kind"]))].add(r["k"][2])
for k, v in sorted(byfx.items()): print("按比赛数", k, len(v))
# 主干两边都还被挡、被拒的（试改没动的）
rest = collections.Counter()
for k, y in b.items():
    if not y.get("ok"): rest[(k[3], "整份挡", (y.get("err") or "")[:40])] += 1
    elif y.get("rej"): rest[(k[3], "有行被挡", tuple(sorted(set(y["rej"]))))] += 1
for k, v in sorted(rest.items(), key=lambda x: -x[1])[:14]: print("试改后还被挡", k, v)
print("ok")
