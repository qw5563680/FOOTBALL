"""规矩丙（补正单要写的那条），照主干自己的 parse_apif_catalogue、load_registry、_skip 数。只读、断网。
用法 plan_rule_c.py <apif-raw.json> <apif-meta.json>
丙：标着当季的几季里，取已经开踢的最新一季；标着当季的都还没开踢，取目录里年份比它们都小的里面最大的那一季（上一季）；
    前面没有季的，取标着当季的最早一季；一季都没标当季的照旧「没有当季」。
    「已经开踢」＝start 是合法日期且不晚于目录采回来那天（apif-meta.json 的 fetched_at_utc 的日期，UTC）。
丙2：同丙，但上一季比 FIRST_SEASON 还老的，不退到上一季，留在标着当季的最早一季。"""
import json, sys, collections
from datetime import date
from zucai.cloud_catalogue import parse_apif_catalogue
from zucai.cloud_season_pages_probe import FIRST_SEASON, _skip
from zucai.league_registry import load_registry

raw = open(sys.argv[1], "rb").read(); meta = json.load(open(sys.argv[2], encoding="utf-8"))
ref = date.fromisoformat(meta["fetched_at_utc"][:10])
leagues = parse_apif_catalogue(raw)["leagues"]; registered = load_registry()["providers"]["apif"]
rows = {str(r["league"]["id"]): r for r in json.loads(raw)["response"]}

def ok(s):
    try: return date.fromisoformat(s["start"]) <= ref
    except (TypeError, ValueError): return False
def flagged(r): return sorted({s["year"] for s in r["seasons"] if s.get("current") is True})
def rule(r, keep_new_if_old):
    fl = flagged(r)
    if not fl: return None, "没有当季"
    st = [y for y in fl if any(s["year"] == y and ok(s) for s in r["seasons"])]
    if st: return max(st), "当季" if len(fl) == 1 else "几个当季里已开踢的最新一季"
    prev = [s["year"] for s in r["seasons"] if s["year"] < min(fl)]
    if prev and not (keep_new_if_old and max(prev) < FIRST_SEASON): return max(prev), "当季还没开踢，取上一季"
    return min(fl), "当季还没开踢，前面没有季（或太老），留当季"

bad = sum(1 for r in rows.values() for s in r["seasons"] if s.get("start") and (s["start"] > "2100" or s["start"] < "1990"))
print("目录", meta["fetched_at_utc"][:10], "赛事", len(leagues), "；起始日期明显是坏的季（早于 1990 或晚于 2100）", bad)
for name, keep in (("丙", False), ("丙2", True)):
    out = collections.Counter(); years = collections.Counter(); kinds = collections.Counter(); why = collections.Counter(); lost = []
    for lg in leagues:
        r = rows[lg["id"]]; y, w = rule(r, keep)
        skip = _skip(lg["id"], lg["country"], y, registered)
        out[skip or "要问"] += 1
        if not skip: years[y] += 1; kinds[lg["type"]] += 1; why[w] += 1
        fl = flagged(r)
        if skip == "当季太老" and fl and min(fl) >= FIRST_SEASON: lost.append((lg["id"], lg["name"], lg["country"], fl, y))
    print(name, dict(out), "| 年份", dict(sorted(years.items())), "| 种类", dict(kinds))
    print("   要问的里面怎么取的：", dict(why))
    print("   标着的当季够新、照这条规矩却成了「当季太老」的：", len(lost), lost[:8])
y725 = rule(rows["725"], False) if "725" in rows else None
print("编号 725 取到", y725, "；编号 114（瑞典超甲）取到", rule(rows["114"], False))
