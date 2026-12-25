# 日报「出错待核」那 1,141 样（item7 照程序自己的数法列的）里，哪些归本单、改完再问以后还剩什么。只读。
# 用法：held_after.py <err_held.json> <requeue.json> <replay2_proto.json>
import collections, json, sys
held = json.load(open(sys.argv[1], encoding="utf-8")); t223 = json.load(open(sys.argv[2], encoding="utf-8"))
mine = {(o["endpoint"], str(o["fixture"])): "/".join(o["reasons"]) for o in t223}
print("记录的键", sorted(held[0])); print("region 的取值", dict(collections.Counter(str(h.get("region")) for h in held)))
TYPELESS = {"1630758", "1545629"}
def cls(h):
    k = (h["endpoint"], str(h["fixture"]))
    if k in mine: return "本单：" + mine[k]
    if h["endpoint"] == "events" and str(h["fixture"]) in TYPELESS: return "本单：事件没有类型"
    errs = h.get("errors"); first = (errs[0] if isinstance(errs, list) and errs else errs)
    return "别的：" + str(first if first else h.get("reason") or "?")[:26]
by = collections.Counter(cls(h) for h in held)
for k, v in by.most_common(14): print(v, k)
fx = collections.defaultdict(set)
for h in held: fx[(str(h.get("region")), str(h["fixture"]))].add(cls(h).startswith("本单"))
res = collections.Counter()
for (region, f), flags in fx.items():
    res[(region, "只有本单的" if flags == {True} else "本单＋别的" if True in flags else "没有本单的")] += 1
print(dict(res)); print("场次合计", len(fx)); print("ok")
