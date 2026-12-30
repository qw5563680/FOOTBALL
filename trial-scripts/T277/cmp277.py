"""T277：改前改后、早截点和最后截点逐场比。cmp277.py <关.json> <开.json>
只看开球比那个截点早 14 天以上的比赛：最后那一眼里有、那时候看不到的，还剩哪些；统计档位那时候低一档的，还剩哪些。"""
import collections, json, sys
import datetime as dt
off, on = (json.load(open(p, encoding="utf-8")) for p in sys.argv[1:3])
days = list(on); last = days[-1]
RANK = {"none": 0, "fd": 1, "api": 2, "xg": 3}
def when(x): return dt.datetime.fromisoformat(x)
def show(c, n=14): return "、".join(f"{k} {v:,}" for k, v in c.most_common(n)) or "无"
for day in days:
    limit = when(day + "T00:00:00+00:00") - dt.timedelta(days=14)
    a, b, final = off[day]["ids"], on[day]["ids"], on[last]["ids"]
    print(f"== {day}：关 {len(a):,} 场，开 {len(b):,} 场")
    new = collections.Counter(b[k][0] for k in b if k not in a); gone = collections.Counter(a[k][0] for k in a if k not in b)
    print("  开了才有：", show(new, 40)); print("  开了反而没有：", show(gone))
    up = collections.Counter(b[k][0] for k in b if k in a and RANK[b[k][2]] > RANK[a[k][2]]); down = collections.Counter(b[k][0] for k in b if k in a and RANK[b[k][2]] < RANK[a[k][2]])
    print("  统计档位高了：", show(up)); print("  统计档位低了：", show(down))
    print("  开了才有首发球员：", show(collections.Counter(b[k][0] for k in b if b[k][3] and not (k in a and a[k][3]))))
    print("  开了才有教练：", show(collections.Counter(b[k][0] for k in b if b[k][4] and not (k in a and a[k][4]))))
    for name, seen in (("关", a), ("开", b)):
        old = {k: v for k, v in final.items() if when(v[1]) < limit}
        miss = collections.Counter(v[0] for k, v in old.items() if k not in seen)
        low = collections.Counter(v[0] for k, v in old.items() if k in seen and RANK[seen[k][2]] < RANK[v[2]])
        nolineup = collections.Counter(v[0] for k, v in old.items() if k in seen and v[3] and not seen[k][3])
        nocoach = collections.Counter(v[0] for k, v in old.items() if k in seen and v[4] and not seen[k][4])
        print(f"  {name}：两周以前踢的 {len(old):,} 场里，看不到 {sum(miss.values()):,}（{show(miss)}）；统计档位低 {sum(low.values()):,}（{show(low)}）；少首发 {sum(nolineup.values()):,}（{show(nolineup)}）；少教练 {sum(nocoach.values()):,}（{show(nocoach)}）")
