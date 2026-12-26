"""照主干自己的程序（parse_apif_catalogue、load_registry、_skip、FIRST_SEASON）算探路要问哪些赛事，几种挑「当季」的规矩各算一遍。只读、断网。
用法 plan_rules.py <apif-raw.json> <apif-meta.json>
规矩：
  现在的＝标着当季的那一季；不止一季就报错（这里不报错，单独数出来）
  甲＝只治「不止一季」：标着当季的几季里取已经开踢的最新一季，都没开踢取最早一季；别的不变
  乙＝所有赛事都这样取：目录里已经开踢的最新一季；一季都没开踢的取标着当季的最早一季；一季都没标当季的照旧算「没有当季」
「已经开踢」＝那一季的 start 不晚于目录采回来那天（apif-meta.json 的 fetched_at_utc 的日期）。"""
import json, sys, collections
from zucai.cloud_catalogue import parse_apif_catalogue
from zucai.cloud_season_pages_probe import FIRST_SEASON, _skip
from zucai.league_registry import load_registry

raw = open(sys.argv[1], "rb").read()
meta = json.load(open(sys.argv[2], encoding="utf-8"))
ref = meta["fetched_at_utc"][:10]
leagues = parse_apif_catalogue(raw)["leagues"]
registered = load_registry()["providers"]["apif"]
rows = {str(r["league"]["id"]): r for r in json.loads(raw)["response"]}
print("目录采回来", meta["fetched_at_utc"], "；赛事", len(leagues), "；已登记", len(registered), "；FIRST_SEASON", FIRST_SEASON)
nostart = sum(1 for r in rows.values() for s in r["seasons"] if not s.get("start"))
print("没有 start 的季", nostart)

def pick_now(r):
    ys = sorted({s["year"] for s in r["seasons"] if s.get("current") is True})
    return ys
def started(r):
    return sorted(s["year"] for s in r["seasons"] if s.get("start") and s["start"] <= ref)
def pick_a(r):
    ys = pick_now(r)
    if len(ys) <= 1: return ys[0] if ys else None
    st = [y for y in ys if y in set(started(r))]
    return max(st) if st else min(ys)
def pick_b(r):
    ys = pick_now(r)
    if not ys: return None
    st = started(r)
    return max(st) if st else min(ys)

def tally(name, pick):
    out = collections.Counter(); years = collections.Counter(); kinds = collections.Counter(); asked = []
    for lg in leagues:
        y = pick(rows[lg["id"]])
        skip = _skip(lg["id"], lg["country"], y, registered)
        out[skip or "要问"] += 1
        if not skip:
            years[y] += 1; kinds[lg["type"]] += 1; asked.append((lg["id"], y))
    print(name, dict(out), "| 要问的按年份", dict(sorted(years.items())), "| 按种类", dict(kinds))
    return dict(asked)

multi = [k for k, r in rows.items() if len(pick_now(r)) > 1]
print("不止一季标着当季的赛事", multi)
now = tally("现在的（不止一季的先取最小年份，只为了能数）", lambda r: (pick_now(r) or [None])[0])
a = tally("甲", pick_a)
b = tally("乙", pick_b)
# 现在的规矩下，要问的里面：标着当季那一季还没开踢的
late = []; short = 0; has_prev = 0
for lg in leagues:
    k = lg["id"]
    if k not in now: continue
    r = rows[k]; y = now[k]
    s = next(s for s in r["seasons"] if s["year"] == y)
    if s.get("start") and s["start"] > ref:
        late.append(k)
        from datetime import date
        d0 = date.fromisoformat(s["start"]); d1 = date.fromisoformat(s["end"])
        if (d1 - d0).days < 60: short += 1
        if started(r): has_prev += 1
print("现在的规矩要问的里面，当季那一季还没开踢：", len(late), "个；其中整季跨度不到 60 天", short, "个；目录里另有已经开踢的季", has_prev, "个")
diff = [(k, now.get(k), b.get(k)) for k in sorted(set(now) | set(b), key=int) if now.get(k) != b.get(k)]
print("乙和现在的规矩挑得不一样的", len(diff), "个；只在乙里要问", sum(1 for d in diff if d[1] is None), "；只在现在的里要问", sum(1 for d in diff if d[2] is None))
chg = collections.Counter((d[1], d[2]) for d in diff)
print("  （现在的年份 → 乙的年份）各多少：", dict(chg))
for d in diff[:6]:
    r = rows[d[0]]; print("  例", d[0], r["league"]["name"], "|", r["country"]["name"], "|", d[1], "→", d[2])
